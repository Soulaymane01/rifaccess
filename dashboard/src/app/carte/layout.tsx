import type { Metadata } from "next";
import type { ReactNode } from "react";

export const metadata: Metadata = {
  title: "Carte d'enclavement — RifAccess",
};

export default function CarteLayout({ children }: { children: ReactNode }) {
  return children;
}
