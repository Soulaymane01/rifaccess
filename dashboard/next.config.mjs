/** @type {import('next').NextConfig} */
const nextConfig = {
  // Static export: `npm run build` produces out/, servable by any static server (no Node needed for the demo).
  output: "export",
  images: { unoptimized: true },
  reactStrictMode: true,
};
export default nextConfig;
