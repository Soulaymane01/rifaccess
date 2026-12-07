import type { Metadata } from "next";
import type { ReactNode } from "react";

export const metadata: Metadata = {
  title: "Méthode & limites — RifAccess",
};

export default function MethodLayout({ children }: { children: ReactNode }) {
  return children;
}
