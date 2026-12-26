import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// Two separate builds from one source tree. The public entry can reach only the demo; the studio entry adds the API client.
export default defineConfig(({ mode }) => {
  const studio = mode === "studio";
  return {
    base: "./",
    plugins: [
      react(),
      {
        name: "entry",
        transformIndexHtml: { order: "pre", handler: (html) => html.replace("__ENTRY__", studio ? "studio" : "public") },
      },
    ],
    build: {
      outDir: studio ? "../src/dreamlab/studio/static" : "dist",
      emptyOutDir: true,
      sourcemap: false,
      assetsInlineLimit: 0,
      chunkSizeWarningLimit: 900,
    },
    server: {
      host: "127.0.0.1",
      port: studio ? 5174 : 5173,
      strictPort: true,
      proxy: studio ? { "/api": { target: "http://127.0.0.1:8765" } } : undefined,
    },
    preview: { host: "127.0.0.1" },
    test: { environment: "jsdom", include: ["tests/unit/**/*.test.{ts,tsx}"], setupFiles: ["tests/unit/setup.ts"], css: false },
  };
});
