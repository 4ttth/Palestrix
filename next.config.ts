import type { NextConfig } from "next";

/*
 * WORKS_EXPORT=1 (scripts/build-works.mjs) builds the static demo for works.ssecka.tech: a static export under
 * /p/palestrix with NEXT_PUBLIC_DEMO=1, so the API client answers from lib/demo instead of a backend.
 * Without it, the build is the normal one.
 */
const works = process.env.WORKS_EXPORT === "1";
const basePath = "/p/palestrix";

const nextConfig: NextConfig = {
  images: {
    remotePatterns: [
      { protocol: "https", hostname: "picsum.photos" },
      { protocol: "https", hostname: "cdn.simpleicons.org" },
    ],
    ...(works ? { unoptimized: true } : {}),
  },
  ...(works
    ? { output: "export" as const, basePath, trailingSlash: true, env: { NEXT_PUBLIC_DEMO: "1", NEXT_PUBLIC_BASE_PATH: basePath } }
    : {}),
};

export default nextConfig;
