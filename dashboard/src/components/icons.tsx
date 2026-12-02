// Small inline SVG icons used in the cards and sidebar.
import type { ReactNode } from "react";

const Icon = ({ children }: { children: ReactNode }) => (
  <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="#1e40af" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    {children}
  </svg>
);

export const I = {
  road: <Icon><path d="M8 3 5 21M16 3l3 18M12 4v3M12 11v3M12 18v2" /></Icon>,
  health: <Icon><rect x="3" y="3" width="18" height="18" rx="5" /><path d="M12 8v8M8 12h8" /></Icon>,
  hosp: <Icon><path d="M4 21V7l8-4 8 4v14" /><path d="M12 9v6M9 12h6M9 21v-3h6v3" /></Icon>,
  school: <Icon><path d="M2 9l10-5 10 5-10 5z" /><path d="M6 11v5c3 2 9 2 12 0v-5" /></Icon>,
  college: <Icon><path d="M4 19V8l8-4 8 4v11" /><path d="M8 19v-6h8v6" /></Icon>,
};

export type SidebarIconName = "dashboard" | "assistant" | "map" | "douars" | "scenarios" | "brief" | "help" | "collapse";

/** Sidebar line icons: 24px grid, currentColor, consistent 1.8 stroke. */
export function SidebarIcon({ name, size = 21 }: { name: SidebarIconName; size?: number }) {
  const common = {
    width: size,
    height: size,
    viewBox: "0 0 24 24",
    fill: "none",
    stroke: "currentColor",
    strokeWidth: 1.8,
    strokeLinecap: "round" as const,
    strokeLinejoin: "round" as const,
    "aria-hidden": true,
  };
  if (name === "dashboard") return <svg {...common}><rect x="3" y="3" width="7.5" height="7.5" rx="2" /><rect x="13.5" y="3" width="7.5" height="7.5" rx="2" /><rect x="3" y="13.5" width="7.5" height="7.5" rx="2" /><rect x="13.5" y="13.5" width="7.5" height="7.5" rx="2" /></svg>;
  if (name === "assistant") return <svg {...common}><path d="M21 11.5a8.5 8.5 0 0 1-8.5 8.5 8.9 8.9 0 0 1-4.2-1.1L3 21l2.1-4.6A8.5 8.5 0 1 1 21 11.5Z" /><path d="m12 7 1 2.6L16 11l-3 1.4L12 15l-1-2.6L8 11l3-1.4Z" fill="currentColor" stroke="none" /></svg>;
  if (name === "map") return <svg {...common}><path d="M9 18 3 21V6l6-3 6 3 6-3v15l-6 3-6-3Z" /><path d="M9 3v15M15 6v15" /></svg>;
  if (name === "douars") return <svg {...common}><path d="M4 6h16M4 11h9M4 16h6" /><circle cx="18" cy="16" r="3" /><path d="M18 13v-1" /></svg>;
  if (name === "scenarios") return <svg {...common}><path d="M4 19V5M4 19h16" /><path d="m7 15 3-4 3 2 4-6" /><circle cx="17" cy="7" r="1.4" fill="currentColor" stroke="none" /></svg>;
  if (name === "brief") return <svg {...common}><path d="M6 3h9l4 4v14H6Z" /><path d="M15 3v5h5M9 12h6M9 16h6" /></svg>;
  if (name === "help") return <svg {...common}><circle cx="12" cy="12" r="9" /><path d="M9.4 9a2.7 2.7 0 0 1 5.2 1c0 1.7-2.6 2-2.6 3.6" /><path d="M12 17h.01" /></svg>;
  return <svg {...common}><path d="m14 6-6 6 6 6" /><path d="m19 6-6 6 6 6" /></svg>;
}

export type DockIconName = "place" | "legend" | "distribution" | "display" | "scenario" | "sites" | "info" | "assistant";

