// Small inline SVG icons used in the cards.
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

export const Logo = () => (
  <svg width="42" height="32" viewBox="0 0 42 32" aria-hidden="true">
    <path d="M2 29 L15 8 L22 18 L28 11 L40 29Z" fill="none" stroke="#0ea5e9" strokeWidth="2.8" strokeLinejoin="round" />
  </svg>
);
