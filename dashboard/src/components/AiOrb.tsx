"use client";
// Calm, Notion-like assistant mark, drawn only with lines: a constellation of
// douar nodes connected by thin links, with a small summit. No mascot.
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
      style={{ width: size, height: size }}
      aria-hidden="true"
    >
      <svg viewBox="0 0 64 64" width="100%" height="100%" focusable="false">
        <circle className="ai-orb-orbit" cx="32" cy="32" r="27" />
        <circle className="ai-orb-ring" cx="32" cy="32" r="21" />
        <path className="ai-orb-cross" d="M32 4v8M32 52v8M4 32h8M52 32h8" />
        <path className="ai-orb-spark" d="M32 15l3.8 13.2L49 32l-13.2 3.8L32 49l-3.8-13.2L15 32l13.2-3.8Z" />
        <circle className="ai-orb-dot" cx="32" cy="32" r="2.2" />
      </svg>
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
