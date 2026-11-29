"use client";
// The dashboard needs the browser (MapLibre, canvas, fetch of local files): render it on the client only.
// The cinematic introduction sits on top of it, so the data and the map load underneath while it plays.
import dynamic from "next/dynamic";

const Dashboard = dynamic(() => import("@/components/Dashboard"), {
  ssr: false,
  loading: () => <div className="loading">Chargement…</div>,
});
const Intro = dynamic(() => import("@/components/Intro"), { ssr: false });

export default function Page() {
  return (
    <>
      <Dashboard />
      <Intro />
    </>
  );
}
