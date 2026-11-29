"use client";
// The dashboard loads its data in the browser (MapLibre, canvas, local files).
// The initial render is a small loading state, so it is safe to prerender the shell.
import Dashboard from "@/components/Dashboard";

export default function Page() {
  return <Dashboard />;
}
