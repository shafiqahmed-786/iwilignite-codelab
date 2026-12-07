/** @type {import('next').NextConfig} */
const nextConfig = {
  output: "standalone",
  reactStrictMode: true,
  // monaco-editor ships ESM + CSS; let Next transpile it so the editor
  // can be bundled locally instead of loaded from a CDN at runtime.
  transpilePackages: ["monaco-editor"],
};
export default nextConfig;
