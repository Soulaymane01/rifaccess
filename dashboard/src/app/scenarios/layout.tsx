import type { Metadata } from "next";
import type { ReactNode } from "react";

export const metadata: Metadata = {
  title: "Scénarios d'investissement — RifAccess",
};

export default function ScenariosLayout({ children }: { children: ReactNode }) {
  return children;
}
