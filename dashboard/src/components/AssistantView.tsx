"use client";
// Assistant page: a streaming, source-cited frontend for the standalone RAG API.
// The RAG service is consumed as-is; this file only owns presentation and state.
import { useCallback, useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import {
  FALLBACK_QUESTIONS,
  getAssistantHealth,
  getAssistantQuestions,
  pickQuestions,
  resetAssistantSession,
  streamAssistant,
  type AssistantAnswer,
  type AssistantHealth,
  type AssistantMapFocus,
  type AssistantMode,
  type AssistantSource,
} from "@/lib/assistant";
import { CONFIG } from "@/lib/config";
import { focusAssistantMap } from "@/lib/store";
import Markdown from "./Markdown";

const STORAGE_KEY = "rifaccess-assistant-v1";

type Role = "user" | "assistant";
interface ChatMessage {
  id: string;
  role: Role;
  content: string;
  sources?: AssistantSource[];
  toolCalls?: string[];
  mapFocus?: AssistantMapFocus | null;
  mode?: AssistantMode;
  llmUsed?: boolean;
  suggestions?: string[];
  error?: string;
  aborted?: boolean;
  streaming?: boolean;
}

const SOURCE_META: Record<string, { label: string; cls: string }> = {
  postgis: { label: "PostGIS", cls: "postgis" },
  knowledge: { label: "Connaissance", cls: "knowledge" },
  model: { label: "Modèle", cls: "model" },
  file: { label: "Fichier", cls: "file" },
  policy: { label: "Politique", cls: "policy" },
};

const MODE_META: Record<AssistantMode, { label: string; hint: string }> = {
  deterministic: { label: "Déterministe", hint: "Calcul direct sur les données PostGIS, sans LLM." },
  llm: { label: "LLM local", hint: "Réponse rédigée par le modèle local à partir du contexte vérifié." },
  context: { label: "Contexte", hint: "Extrait de la base de connaissances RifAccess." },
  fallback: { label: "Repli", hint: "Réponse de secours : le modèle n'a pas pu être utilisé." },
};

const uid = () => (typeof crypto !== "undefined" && "randomUUID" in crypto ? crypto.randomUUID() : `${Date.now()}-${Math.random().toString(36).slice(2)}`);

function hasMapFocus(focus: AssistantMapFocus | null | undefined): boolean {
  if (!focus) return false;
  return !!(focus.bbox || focus.douar_codes?.length || focus.commune_codes?.length || focus.facility_ids?.length || focus.site_ids?.length);
}

function sourceTitle(source: AssistantSource): string {
  return source.filter ? `${source.name} · ${source.filter}` : source.name;
}

function assistantPort(health: AssistantHealth | null): number {
  if (health?.port) return health.port;
  try {
    const parsed = new URL(CONFIG.assistant.base);
    if (parsed.port) return Number(parsed.port);
  } catch { /* relative or custom URL */ }
  return 8001;
}

export default function AssistantView() {
  const router = useRouter();
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [hydrated, setHydrated] = useState(false);
  const [input, setInput] = useState("");
  const [streaming, setStreaming] = useState(false);
  const [health, setHealth] = useState<AssistantHealth | null>(null);
  const [healthError, setHealthError] = useState<string | null>(null);
  const [healthLoading, setHealthLoading] = useState(true);
  const [questions, setQuestions] = useState<string[]>(FALLBACK_QUESTIONS);
  const [copied, setCopied] = useState<string | null>(null);
  const scrollRef = useRef<HTMLDivElement>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const abortRef = useRef<AbortController | null>(null);

  const online = health?.status === "ok";
  const degraded = !!health && !online;
  const dbOk = health?.database?.status === "ok";
  const llmOk = !!health?.llm?.available;
  const indexOk = !!health?.index?.loaded;
  const servicePort = assistantPort(health);

  // Restore the last conversation once.
  useEffect(() => {
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      if (raw) {
        const saved = JSON.parse(raw) as { sessionId?: string; messages?: ChatMessage[] };
        if (Array.isArray(saved.messages)) {
          setMessages(saved.messages.filter((m) => m.content || m.sources?.length || m.error || m.aborted).map((m) => ({ ...m, streaming: false })).slice(-40));
        }
        if (typeof saved.sessionId === "string") setSessionId(saved.sessionId);
      }
    } catch { /* private mode / corrupted storage */ }
    setHydrated(true);
  }, []);

  // Persist only settled messages; avoid a write for every streamed token.
  useEffect(() => {
    if (!hydrated || streaming) return;
    try {
      if (!messages.length && !sessionId) { localStorage.removeItem(STORAGE_KEY); return; }
      const settled = messages.filter((m) => !m.streaming).slice(-40);
      localStorage.setItem(STORAGE_KEY, JSON.stringify({ sessionId, messages: settled }));
    } catch { /* private mode */ }
  }, [messages, sessionId, hydrated, streaming]);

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

  useEffect(() => { void loadHealth(); }, [loadHealth]);

  useEffect(() => {
    let alive = true;
    getAssistantQuestions()
      .then((items) => { if (alive) setQuestions(pickQuestions(items)); })
      .catch(() => { /* keep the local starter questions */ });
    return () => { alive = false; };
  }, []);

  useEffect(() => {
    const el = scrollRef.current;
    if (el) el.scrollTo({ top: el.scrollHeight, behavior: streaming ? "auto" : "smooth" });
  }, [messages, streaming]);

  useEffect(() => () => { abortRef.current?.abort(); }, []);

  const updateAssistant = (id: string, fn: (m: ChatMessage) => ChatMessage) => {
    setMessages((prev) => prev.map((m) => (m.id === id ? fn(m) : m)));
  };

  const send = useCallback(async (raw?: string) => {
    const text = (raw ?? input).trim();
    if (!text || streaming) return;
    if (text.length > 1000) {
      setInput(text.slice(0, 1000));
      return;
    }
    const userId = uid();
    const assistantId = uid();
    setInput("");
    if (textareaRef.current) textareaRef.current.style.height = "auto";
    setStreaming(true);
    setMessages((prev) => [
      ...prev,
      { id: userId, role: "user", content: text },
      { id: assistantId, role: "assistant", content: "", streaming: true },
    ]);

    const ctl = new AbortController();
    abortRef.current = ctl;
    try {
      await streamAssistant(text, sessionId, {
        onMeta: (meta) => {
          if (meta.session_id) setSessionId(meta.session_id);
          updateAssistant(assistantId, (m) => ({
            ...m,
            sources: meta.sources ?? m.sources,
            toolCalls: meta.tool_calls ?? m.toolCalls,
            mapFocus: meta.map_focus ?? m.mapFocus,
            mode: meta.mode ?? m.mode,
            llmUsed: meta.llm_used ?? m.llmUsed,
            suggestions: meta.suggestions ?? m.suggestions,
          }));
        },
        onToken: (chunk) => updateAssistant(assistantId, (m) => ({ ...m, content: m.content + chunk })),
        onReplace: (chunk) => updateAssistant(assistantId, (m) => ({ ...m, content: chunk })),
        onDone: (final: AssistantAnswer) => {
          if (final.session_id) setSessionId(final.session_id);
          updateAssistant(assistantId, (m) => ({
            ...m,
            content: final.answer,
            sources: final.sources ?? [],
            toolCalls: final.tool_calls ?? [],
            mapFocus: final.map_focus ?? null,
            mode: final.mode,
            llmUsed: final.llm_used,
            suggestions: final.suggestions ?? [],
            streaming: false,
            error: undefined,
          }));
        },
      }, ctl.signal);
    } catch (err) {
      if (ctl.signal.aborted) {
        updateAssistant(assistantId, (m) => ({
          ...m,
          streaming: false,
          aborted: true,
          error: undefined,
          content: m.content || "",
        }));
      } else {
        const message = err instanceof Error ? err.message : "Impossible de joindre l'assistant local.";
        updateAssistant(assistantId, (m) => ({
          ...m,
          streaming: false,
          aborted: false,
          error: message,
          content: m.content || "",
        }));
      }
    } finally {
      setStreaming(false);
      abortRef.current = null;
    }
  }, [input, sessionId, streaming]);

  const stop = () => abortRef.current?.abort();

  const newConversation = () => {
    abortRef.current?.abort();
    if (sessionId) void resetAssistantSession(sessionId).catch(() => undefined);
    setMessages([]);
    setSessionId(null);
    setInput("");
    setStreaming(false);
    setCopied(null);
    try { localStorage.removeItem(STORAGE_KEY); } catch { /* private mode */ }
    requestAnimationFrame(() => textareaRef.current?.focus());
  };

  const retry = (assistantId: string) => {
    const idx = messages.findIndex((m) => m.id === assistantId);
    const user = [...messages.slice(0, idx)].reverse().find((m) => m.role === "user");
    if (!user) return;
    setMessages((prev) => prev.filter((m) => m.id !== assistantId && m.id !== user.id));
    setTimeout(() => { void send(user.content); }, 0);
  };

  const dismissError = (id: string) => setMessages((prev) => prev.filter((m) => m.id !== id));

  const copy = async (m: ChatMessage) => {
    try {
      await navigator.clipboard.writeText(m.content);
      setCopied(m.id);
      setTimeout(() => setCopied((id) => (id === m.id ? null : id)), 1500);
    } catch { /* clipboard unavailable */ }
  };

  const openMap = (focus: AssistantMapFocus | null | undefined) => {
    if (!focus) return;
    focusAssistantMap(focus);
    router.push("/carte");
  };

  const sendQuestion = (question: string) => { if (!streaming) void send(question); };

  return (
    <div className="assistant-page">
      <main className="assistant-wrap">
        <section className="assistant-main" aria-label="Conversation avec l'assistant RifAccess">
          <header className="assistant-head">
            <div className="assistant-brand">
              <span className="assistant-avatar" aria-hidden="true">✦</span>
              <div>
                <h1>Assistant RifAccess</h1>
                <p>Posez une question sur les douars, les indices, les scénarios ou la méthode.</p>
              </div>
            </div>
            <div className="assistant-head-actions">
              <button
                type="button"
                className={`assistant-live${online ? " on" : ""}`}
                style={{ border: 0, cursor: "pointer" }}
                onClick={() => void loadHealth()}
                title={healthError ?? (online ? "Service local connecté (cliquer pour actualiser)" : degraded ? "Service local dégradé (cliquer pour réessayer)" : "Service local indisponible (cliquer pour réessayer)")}
              >
                <i /> {healthLoading ? "Connexion…" : online ? "En ligne" : degraded ? "Dégradé" : "Hors ligne"}
              </button>
              <button type="button" className="assistant-new" onClick={newConversation}>
                <span aria-hidden="true">＋</span> Nouvelle conversation
              </button>
            </div>
          </header>

          <div className="assistant-scroll" ref={scrollRef}>
            {messages.length === 0 ? (
              <div className="assistant-welcome">
                <span className="assistant-avatar large" aria-hidden="true">✦</span>
                <h2>Bonjour, je suis l&apos;assistant RifAccess.</h2>
                <p>
                  Je réponds à partir des données du pilote Chefchaouen et de la région TTH, des scénarios
                  d&apos;investissement, des modèles et de la documentation du projet. Chaque réponse indique ses sources.
                </p>
                <div className="assistant-prompts">
                  {questions.slice(0, 4).map((q) => (
                    <button key={q} type="button" className="assistant-prompt" onClick={() => sendQuestion(q)} disabled={streaming}>
                      <span>{q}</span><b aria-hidden="true">→</b>
                    </button>
                  ))}
                </div>
                <div className="assistant-capabilities">
                  <span>Données R1</span><span>Scénarios R2</span><span>Modèles M1/M2</span><span>Définitions</span><span>Limites</span>
                </div>
                <p className="assistant-welcome-note">Les chiffres proviennent d&apos;outils SQL déterministes ; le modèle local sert à expliquer, pas à inventer.</p>
              </div>
            ) : (
              messages.map((m) => (
                <article key={m.id} className={`assistant-msg ${m.role}`}>
                  {m.role === "assistant" && <span className="assistant-msg-avatar" aria-hidden="true">✦</span>}
                  <div className="assistant-msg-body">
                    <div className="assistant-bubble">
                      {m.role === "user" ? (
                        <div className="assistant-user-text">{m.content}</div>
                      ) : m.content ? (
                        <Markdown text={m.content} />
                      ) : m.streaming ? (
                        <span className="assistant-typing" aria-label="L'assistant rédige"><i /><i /><i /></span>
                      ) : null}
                      {m.role === "assistant" && m.streaming && m.content && <span className="assistant-caret" aria-hidden="true" />}
                      {m.aborted && (
                        <p className="assistant-welcome-note">
                          Réponse interrompue.
                        </p>
                      )}
                      {m.error && (
                        <div className="assistant-error" role="alert">
                          <b>La réponse n&apos;a pas abouti.</b>
                          <span>{m.error}</span>
                          <div>
                            <button type="button" onClick={() => retry(m.id)}>Réessayer</button>
                            <button type="button" className="ghost" onClick={() => dismissError(m.id)}>Fermer</button>
                          </div>
                        </div>
                      )}
                    </div>

                    {m.role === "assistant" && !m.streaming && !m.error && !m.aborted && (m.sources?.length || m.mode || hasMapFocus(m.mapFocus)) && (
                      <>
                        {!!m.sources?.length && (
                          <div className="assistant-sources">
                            <span className="assistant-sources-label">Sources</span>
                            <div className="assistant-source-list">
                              {m.sources.map((s, i) => {
                                const meta = SOURCE_META[s.type] ?? { label: s.type, cls: "file" };
                                return (
                                  <span key={`${s.type}-${s.name}-${i}`} className={`assistant-source ${meta.cls}`} title={sourceTitle(s)}>
                                    <i /> {meta.label} <b>{s.name}</b>
                                  </span>
                                );
                              })}
                            </div>
                          </div>
                        )}
                        <div className="assistant-msg-meta">
                          {m.mode && <span className={`assistant-mode ${m.mode}`} title={MODE_META[m.mode].hint}>{MODE_META[m.mode].label}{m.llmUsed && m.mode !== "llm" ? " · LLM local" : ""}</span>}
                          {!!m.toolCalls?.length && (
                            <details className="assistant-tech">
                              <summary>Détails</summary>
                              <span>Outils : {m.toolCalls.join(", ")}</span>
                            </details>
                          )}
                          {hasMapFocus(m.mapFocus) && (
                            <button type="button" className="assistant-map-action" onClick={() => openMap(m.mapFocus)}>
                              Voir sur la carte <span aria-hidden="true">→</span>
                            </button>
                          )}
                          <button type="button" className="assistant-copy" onClick={() => copy(m)}>
                            {copied === m.id ? "Copié" : "Copier"}
                          </button>
                        </div>
                      </>
                    )}

                    {m.role === "assistant" && !m.streaming && !m.error && !m.aborted && !!m.suggestions?.length && (
                      <div className="assistant-followups">
                        <span>Continuer</span>
                        {m.suggestions.map((s) => (
                          <button key={s} type="button" onClick={() => sendQuestion(s)} disabled={streaming}>{s}</button>
                        ))}
                      </div>
                    )}
                  </div>
                </article>
              ))
            )}
          </div>

          <form className="assistant-composer" onSubmit={(e) => { e.preventDefault(); void send(); }}>
            <textarea
              ref={textareaRef}
              rows={1}
              maxLength={1000}
              value={input}
              placeholder={
                online
                  ? "Posez votre question sur RifAccess…"
                  : degraded
                    ? "Base PostGIS indisponible — seules les questions générales restent accessibles."
                    : "L'assistant local est indisponible — réessayez après reconnexion."
              }
              aria-label="Message à l'assistant"
              onChange={(e) => {
                setInput(e.target.value);
                const el = e.currentTarget;
                el.style.height = "auto";
                el.style.height = `${Math.min(el.scrollHeight, 130)}px`;
              }}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  void send();
                }
              }}
            />
            <div className="assistant-composer-actions">
              <span>Entrée pour envoyer · Maj + Entrée pour une ligne · {input.length}/1000</span>
              {streaming ? (
                <button type="button" className="assistant-stop" onClick={stop}>■ Arrêter</button>
              ) : (
                <button type="submit" className="assistant-send" disabled={!input.trim()}>
                  Envoyer <span aria-hidden="true">↑</span>
                </button>
              )}
            </div>
          </form>
        </section>

        <aside className="assistant-side">
          <section className="assistant-side-card assistant-status">
            <div className="assistant-side-title">
              <span className={`assistant-status-dot${online ? " on" : ""}`} />
              <div><b>{healthLoading ? "Connexion à l'assistant" : online ? "Assistant connecté" : degraded ? "Assistant dégradé" : "Assistant indisponible"}</b><span>Service RAG local · port {servicePort}</span></div>
            </div>
            <div className="assistant-status-grid">
              <span>Modèle</span><b>{health?.model ?? "—"}</b>
              <span>PostGIS</span><b className={dbOk ? "ok" : "ko"}>{dbOk ? "connecté" : "—"}</b>
              <span>Index</span><b className={indexOk ? "ok" : "ko"}>{indexOk ? "chargé" : "—"}</b>
              <span>LLM local</span><b className={llmOk ? "ok" : "ko"}>{llmOk ? "prêt" : "indisponible"}</b>
            </div>
            {(healthError || degraded) && !healthLoading && (
              <div className="assistant-side-error">
                <p>{healthError ?? "La base PostGIS n'est pas joignable pour les requêtes chiffrées."}</p>
                <button type="button" onClick={() => void loadHealth()}>Réessayer</button>
              </div>
            )}
            <p className="assistant-status-note">Les calculs restent disponibles même si le LLM est indisponible.</p>
          </section>

          <section className="assistant-side-card">
            <div className="assistant-side-title"><div><b>Questions suggérées</b><span>Pour démarrer</span></div></div>
            <div className="assistant-question-list">
              {questions.map((q) => (
                <button key={q} type="button" onClick={() => sendQuestion(q)} disabled={streaming}>
                  <span>{q}</span><b aria-hidden="true">→</b>
                </button>
              ))}
            </div>
          </section>

          <section className="assistant-side-card assistant-about">
            <div className="assistant-side-title"><div><b>Comment ça marche</b><span>Transparence</span></div></div>
            <ul>
              <li>Réponses fondées sur les données du pilote et la documentation.</li>
              <li>Sources et outils affichés sous chaque réponse.</li>
              <li>Calculs SQL déterministes ; le LLM local explique le contexte.</li>
              <li>Pas de validation terrain : les sites restent à vérifier.</li>
            </ul>
          </section>
        </aside>
      </main>
    </div>
  );
}
