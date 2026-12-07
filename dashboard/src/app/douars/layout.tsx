import type { Metadata } from "next";
import type { ReactNode } from "react";

export const metadata: Metadata = {
  title: "Douars prioritaires — RifAccess",
};

export default function DouarsLayout({ children }: { children: ReactNode }) {
  return children;
}