/** Icons for the right-side map dock. */
export function DockIcon({ name, size = 20 }: { name: DockIconName; size?: number }) {
  const common = {
    width: size, height: size, viewBox: "0 0 24 24", fill: "none", stroke: "currentColor",
    strokeWidth: 1.8, strokeLinecap: "round" as const, strokeLinejoin: "round" as const, "aria-hidden": true,
  };
  if (name === "place") return <svg {...common}><path d="M12 21s6.5-5.7 6.5-11a6.5 6.5 0 1 0-13 0C5.5 15.3 12 21 12 21Z" /><circle cx="12" cy="10" r="2.4" /></svg>;
  if (name === "legend") return <svg {...common}><path d="m12 3 8.5 4.5L12 12 3.5 7.5 12 3Z" /><path d="m3.5 12 8.5 4.5 8.5-4.5" /><path d="m3.5 16.5 8.5 4.5 8.5-4.5" /></svg>;
  if (name === "distribution") return <svg {...common}><path d="M5 20v-8M10 20V6M15 20v-5M20 20V9" /><path d="M3 20h18" /></svg>;
  if (name === "scenario") return <svg {...common}><path d="M4 19V5M4 19h16" /><path d="m7 15 3.5-4.5 3 2 4.5-6" /><circle cx="18" cy="6.5" r="1.4" fill="currentColor" stroke="none" /></svg>;
  if (name === "sites") return <svg {...common}><path d="M12 21s6.5-5.7 6.5-11a6.5 6.5 0 1 0-13 0C5.5 15.3 12 21 12 21Z" /><path d="m12 12.6 1.1-2.2 2.4-.3-1.8-1.7.4-2.4-2.1 1.1-2.1-1.1.4 2.4-1.8 1.7 2.4.3Z" /></svg>;
  if (name === "info") return <svg {...common}><circle cx="12" cy="12" r="9" /><path d="M12 11v5M12 8h.01" /></svg>;
  if (name === "assistant") return <svg {...common}><path d="M21 11.5a8.5 8.5 0 0 1-8.5 8.5 8.9 8.9 0 0 1-4.2-1.1L3 21l2.1-4.6A8.5 8.5 0 1 1 21 11.5Z" /><path d="m12 7 1 2.6L16 11l-3 1.4L12 15l-1-2.6L8 11l3-1.4Z" fill="currentColor" stroke="none" /></svg>;
  return <svg {...common}><path d="M4 7h5M13 7h7M4 17h8M16 17h4" /><circle cx="11" cy="7" r="2" /><circle cx="14" cy="17" r="2" /></svg>;
}

/** RifAccess mark: a massif crossed by a dotted route to a summit marker. */
export const Logo = () => (
  <svg width="46" height="46" viewBox="0 0 48 48" aria-hidden="true" className="logo-mark">
    <defs>
      <linearGradient id="rif-mark" x1="0" y1="0" x2="1" y2="1">
        <stop offset="0" stopColor="#0b3b66" />
        <stop offset="0.58" stopColor="#0f766e" />
        <stop offset="1" stopColor="#14b8a6" />
      </linearGradient>
      <clipPath id="rif-mark-clip">
        <rect width="48" height="48" rx="13" />
      </clipPath>
    </defs>
    <g clipPath="url(#rif-mark-clip)">
      <rect width="48" height="48" rx="13" fill="url(#rif-mark)" />
      <path d="M4 42V32.5L18.5 15l6 9 4.8-6.5L43 33v9Z" fill="#07293d" opacity=".82" />
      <path d="M4 32.5 18.5 15l6 9 4.8-6.5L43 33" fill="none" stroke="#e0f2fe" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" />
      <path d="M9 41c5-2 7.6-5.2 12-7.4 4.3-2.2 7-6.1 8.3-14.6" fill="none" stroke="#fbbf24" strokeWidth="2.1" strokeLinecap="round" strokeDasharray=".1 4.3" />
      <circle cx="29.3" cy="16.2" r="2.8" fill="#f59e0b" stroke="#e0f2fe" strokeWidth="1.5" />
    </g>
  </svg>
);
