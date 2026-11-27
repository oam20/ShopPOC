import type { NextConfig } from "next";

const internalApiUrl = process.env.INTERNAL_API_URL || "http://api:8000";

const nextConfig: NextConfig = {
  output: "standalone",
  async rewrites() {
    // Proxy browser /api/* requests to FastAPI so web + API share one origin (ADR-005).
    return [
      {
        source: "/api/:path*",
        destination: `${internalApiUrl}/api/:path*`,
      },
    ];
  },
};

export default nextConfig;
