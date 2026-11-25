"use client";
// The dashboard needs the browser (MapLibre, canvas, fetch of local files): render it on the client only.
import dynamic from "next/dynamic";

const Dashboard = dynamic(() => import("@/components/Dashboard"), {
  ssr: false,
  loading: () => <div className="loading">Chargement…</div>,
});

export default function Page() {
  return <Dashboard />;
}
