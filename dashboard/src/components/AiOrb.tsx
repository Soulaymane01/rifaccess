"use client";
// Calm, Notion-like assistant mark: a small gradient orb with a slow orbit and
// a single line of changing status words. No cartoon mascots.
import { useEffect, useState } from "react";

const IDLE_WORDS = ["Prêt à explorer", "Une question sur le territoire ?", "Je peux vous guider"];
const BUSY_WORDS = ["Lecture des données", "Vérification des sources", "Rédaction de la réponse"];

export function AiOrb({
  size = 36,
  busy = false,
  className = "",
}: {
  size?: number;
  busy?: boolean;
  className?: string;
}) {
  return (
    <span
      className={`ai-orb${busy ? " busy" : ""} ${className}`.trim()}
      style={{ width: size, height: size, fontSize: Math.max(11, Math.round(size * 0.36)) }}
      aria-hidden="true"
    >
      <span className="ai-orb-ring" />
      <span className="ai-orb-core"><span>✦</span></span>
    </span>
  );
}

export function AiStatus({
  busy = false,
  className = "",
}: {
  busy?: boolean;
  className?: string;
}) {
  const words = busy ? BUSY_WORDS : IDLE_WORDS;
  const [index, setIndex] = useState(0);

  useEffect(() => {
    setIndex(0);
    const timer = window.setInterval(() => setIndex((i) => (i + 1) % words.length), 2800);
    return () => window.clearInterval(timer);
  }, [busy, words.length]);

  return (
    <span className={`ai-status${busy ? " busy" : ""} ${className}`.trim()}>
      <span key={`${busy}-${index}`} className="ai-status-word">{words[index]}</span>
      {busy && <span className="ai-status-dots" aria-hidden="true"><i /><i /><i /></span>}
    </span>
  );
}
