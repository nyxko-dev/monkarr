import type { NextConfig } from "next";

import packageJson from "./package.json";

/** Application version of `package.json` (written by `scripts/set-version.sh` on a tag build,
 * ADR 0009), inlined in the bundle for the login page: the string alone, not the manifest. */
const { version } = packageJson;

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
  env: { NEXT_PUBLIC_MONKARR_VERSION: version },
};

export default nextConfig;
