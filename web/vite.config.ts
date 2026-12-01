import { defineConfig } from "vite";

// The browser talks only to the host app (context/4 section 3): /ws and /api go to :8000.
export default defineConfig({
  server: {
    port: 5173,
    strictPort: true,
    proxy: {
      "/ws": { target: "ws://127.0.0.1:8000", ws: true },
      "/api": { target: "http://127.0.0.1:8000" },
    },
  },
  build: { target: "es2022", chunkSizeWarningLimit: 900 },
});
