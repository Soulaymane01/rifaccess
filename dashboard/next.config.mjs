/** @type {import('next').NextConfig} */
const nextConfig = {
  // Static export: `npm run build` produces out/, servable by any static server.
  output: "export",
  trailingSlash: true, // /douars/ -> douars/index.html; works on simple static hosts
  images: { unoptimized: true },
  reactStrictMode: true,
  agentRules: false,
};
export default nextConfig;
