"use client";

import { useEffect, useState } from "react";

type InstallPromptEvent = Event & {
  prompt: () => Promise<void>;
  userChoice: Promise<{ outcome: "accepted" | "dismissed" }>;
};

const SNOOZE_KEY = "rifaccess-install-snoozed-until";
const SNOOZE_MS = 14 * 24 * 60 * 60 * 1000; // don't nag for two weeks after a dismissal

function readSnooze(): boolean {
  try {
    const until = Number(localStorage.getItem(SNOOZE_KEY) || 0);
    return Number.isFinite(until) && until > Date.now();
  } catch {
    return false;
  }
}

function isStandalone(): boolean {
  const iosStandalone = (navigator as Navigator & { standalone?: boolean }).standalone === true;
  return iosStandalone || window.matchMedia("(display-mode: standalone)").matches;
}

function isIos(): boolean {
  return (
    /iphone|ipad|ipod/i.test(navigator.userAgent) ||
    (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1)
  );
}

/**
 * Registers the service worker (production only) and offers to install the PWA.
 * iOS Safari has no beforeinstallprompt event, so it gets a short Share hint.
 */
export default function PwaRegister() {
  const [promptEvent, setPromptEvent] = useState<InstallPromptEvent | null>(null);
  const [visible, setVisible] = useState(false);
  const [iosHint, setIosHint] = useState(false);

  useEffect(() => {
    if (process.env.NODE_ENV !== "production") return;
    if (!("serviceWorker" in navigator)) return;
    const register = () => {
      navigator.serviceWorker.register("/sw.js", { scope: "/" }).catch((error) => {
        console.warn("[RifAccess] Service worker non enregistré :", error);
      });
    };
    if (document.readyState === "complete") register();
    else window.addEventListener("load", register, { once: true });
    return () => window.removeEventListener("load", register);
  }, []);

  useEffect(() => {
    if (process.env.NODE_ENV !== "production") return;
    if (isStandalone() || readSnooze()) return;

    const onBeforeInstall = (event: Event) => {
      event.preventDefault(); // keep the browser's mini-infobar out of the way
      setPromptEvent(event as InstallPromptEvent);
      if (!readSnooze()) setVisible(true);
    };
    const onInstalled = () => {
      setVisible(false);
      setPromptEvent(null);
    };

    window.addEventListener("beforeinstallprompt", onBeforeInstall);
    window.addEventListener("appinstalled", onInstalled);

    const ios = isIos();
    if (ios) {
      setIosHint(true);
      setVisible(true);
    }

    return () => {
      window.removeEventListener("beforeinstallprompt", onBeforeInstall);
      window.removeEventListener("appinstalled", onInstalled);
    };
  }, []);

  const dismiss = () => {
    setVisible(false);
    try {
      localStorage.setItem(SNOOZE_KEY, String(Date.now() + SNOOZE_MS));
    } catch {
      /* private mode: just hide for this session */
    }
  };

  const install = async () => {
    if (!promptEvent) return;
    try {
      await promptEvent.prompt();
      const choice = await promptEvent.userChoice;
      if (choice.outcome === "accepted") setVisible(false);
      else dismiss();
    } catch {
      dismiss();
    } finally {
      setPromptEvent(null);
    }
  };

  if (!visible) return null;

  return (
    <aside className="pwa-install" aria-label="Installer RifAccess">
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img className="pwa-install-icon" src="/icons/icon-192.png" alt="" width={38} height={38} />
      <div className="pwa-install-text">
        <b>Installer RifAccess</b>
        <span>{iosHint ? "Partage → « Sur l’écran d’accueil »" : "Accès rapide, plein écran et hors ligne."}</span>
      </div>
      {iosHint ? (
        <button type="button" className="pwa-install-action" onClick={dismiss}>
          OK
        </button>
      ) : (
        <button type="button" className="pwa-install-action" onClick={install}>
          Installer
        </button>
      )}
      <button
        type="button"
        className="pwa-install-close"
        onClick={dismiss}
        aria-label="Masquer la proposition d’installation"
      >
        ×
      </button>
    </aside>
  );
}
