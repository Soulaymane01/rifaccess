// Top-down vehicle markers for the animated itinerary. Transparent SVGs:
// no circular badge, no background — only the vehicle and a soft map shadow.
import type { RouteKind } from "./types";

const AMBULANCE = `
<svg viewBox="0 0 28 46" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
  <g stroke="#0f172a" stroke-width="1.35" stroke-linejoin="round" stroke-linecap="round">
    <rect x="1.8" y="9" width="3.2" height="6.1" rx="1.1" fill="#111827" />
    <rect x="23" y="9" width="3.2" height="6.1" rx="1.1" fill="#111827" />
    <rect x="1.8" y="28.7" width="3.2" height="6.1" rx="1.1" fill="#111827" />
    <rect x="23" y="28.7" width="3.2" height="6.1" rx="1.1" fill="#111827" />
    <rect x="5" y="3.5" width="18" height="39" rx="4" fill="#ffffff" />
    <rect x="7.2" y="7.2" width="13.6" height="5.4" rx="1.2" fill="#7dd3fc" />
    <rect x="8.2" y="4.7" width="5" height="1.7" rx=".8" fill="#ef4444" stroke="none" />
    <rect x="14.8" y="4.7" width="5" height="1.7" rx=".8" fill="#2563eb" stroke="none" />
    <rect x="12.5" y="16.9" width="3" height="12.2" rx=".7" fill="#dc2626" stroke="none" />
    <rect x="8.3" y="21.2" width="12.4" height="3.6" rx=".7" fill="#dc2626" stroke="none" />
    <rect x="7.4" y="35.3" width="13.2" height="4.6" rx="1" fill="#93c5fd" />
  </g>
</svg>`;

const SCHOOL_BUS = `
<svg viewBox="0 0 28 46" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
  <g stroke="#78350f" stroke-width="1.35" stroke-linejoin="round" stroke-linecap="round">
    <rect x="1.8" y="9" width="3.2" height="6.1" rx="1.1" fill="#111827" stroke="#0f172a" />
    <rect x="23" y="9" width="3.2" height="6.1" rx="1.1" fill="#111827" stroke="#0f172a" />
    <rect x="1.8" y="28.7" width="3.2" height="6.1" rx="1.1" fill="#111827" stroke="#0f172a" />
    <rect x="23" y="28.7" width="3.2" height="6.1" rx="1.1" fill="#111827" stroke="#0f172a" />
    <rect x="5" y="3.5" width="18" height="39" rx="5" fill="#fbbf24" />
    <rect x="7.2" y="6.8" width="13.6" height="5.3" rx="1.1" fill="#1e293b" />
    <rect x="7.4" y="35.4" width="13.2" height="4.4" rx="1" fill="#1e293b" />
    <rect x="7.4" y="14.6" width="13.2" height="17.4" rx="2.4" fill="#f59e0b" stroke="#d97706" stroke-width=".8" />
    <rect x="10.8" y="17.1" width="6.4" height="3" rx="1" fill="#fef3c7" stroke="#d97706" stroke-width=".6" />
    <rect x="10.8" y="25.4" width="6.4" height="3" rx="1" fill="#fef3c7" stroke="#d97706" stroke-width=".6" />
    <circle cx="9" cy="5.1" r="1.1" fill="#dc2626" stroke="none" />
    <circle cx="19" cy="5.1" r="1.1" fill="#dc2626" stroke="none" />
  </g>
</svg>`;

export function vehicleSvg(kind: RouteKind): string {
  return kind === "school" ? SCHOOL_BUS : AMBULANCE;
}
