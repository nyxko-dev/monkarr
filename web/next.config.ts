import type { NextConfig } from "next";

/**
 * Static export served by FastAPI on the same origin (ADR 0007).
 * No SSR, no middleware, no Next API routes, no image optimization, no remote fonts.
 */
const nextConfig: NextConfig = {
  output: "export",
  images: { unoptimized: true },
  reactStrictMode: true,
  poweredByHeader: false,
  // `/login` must resolve to `login.html` (the FastAPI static server tries `<path>.html`).
  trailingSlash: false,
};

export default nextConfig;
