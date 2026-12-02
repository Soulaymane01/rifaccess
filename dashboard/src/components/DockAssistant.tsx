"use client";
// Compact assistant entry rendered inside the map/scenario dock. It is a real
// part of the right sidebar, not a duplicate full chat: context, starter
// prompts and the exploration score, with one click into the global panel.
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { setState, useUI } from "@/lib/store";
import { AiOrb, AiStatus } from "./AiOrb";
import { MISSIONS, PROGRESS_KEY } from "./GlobalAssistant";

interface Progress {
  visited: string[];
  questions: number;
}

const MAP_PROMPTS = [
  "Quels douars sont prioritaires autour de Chefchaouen ?",
  "Combien de douars sont non localisés ?",
  "Quelles contraintes ont les sites R2 ?",
];
const SCEN_PROMPTS = [
  "Quel est le plan 8M/60 équilibré pour la santé ?",
  "Quelles contraintes ont les sites R2 ?",
  "Quel plan écoles 4M/30 est le plus efficace ?",
];

export default function DockAssistant({ onOpen }: { onOpen?: (prompt?: string) => void }) {
  const pathname = usePathname();
  const data = useUI((s) => s.data);
  const selected = useUI((s) => s.selected);
  const commune = useUI((s) => s.commune);
  const [progress, setProgress] = useState<Progress | null>(null);

  const place = selected ? data?.byCode.get(selected) : undefined;
  const communeInfo = !place && commune ? data?.communeByCode.get(commune) : undefined;
  const contextLabel = place
    ? `Douar · ${place.douar_name_ar || place.douar_code}`
    : communeInfo
      ? `Commune · ${communeInfo.commune_name_fr}`
      : null;
  const prompts = pathname.startsWith("/scenarios") ? SCEN_PROMPTS : MAP_PROMPTS;

  useEffect(() => {
    const read = () => {
      try {
        const raw = localStorage.getItem(PROGRESS_KEY);
        const parsed = raw ? (JSON.parse(raw) as Partial<Progress>) : null;
        setProgress({
          visited: Array.isArray(parsed?.visited) ? parsed.visited : [],
          questions: Number(parsed?.questions) || 0,
        });
      } catch {
        setProgress({ visited: [], questions: 0 });
      }
    };
    read();
    window.addEventListener("storage", read);
    return () => window.removeEventListener("storage", read);
  }, []);

  const done = progress
    ? MISSIONS.filter((m) => progress.visited.includes(m.id) || (m.id === "ask" && progress.questions > 0)).length
    : 0;
  const pct = Math.round((done / MISSIONS.length) * 100);
  const nextMission = MISSIONS.find((m) => !progress?.visited.includes(m.id) && !(m.id === "ask" && (progress?.questions ?? 0) > 0));

  const open = (prompt?: string) => {
    if (onOpen) {
      onOpen(prompt);
      return;
    }
    setState((s) => ({
      copilotOpen: true,
      copilotPrompt: prompt ?? null,
      dock: { ...s.dock, open: false },
    }));
  };

  return (
    <div className="dock-ai">
      <section className="dock-ai-hero">
        <AiOrb size={42} />
        <div className="dock-ai-title">
          <b>Assistant RifAccess</b>
          <AiStatus />
        </div>
        <span className="dock-ai-score" title="Missions d'exploration">{done}/{MISSIONS.length}</span>
      </section>

      <div className="dock-ai-meter" aria-hidden="true"><i style={{ width: `${pct}%` }} /></div>
      <p className="dock-ai-mission">
        {done === MISSIONS.length
          ? "Badge Explorateur TTH débloqué."
          : nextMission
            ? <>Prochaine mission : <b>{nextMission.label}</b></>
            : "Toutes les missions sont terminées."}
      </p>

      {contextLabel && <span className="dock-ai-context">{contextLabel}</span>}

      <p className="dock-ai-lede">Une question sur cette carte ? Les réponses citent leurs sources et peuvent ouvrir la carte.</p>

      <div className="dock-ai-prompts">
        {prompts.map((prompt) => (
          <button key={prompt} type="button" onClick={() => open(prompt)}>
            <span>{prompt}</span><b aria-hidden="true">→</b>
          </button>
        ))}
      </div>

      <button type="button" className="dock-ai-open" onClick={() => open()}>
        Ouvrir l&apos;assistant <span aria-hidden="true">↗</span>
      </button>

      <p className="dock-ai-note">SQL déterministe · explication locale · sources affichées</p>
    </div>
  );
}
