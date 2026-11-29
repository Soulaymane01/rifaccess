"use client";
// Map HUD: the floating controls of the map view live in three layout zones (left column, right column, bottom bar)
// instead of independent fixed boxes. A zone is a flex column, so opening a panel pushes its neighbours away;
// useFlip animates every move, and HudControls brings the MapLibre buttons into the right column.
import type { ReactNode, RefObject } from "react";
import { useEffect, useLayoutEffect, useRef } from "react";
import { getState, setState, subscribe, type UIState } from "@/lib/store";

const EASE = "cubic-bezier(.2, .8, .2, 1)";

/**
 * FLIP animation of a zone's children: whenever one of them changes size (a panel opens or closes) or appears,
 * every child that moved slides from its old position to the new one, and a new child fades in.
 */
export function useFlip(ref: RefObject<HTMLElement | null>): void {
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const reduce = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    const snap = () => new Map(Array.from(el.children).map((c) => [c, c.getBoundingClientRect()] as const));
    let last = snap();
    const run = () => {
      const now = snap();
      if (!reduce) {
        for (const [c, r] of now) {
          const p = last.get(c);
          if (!p) { if (r.height > 0) (c as HTMLElement).animate([{ opacity: 0, transform: "translateY(6px)" }, { opacity: 1, transform: "none" }], { duration: 200, easing: EASE }); continue; }
          // A panel that opened or closed animates itself (CSS); only the controls it pushed slide.
          if (Math.abs(p.height - r.height) > 1 || Math.abs(p.width - r.width) > 1) continue;
          const dx = p.left - r.left, dy = p.top - r.top;
          if (Math.abs(dx) > 1 || Math.abs(dy) > 1) {
            // The old rect includes any move still running: restart from where the element is drawn now.
            for (const a of (c as HTMLElement).getAnimations()) a.cancel();
            (c as HTMLElement).animate([{ transform: `translate(${dx}px, ${dy}px)` }, { transform: "none" }], { duration: 280, easing: EASE });
          }
        }
      }
      last = now;
    };
    // ResizeObserver callbacks run after layout and before paint: the move starts on the very first frame.
    const ro = new ResizeObserver(run);
    const watch = () => { ro.disconnect(); ro.observe(el); for (const c of Array.from(el.children)) ro.observe(c); };
    watch();
    const mo = new MutationObserver(() => { watch(); run(); });
    mo.observe(el, { childList: true });
    return () => { ro.disconnect(); mo.disconnect(); };
  }, [ref]);
}

/** One HUD zone (flex column or row) whose children animate when the layout changes. */
export function HudZone({ className, children }: { className: string; children: ReactNode }) {
  const ref = useRef<HTMLDivElement>(null);
  useFlip(ref);
  return <div className={className} ref={ref}>{children}</div>;
}

/**
 * Slot for the MapLibre buttons (zoom, compass, recentre, 3D, scale, attribution): their corner containers are moved
 * from the map into the right column of the HUD, so the douar card and the buttons share one column and never overlap.
 * They go back to the map when the HUD unmounts (other views).
 */
export function HudControls() {
  const slot = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const moved: Array<[HTMLElement, HTMLElement]> = [];
    let timer = 0;
    const grab = () => {
      const map = document.getElementById("map");
      const corners = map ? Array.from(map.querySelectorAll<HTMLElement>(".maplibregl-ctrl-top-right, .maplibregl-ctrl-bottom-right")) : [];
      if (!corners.length || !slot.current) { timer = window.setTimeout(grab, 150); return; }
      for (const c of corners) { if (c.parentElement) moved.push([c, c.parentElement]); slot.current.appendChild(c); }
      // Map credits stay one tap away (ⓘ) instead of a long line spreading over the map and the panels.
      const attrib = slot.current.querySelector<HTMLElement>(".maplibregl-ctrl-attrib");
      if (attrib) { attrib.removeAttribute("open"); attrib.classList.remove("maplibregl-compact-show"); }
    };
    grab();
    return () => { window.clearTimeout(timer); for (const [c, p] of moved) p.appendChild(c); };
  }, []);
  return <div className="hud-ctrl" ref={slot} />;
}

/**
 * Small screens (≤ 860 px): one panel at a time. Opening the legend, the douar card, the isolation panel or a
 * toolbar popover folds the others, so the map in the middle stays visible.
 */
export function HudPolicy() {
  useEffect(() => {
    const keys = (s: ReturnType<typeof getState>) => ({ legend: s.legendOpen, card: s.cardOpen, dist: s.distOpen, menu: !!s.mbarMenu });
    let prev = keys(getState());
    return subscribe(() => {
      const now = keys(getState());
      const opened = (Object.keys(now) as Array<keyof typeof now>).find((k) => now[k] && !prev[k]);
      prev = now;
      if (!opened || !window.matchMedia("(max-width: 860px)").matches) return;
      const patch: Partial<UIState> = {};
      if (opened !== "legend" && now.legend) patch.legendOpen = false;
      if (opened !== "card" && now.card) patch.cardOpen = false;
      if (opened !== "dist" && now.dist) patch.distOpen = false;
      if (opened !== "menu" && now.menu) patch.mbarMenu = "";
      if (Object.keys(patch).length) setState(patch);
    });
  }, []);
  return null;
}
