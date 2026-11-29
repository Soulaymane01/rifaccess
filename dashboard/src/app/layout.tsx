import type { Metadata } from "next";
import type { ReactNode } from "react";
import "maplibre-gl/dist/maplibre-gl.css";
import "./globals.css";
import { LOGO_SRC } from "@/lib/logo";

export const metadata: Metadata = {
  title: "RifAccess — Carte d'enclavement",
  description: "Indice d'accès rural : mesurer l'enclavement des douars (pilote Chefchaouen).",
  icons: { icon: LOGO_SRC },
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="fr">
      <head>
        <link rel="preconnect" href="https://fonts.googleapis.com" />
        {/* eslint-disable-next-line @next/next/no-page-custom-font */}
        <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&family=Noto+Naskh+Arabic:wght@600;700&display=swap" rel="stylesheet" />
      </head>
      <body className="view-map">{children}</body>
    </html>
  );
}
