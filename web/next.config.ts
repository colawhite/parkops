import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  output: "standalone", // small Docker image (see web/Dockerfile)
};

export default nextConfig;
