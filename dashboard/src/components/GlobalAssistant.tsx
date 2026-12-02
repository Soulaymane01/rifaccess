"use client";
// Global, page-aware assistant available from every route.
// Consumes the same RAG SSE API as /assistant; no backend coupling.
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import {
  getAssistantHealth,
  resetAssistantSession,
  streamAssistant,
  type AssistantAnswer,
  type AssistantHealth,
  type AssistantMapFocus,
  type AssistantMode,
  type AssistantSource,
} from "@/lib/assistant";
import { focusAssistantMap, setState, useUI } from "@/lib/store";
import { AiOrb, AiStatus } from "./AiOrb";
import Markdown from "./Markdown";

type Tab = "chat" | "quests";
type Role = "user" | "assistant";

interface Message {
  id: string;
  role: Role;
  content: string;
  sources?: AssistantSource[];
  mode?: AssistantMode;
  mapFocus?: AssistantMapFocus | null;
  suggestions?: string[];
  streaming?: boolean;
  error?: string;
  aborted?: boolean;
}

interface Progress {
  visited: string[];
  questions: number;
  celebrated: boolean;
}

const CHAT_KEY = "rifaccess-copilot-v1";
export const PROGRESS_KEY = "rifaccess-copilot-progress-v1";

const PAGE_META: Record<string, { label: string; prompts: string[] }> = {
  "/": {
    label: "Tableau de bord",
    prompts: [
      "Quels sont les 5 douars les plus isolés selon l'EARI ?",
      "Quelle est la couverture santé à 60 min ?",
      "Où investir en priorité dans la région ?",
    ],
  },
  "/carte": {
    label: "Carte d'enclavement",
    prompts: [
      "Quels douars sont prioritaires autour de Chefchaouen ?",
      "Combien de douars sont non localisés ?",
      "Compare Tassift et Bni Selmane.",
    ],
  },
  "/douars": {
    label: "Douars prioritaires",
    prompts: [
      "Donne-moi le profil de Tassift.",
      "Quels sont les 5 douars les plus isolés ?",
      "Quelle est la population non localisée ?",
    ],
  },
  "/scenarios": {
    label: "Scénarios d'investissement",
    prompts: [
      "Quel est le plan 8M/60 équilibré pour la santé ?",
      "Quelles contraintes ont les sites R2 ?",
      "Quel plan écoles 4M/30 est le plus efficace ?",
    ],
  },
  "/brief": {
    label: "Fiche de synthèse",
    prompts: [
      "Résume les limites du système.",
      "Quelle est la couverture à 60 min en hiver ?",
      "Quel est le groupe d'équité R2 ?",
    ],
  },
  "/method": {
    label: "Aide & méthodologie",
    prompts: [
      "Explique l'EARI simplement.",
      "Quelles sont les limites des modèles M1 et M2 ?",
      "Comment les douars non localisés sont-ils traités ?",
    ],
  },
};

export const MISSIONS = [
  { id: "dashboard", label: "Voir le tableau de bord", href: "/", detail: "La vue d'ensemble du pilote" },
  { id: "carte", label: "Explorer la carte", href: "/carte", detail: "Repérer les douars isolés" },
  { id: "douars", label: "Ouvrir les douars", href: "/douars", detail: "Lire une fiche détaillée" },
  { id: "scenarios", label: "Tester un scénario", href: "/scenarios", detail: "Comparer les plans d'investissement" },
  { id: "ask", label: "Poser une question", href: null, detail: "Interroger l'assistant" },
] as const;

const MODE_LABEL: Record<AssistantMode, string> = {
  deterministic: "Déterministe",
  llm: "LLM local",
  context: "Contexte",
  fallback: "Repli",
};

const uid = () => (typeof crypto !== "undefined" && "randomUUID" in crypto ? crypto.randomUUID() : `${Date.now()}-${Math.random().toString(36).slice(2)}`);

function pageKey(pathname: string): string {
  if (pathname === "/") return "/";
  return `/${pathname.split("/").filter(Boolean)[0] ?? ""}`;
}

function emptyProgress(): Progress {
  return { visited: [], questions: 0, celebrated: false };
}

