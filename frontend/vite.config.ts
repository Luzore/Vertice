import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// In development the dashboard runs on its own port and asks the API of `make dev`.
const API = "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    port: 5173,
    proxy: {
      "/api": API,
      "/ws": { target: API, ws: true },
    },
  },
  build: {
    outDir: "dist",
    sourcemap: false,
    // The node graph and the charts are only fetched when their panel is shown.
    chunkSizeWarningLimit: 700,
  },
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: ["./src/test-setup.ts"],
  },
});
