import type { Metadata, Viewport } from "next";
import type { ReactNode } from "react";
import "maplibre-gl/dist/maplibre-gl.css";
import "./globals.css";
import PwaRegister from "@/components/PwaRegister";

export const metadata: Metadata = {
  title: "Dashboard — RifAccess",
  description: "Indice d'accès rural : mesurer l'enclavement des douars et comparer les options d'investissement dans les 8 provinces TTH.",
  applicationName: "RifAccess",
  manifest: "/manifest.json",
  formatDetection: { telephone: false },
  appleWebApp: {
    capable: true,
    title: "RifAccess",
    statusBarStyle: "default",
  },
  icons: {
    icon: [
      { url: "/icons/icon-192.png", sizes: "192x192", type: "image/png" },
      { url: "/icons/icon-512.png", sizes: "512x512", type: "image/png" },
    ],
    apple: [{ url: "/icons/apple-touch-icon.png", sizes: "180x180", type: "image/png" }],
  },
  other: {
    "mobile-web-app-capable": "yes",
  },
};

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  viewportFit: "cover",
  themeColor: "#0b3b66",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="fr">
      <head>
        <link rel="preconnect" href="https://fonts.googleapis.com" />
        {/* eslint-disable-next-line @next/next/no-page-custom-font */}
        <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&family=Noto+Naskh+Arabic:wght@600;700&display=swap" rel="stylesheet" />
        {/*
          MapLibre and fetch cancellation (route changes, map teardown, timeouts)
          produce expected AbortError rejections. They are not application errors,
          but the Next dev overlay reports them as unhandled runtime errors.
          Suppress only AbortError; every other rejection still reaches the overlay.
        */}
        <script
          dangerouslySetInnerHTML={{
            __html: `(function(){window.addEventListener("unhandledrejection",function(event){var reason=event.reason;if(!reason)return;var name=String(reason.name||"");var message=String(reason.message||"");if(name==="AbortError"||/aborted without reason/i.test(message)){event.preventDefault();event.stopImmediatePropagation();if(window.console&&console.debug)console.debug("[RifAccess] cancelled request ignored:",message);}});})();`,
          }}
        />
      </head>
      <body className="view-map" suppressHydrationWarning>
        <script
          dangerouslySetInnerHTML={{
            __html: `try{if(localStorage.getItem("rifaccess-sidebar-collapsed")==="1")document.body.classList.add("side-collapsed")}catch(e){}`,
          }}
        />
        <PwaRegister />
        {children}
      </body>
    </html>
  );
}
