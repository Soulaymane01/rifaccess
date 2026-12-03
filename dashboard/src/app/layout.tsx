import type { Metadata } from "next";
import type { ReactNode } from "react";
import "maplibre-gl/dist/maplibre-gl.css";
import "./globals.css";

export const metadata: Metadata = {
  title: "RifAccess — Dashboard",
  description: "Indice d'accès rural : mesurer l'enclavement des douars et comparer les options d'investissement dans les 8 provinces TTH.",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="fr">
      <head>
        <link rel="preconnect" href="https://fonts.googleapis.com" />
        {/* eslint-disable-next-line @next/next/no-page-custom-font */}
        <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&family=Noto+Naskh+Arabic:wght@600;700&display=swap" rel="stylesheet" />
      </head>
      <body className="view-map" suppressHydrationWarning>
        <script
          dangerouslySetInnerHTML={{
            __html: `try{if(localStorage.getItem("rifaccess-sidebar-collapsed")==="1")document.body.classList.add("side-collapsed")}catch(e){}`,
          }}
        />
        {children}
      </body>
    </html>
  );
}
