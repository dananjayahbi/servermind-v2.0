import type { NextConfig } from "next";

const isExport = process.env.NEXT_OUTPUT === "export";
const backend = process.env.SERVERMIND_API_URL || "http://127.0.0.1:47831";

const nextConfig: NextConfig = {
  output: isExport ? "export" : undefined,
  trailingSlash: true,
  reactStrictMode: true,
  allowedDevOrigins: ["127.0.0.1", "localhost"],
  images: { unoptimized: true },
  experimental: {
    optimizePackageImports: ["lucide-react", "recharts", "date-fns"],
  },
  ...(isExport
    ? {}
    : {
        async rewrites() {
          return [
            {
              source: "/api/v1/:path*",
              destination: `${backend}/api/v1/:path*`,
            },
            {
              source: "/mcp",
              destination: `${backend}/mcp`,
            },
          ];
        },
      }),
};

export default nextConfig;
