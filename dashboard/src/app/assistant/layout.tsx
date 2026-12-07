import type { Metadata } from "next";
import type { ReactNode } from "react";

export const metadata: Metadata = {
  title: "Assistant — RifAccess",
};

export default function AssistantLayout({ children }: { children: ReactNode }) {
  return children;
}
