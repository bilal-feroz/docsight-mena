import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  reactStrictMode: true,
  // Small, self-contained server bundle for the Docker runtime image.
  output: "standalone",
};

export default nextConfig;
