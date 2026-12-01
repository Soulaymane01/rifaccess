"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { setState, useUI } from "@/lib/store";
import { Logo, SidebarIcon, type SidebarIconName } from "./icons";

type NavItem = { href: string; label: string; icon: SidebarIconName };

const NAV: NavItem[] = [
  { href: "/", label: "Dashboard", icon: "dashboard" },
  { href: "/assistant", label: "Assistant", icon: "assistant" },
  { href: "/carte", label: "Carte d'enclavement", icon: "map" },
  { href: "/douars", label: "Douars prioritaires", icon: "douars" },
  { href: "/scenarios", label: "Scénarios d'investissement", icon: "scenarios" },
  { href: "/brief", label: "Fiche de synthèse", icon: "brief" },
];

const STORAGE_KEY = "rifaccess-sidebar-collapsed";

export default function Sidebar() {
  const pathname = usePathname();
  const copilotOpen = useUI((s) => s.copilotOpen);
  const [collapsed, setCollapsed] = useState(false);

  // Restore the preference once. The inline script in layout.tsx applies the
  // same class before hydration, so a collapsed sidebar does not flash open.
  useEffect(() => {
    let stored = false;
    try { stored = localStorage.getItem(STORAGE_KEY) === "1"; } catch { /* private mode */ }
    setCollapsed(stored);
    document.body.classList.toggle("side-collapsed", stored);
  }, []);

  function toggle() {
    const next = !collapsed;
    setCollapsed(next);
    document.body.classList.toggle("side-collapsed", next);
    try { localStorage.setItem(STORAGE_KEY, next ? "1" : "0"); } catch { /* private mode */ }
  }

  const currentPath = pathname.replace(/\/+$/, "") || "/";
  const active = (href: string) => (href === "/" ? currentPath === "/" : currentPath === href || currentPath.startsWith(`${href}/`));

  return (
    <aside className={`side${collapsed ? " collapsed" : ""}`} aria-label="Navigation principale">
      <div className="side-top">
        <Link href="/" className="logo" title="RifAccess — accueil">
          <Logo />
          <span className="logo-text">
            <b>RIFACCESS</b>
            <small>Indice d&apos;accès rural</small>
          </span>
        </Link>
      </div>

      <nav className="nav">
        {NAV.map((item) => (
          <Link key={item.href} href={item.href} className={active(item.href) ? "on" : ""} aria-current={active(item.href) ? "page" : undefined} title={collapsed ? item.label : undefined}>
            <span className="nav-ico"><SidebarIcon name={item.icon} /></span>
            <span className="nav-label">{item.label}</span>
          </Link>
        ))}
      </nav>

      <div className="side-bottom">
        {currentPath !== "/assistant" && (
          <button
            type="button"
            className={`side-ai${copilotOpen ? " on" : ""}`}
            onClick={() => setState({ copilotOpen: true })}
            aria-label="Ouvrir l'assistant RifAccess"
            title="Assistant RifAccess (⌘K)"
          >
            <span className="nav-ico"><SidebarIcon name="assistant" /></span>
            <span className="side-ai-label">Assistant IA</span>
            <span className="side-ai-kbd">⌘K</span>
          </button>
        )}
        <Link href="/method" className={`side-help${active("/method") ? " on" : ""}`} aria-current={active("/method") ? "page" : undefined} title="Méthode, sources, limites et hypothèses">
          <span className="nav-ico"><SidebarIcon name="help" /></span>
          <span className="help-label">Aide &amp; méthodologie</span>
        </Link>
        <button
          type="button"
          className="side-toggle"
          aria-expanded={!collapsed}
          aria-label={collapsed ? "Déployer le menu" : "Réduire le menu"}
          title={collapsed ? "Déployer le menu" : "Réduire le menu"}
          onClick={toggle}
        >
          <SidebarIcon name="collapse" />
          <span className="side-toggle-label">{collapsed ? "Déployer" : "Réduire"}</span>
        </button>
      </div>
    </aside>
  );
}
