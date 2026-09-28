import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  output: "standalone",
  poweredByHeader: false,
  experimental: {
    serverActions: {
      // Case CSV uploads go through a Server Action; the 1 MB default caps
      // an import at ~12,000 rows, a 50,000-case incident is ~4 MB.
      bodySizeLimit: "10mb",
    },
  },
};

export default nextConfig;