export default function GlobalAssistant() {
  const router = useRouter();
  const pathname = usePathname();
  const open = useUI((s) => s.copilotOpen);
  const pendingPrompt = useUI((s) => s.copilotPrompt);

  const [tab, setTab] = useState<Tab>("chat");
  const [messages, setMessages] = useState<Message[]>([]);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [health, setHealth] = useState<AssistantHealth | null>(null);
  const [healthError, setHealthError] = useState<string | null>(null);
  const [healthLoading, setHealthLoading] = useState(false);
  const [progress, setProgress] = useState<Progress>(emptyProgress);
  const [hydrated, setHydrated] = useState(false);
  const [celebrate, setCelebrate] = useState(false);

  const scrollRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const abortRef = useRef<AbortController | null>(null);

  const currentPage = pageKey(pathname);
  const page = PAGE_META[currentPage] ?? { label: "RifAccess", prompts: [] };
  const online = health?.status === "ok";
  const degraded = !!health && !online;

  const completed = MISSIONS.filter((m) => progress.visited.includes(m.id) || (m.id === "ask" && progress.questions > 0)).length;
  const total = MISSIONS.length;
  const pct = Math.round((completed / total) * 100);
  const complete = completed === total && total > 0;
  const nextMission = MISSIONS.find((m) => !progress.visited.includes(m.id) && !(m.id === "ask" && progress.questions > 0));

  // Restore conversation and exploration progress once.
  useEffect(() => {
    try {
      const raw = localStorage.getItem(CHAT_KEY);
      if (raw) {
        const saved = JSON.parse(raw) as { sessionId?: string; messages?: Message[] };
        if (Array.isArray(saved.messages)) {
          setMessages(saved.messages.filter((m) => m.content || m.sources?.length || m.error || m.aborted).slice(-24).map((m) => ({ ...m, streaming: false })));
        }
        if (typeof saved.sessionId === "string") setSessionId(saved.sessionId);
      }
      const rawProgress = localStorage.getItem(PROGRESS_KEY);
      if (rawProgress) {
        const parsed = JSON.parse(rawProgress) as Partial<Progress>;
        setProgress({
          visited: Array.isArray(parsed.visited) ? parsed.visited : [],
          questions: Number(parsed.questions) || 0,
          celebrated: Boolean(parsed.celebrated),
        });
      }
    } catch { /* private mode / corrupted storage */ }
    setHydrated(true);
  }, []);

  const loadHealth = useCallback(async () => {
    setHealthLoading(true);
    setHealthError(null);
    try {
      setHealth(await getAssistantHealth());
    } catch (err) {
      setHealth(null);
      setHealthError(err instanceof Error ? err.message : "Service local indisponible.");
    } finally {
      setHealthLoading(false);
    }
  }, []);

  useEffect(() => {
    if (open && !health) void loadHealth();
  }, [open, health, loadHealth]);

  // Mark the visited page mission.
  useEffect(() => {
    if (!hydrated) return;
    const mission = MISSIONS.find((m) => m.href && (pathname === m.href || pathname.startsWith(`${m.href}/`)));
    if (!mission) return;
    setProgress((p) => (p.visited.includes(mission.id) ? p : { ...p, visited: [...p.visited, mission.id] }));
  }, [pathname, hydrated]);

  // Celebrate once when the explorer badge is unlocked.
  useEffect(() => {
    if (!hydrated || !complete || progress.celebrated) return;
    setProgress((p) => ({ ...p, celebrated: true }));
    setCelebrate(true);
    const timer = setTimeout(() => setCelebrate(false), 4200);
    return () => clearTimeout(timer);
  }, [hydrated, complete, progress.celebrated]);

  useEffect(() => {
    if (!hydrated) return;
    try { localStorage.setItem(PROGRESS_KEY, JSON.stringify(progress)); } catch { /* private mode */ }
  }, [progress, hydrated]);

  useEffect(() => {
    if (!hydrated || busy) return;
    try {
      if (!messages.length && !sessionId) { localStorage.removeItem(CHAT_KEY); return; }
      const settled = messages.filter((m) => !m.streaming).slice(-24);
      localStorage.setItem(CHAT_KEY, JSON.stringify({ sessionId, messages: settled }));
    } catch { /* private mode */ }
  }, [messages, sessionId, hydrated, busy]);

  useEffect(() => {
    if (!open) return;
    const timer = setTimeout(() => inputRef.current?.focus(), 280);
    return () => clearTimeout(timer);
  }, [open, tab]);

  useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") setState({ copilotOpen: false });
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open]);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (!(event.metaKey || event.ctrlKey) || event.key.toLowerCase() !== "k") return;
      if (currentPage === "/assistant") return;
      event.preventDefault();
      setState({ copilotOpen: !open });
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, currentPage]);

  useEffect(() => {
    if (currentPage === "/assistant" && open) setState({ copilotOpen: false });
  }, [currentPage, open]);

  useEffect(() => {
    const el = scrollRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [messages, busy]);

  useEffect(() => () => abortRef.current?.abort(), []);

  const updateMessage = (id: string, fn: (m: Message) => Message) => {
    setMessages((prev) => prev.map((m) => (m.id === id ? fn(m) : m)));
  };

  const send = useCallback(async (raw?: string) => {
    const text = (raw ?? input).trim();
    if (!text || busy) return;
    setInput("");
    setBusy(true);
    setTab("chat");
    const userId = uid();
    const answerId = uid();
    setMessages((prev) => [
      ...prev,
      { id: userId, role: "user", content: text },
      { id: answerId, role: "assistant", content: "", streaming: true },
    ]);
    setProgress((p) => ({ ...p, questions: p.questions + 1, visited: p.visited.includes("ask") ? p.visited : [...p.visited, "ask"] }));

    const ctl = new AbortController();
    abortRef.current = ctl;
    try {
      await streamAssistant(text, sessionId, {
        onMeta: (meta) => {
          if (meta.session_id) setSessionId(meta.session_id);
          updateMessage(answerId, (m) => ({
            ...m,
            sources: meta.sources ?? m.sources,
            mode: meta.mode ?? m.mode,
            mapFocus: meta.map_focus ?? m.mapFocus,
            suggestions: meta.suggestions ?? m.suggestions,
          }));
        },
        onToken: (chunk) => updateMessage(answerId, (m) => ({ ...m, content: m.content + chunk })),
        onReplace: (chunk) => updateMessage(answerId, (m) => ({ ...m, content: chunk })),
        onDone: (final: AssistantAnswer) => {
          if (final.session_id) setSessionId(final.session_id);
          updateMessage(answerId, (m) => ({
            ...m,
            content: final.answer,
            sources: final.sources ?? [],
            mode: final.mode,
            mapFocus: final.map_focus ?? null,
            suggestions: final.suggestions ?? [],
            streaming: false,
            error: undefined,
            aborted: false,
          }));
        },
      }, ctl.signal);
      if (ctl.signal.aborted) {
        updateMessage(answerId, (m) => ({ ...m, streaming: false, aborted: true }));
      }
    } catch (err) {
      if (ctl.signal.aborted) {
        updateMessage(answerId, (m) => ({ ...m, streaming: false, aborted: true, error: undefined, content: m.content || "" }));
      } else {
        const message = err instanceof Error ? err.message : "Impossible de joindre l'assistant local.";
        updateMessage(answerId, (m) => ({ ...m, streaming: false, error: message, content: m.content || "" }));
      }
    } finally {
      setBusy(false);
      abortRef.current = null;
    }
  }, [input, busy, sessionId]);

  // A prompt can be queued from the map dock; open the panel and send it.
  useEffect(() => {
    if (!open || !pendingPrompt) return;
    setState({ copilotPrompt: null });
    void send(pendingPrompt);
  }, [open, pendingPrompt, send]);

  const stop = () => abortRef.current?.abort();

  const newConversation = () => {
    abortRef.current?.abort();
    if (sessionId) void resetAssistantSession(sessionId).catch(() => undefined);
    setMessages([]);
    setSessionId(null);
    setInput("");
    setBusy(false);
    try { localStorage.removeItem(CHAT_KEY); } catch { /* private mode */ }
    requestAnimationFrame(() => inputRef.current?.focus());
  };

  const openMap = (focus: AssistantMapFocus | null | undefined) => {
    if (!focus) return;
    focusAssistantMap(focus);
    setState({ copilotOpen: false });
    router.push("/carte");
  };

  const goToMission = (mission: typeof MISSIONS[number]) => {
    if (mission.href) {
      setState({ copilotOpen: false });
      router.push(mission.href);
    } else {
      setTab("chat");
      requestAnimationFrame(() => inputRef.current?.focus());
    }
  };

  if (currentPage === "/assistant") return null;

  return (
    <>
      {!open && (
        <button type="button" className="ga-fab" onClick={() => setState({ copilotOpen: true })} aria-label="Ouvrir l'assistant RifAccess" title="Assistant RifAccess (⌘K)">
          <span className="ga-fab-orb" aria-hidden="true">✦</span>
          <span className="ga-fab-label">Assistant</span>
          <span className="ga-fab-count">{completed}/{total}</span>
        </button>
      )}

      {open && (
        <section className="ga-panel" role="dialog" aria-modal="false" aria-label="Assistant RifAccess">
          <header className="ga-head">
            <div className="ga-brand">
              <AiOrb size={38} busy={busy} />
              <div>
                <b>Assistant RifAccess <i className={`ga-live-dot${online ? " on" : degraded ? " deg" : ""}`} aria-hidden="true" /></b>
                <span className="ga-brand-sub"><AiStatus busy={busy} /> <em>· {page.label}</em></span>
              </div>
            </div>
            <div className="ga-head-actions">
              <button type="button" className="ga-icon" title="Nouvelle conversation" aria-label="Nouvelle conversation" onClick={newConversation}>＋</button>
              <button type="button" className="ga-icon" title="Actualiser le service" aria-label="Actualiser le service" onClick={() => void loadHealth()}>↻</button>
              <button type="button" className="ga-icon ga-close" title="Fermer" aria-label="Fermer l'assistant" onClick={() => setState({ copilotOpen: false })}>✕</button>
            </div>
          </header>

          <div className="ga-tabs" role="tablist" aria-label="Assistant et progression">
            <button type="button" role="tab" aria-selected={tab === "chat"} className={tab === "chat" ? "on" : ""} onClick={() => setTab("chat")}>Demander</button>
            <button type="button" role="tab" aria-selected={tab === "quests"} className={tab === "quests" ? "on" : ""} onClick={() => setTab("quests")}>
              Explorer <span className="ga-tab-badge">{completed}/{total}</span>
            </button>
          </div>

          {tab === "chat" ? (
            <>
              <div className="ga-scroll" ref={scrollRef}>
                {messages.length === 0 ? (
                  <div className="ga-welcome">
                    <AiOrb size={46} className="ga-welcome-orb" />
                    <h3>Que cherchez-vous ?</h3>
                    <p>Je réponds avec les données du pilote et de la région TTH. Chaque réponse indique ses sources.</p>
                    <div className="ga-prompts">
                      {page.prompts.map((prompt) => (
                        <button key={prompt} type="button" onClick={() => void send(prompt)} disabled={busy}>
                          <span>{prompt}</span><b aria-hidden="true">→</b>
                        </button>
                      ))}
                    </div>
                  </div>
                ) : (
                  messages.map((m) => (
                    <article key={m.id} className={`ga-msg ${m.role}`}>
                      {m.role === "assistant" && <span className="ga-msg-avatar"><AiOrb size={24} /></span>}
                      <div className="ga-msg-body">
                        <div className="ga-bubble">
                          {m.role === "user" ? (
                            <p>{m.content}</p>
                          ) : m.content ? (
                            <Markdown text={m.content} />
                          ) : m.streaming ? (
                            <span className="ga-typing" aria-label="L'assistant rédige"><i /><i /><i /></span>
                          ) : null}
                          {m.error && (
                            <div className="ga-inline-error" role="alert">
                              <b>La réponse n&apos;a pas abouti.</b>
                              <span>{m.error}</span>
                            </div>
                          )}
                          {m.aborted && <p className="ga-aborted">Réponse interrompue.</p>}
                        </div>

                        {m.role === "assistant" && !m.streaming && !m.error && !m.aborted && (
                          <>
                            {!!m.sources?.length && (
                              <div className="ga-sources">
                                {m.sources.slice(0, 4).map((source, i) => (
                                  <span key={`${source.type}-${source.name}-${i}`} title={source.filter ?? source.name}>
                                    {source.name}
                                  </span>
                                ))}
                              </div>
                            )}
                            <div className="ga-msg-meta">
                              {m.mode && <span className={`ga-mode ${m.mode}`}>{MODE_LABEL[m.mode]}</span>}
                              {m.mapFocus && (m.mapFocus.douar_codes?.length || m.mapFocus.commune_codes?.length || m.mapFocus.site_ids?.length || m.mapFocus.bbox) ? (
                                <button type="button" className="ga-map" onClick={() => openMap(m.mapFocus)}>Voir sur la carte →</button>
                              ) : null}
                            </div>
                            {!!m.suggestions?.length && (
                              <div className="ga-followups">
                                {m.suggestions.slice(0, 2).map((s) => (
                                  <button key={s} type="button" onClick={() => void send(s)} disabled={busy}>{s}</button>
                                ))}
                              </div>
                            )}
                          </>
                        )}
                      </div>
                    </article>
                  ))
                )}
                {busy && messages.length > 0 && <div className="ga-thinking"><i /><i /><i /><span>L&apos;assistant consulte les données…</span></div>}
              </div>

              <form className="ga-composer" onSubmit={(e) => { e.preventDefault(); void send(); }}>
                <textarea
                  ref={inputRef}
                  rows={1}
                  maxLength={1000}
                  value={input}
                  placeholder={online || degraded ? "Posez votre question…" : "Service local indisponible"}
                  aria-label="Message à l'assistant global"
                  onChange={(e) => {
                    setInput(e.target.value);
                    const el = e.currentTarget;
                    el.style.height = "auto";
                    el.style.height = `${Math.min(el.scrollHeight, 100)}px`;
                  }}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" && !e.shiftKey) {
                      e.preventDefault();
                      void send();
                    }
                  }}
                />
                <div className="ga-composer-row">
                  <span>⌘K pour ouvrir · Entrée pour envoyer</span>
                  {busy ? (
                    <button type="button" className="ga-send ga-stop" onClick={stop}>■ Arrêter</button>
                  ) : (
                    <button type="submit" className="ga-send" disabled={!input.trim()}>Envoyer <span aria-hidden="true">↑</span></button>
                  )}
                </div>
              </form>

              <div className="ga-foot">
                <Link href="/assistant" onClick={() => setState({ copilotOpen: false })}>Ouvrir l&apos;assistant complet ↗</Link>
                <span>{healthError ? "Service hors ligne" : health?.model ?? "RAG local"}</span>
              </div>
            </>
          ) : (
            <div className="ga-quests">
              <section className="ga-progress-card">
                <div className="ga-ring" style={{ background: `conic-gradient(#0f766e ${pct}%, #e2e8f0 0)` }} aria-hidden="true">
                  <span>{completed}/{total}</span>
                </div>
                <div>
                  <b>{complete ? "Badge Explorateur TTH débloqué" : "Votre exploration"}</b>
                  <p>{complete ? "Vous avez fait le tour des vues clés et interrogé l'assistant." : "Quelques actions pour prendre en main le territoire."}</p>
                </div>
              </section>

              <div className="ga-missions" role="list">
                {MISSIONS.map((mission, index) => {
                  const done = progress.visited.includes(mission.id) || (mission.id === "ask" && progress.questions > 0);
                  return (
                    <button key={mission.id} type="button" role="listitem" className={`ga-mission${done ? " done" : ""}`} onClick={() => goToMission(mission)}>
                      <span className="ga-check" aria-hidden="true">{done ? "✓" : String(index + 1).padStart(2, "0")}</span>
                      <span>
                        <b>{mission.label}</b>
                        <small>{mission.detail}</small>
                      </span>
                      <span className="ga-arrow" aria-hidden="true">→</span>
                    </button>
                  );
                })}
              </div>

              {complete ? (
                <div className="ga-badge">
                  <span aria-hidden="true">✦</span>
                  <div><b>Explorateur TTH</b><small>5 missions · assistant · territoire</small></div>
                </div>
              ) : nextMission ? (
                <p className="ga-next">Prochaine mission : <b>{nextMission.label}</b></p>
              ) : null}

              <div className="ga-quest-note">
                <b>Comment ça marche</b>
                <p>Les réponses viennent d'outils SQL déterministes et du modèle local. Les sources sont toujours affichées ; les sites restent des options à vérifier.</p>
              </div>

              {celebrate && (
                <div className="ga-confetti" aria-hidden="true">
                  {Array.from({ length: 16 }).map((_, i) => (
                    <i key={i} style={{ left: `${5 + i * 6}%`, animationDelay: `${i * 0.07}s`, transform: `rotate(${i * 29}deg)` }} />
                  ))}
                </div>
              )}
            </div>
          )}
        </section>
      )}
    </>
  );
}
