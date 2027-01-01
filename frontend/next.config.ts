import type { NextConfig } from "next";

// Only `next dev` uses this. In production Caddy sends these paths to the backend.
const backend = process.env.BACKEND_URL ?? "http://localhost:9000";

const config: NextConfig = {
  output: "standalone",
  agentRules: false,
  devIndicators: false,
  turbopack: {
    rules: { "*.css": { loaders: ["@tailwindcss/turbopack"], as: "*.css" } },
  },
  rewrites: async () =>
    process.env.NODE_ENV === "development"
      ? [{ source: "/api/:path*", destination: `${backend}/api/:path*` }]
      : [],
};

export default config;
