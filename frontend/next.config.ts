import type { NextConfig } from "next";

// On Vercel, a missing address would build a site that looks fine but cannot reach the backend.
if (process.env.VERCEL && !process.env.BUSINESSPULSE_API_URL) {
  throw new Error("Set BUSINESSPULSE_API_URL in the Vercel project to the backend's address.");
}
const API_URL = (process.env.BUSINESSPULSE_API_URL ?? "http://127.0.0.1:8000").replace(/\/+$/, "");

const nextConfig: NextConfig = {
  cacheComponents: true,
  partialPrefetching: true,
  rewrites: () => [{ source: "/api/:path*", destination: `${API_URL}/api/:path*` }],
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
