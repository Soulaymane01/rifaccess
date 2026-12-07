import type { Metadata } from "next";
import type { ReactNode } from "react";

export const metadata: Metadata = {
  title: "Fiche de synthèse — RifAccess",
};

export default function BriefLayout({ children }: { children: ReactNode }) {
  return children;
}
