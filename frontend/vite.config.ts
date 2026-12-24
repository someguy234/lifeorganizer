import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/api": {
        target: "http://127.0.0.1:8765",
        changeOrigin: true,
      },
      "/swagger": {
        target: "http://127.0.0.1:8765",
        changeOrigin: true,
      },
      "/docs": {
        target: "http://127.0.0.1:8765",
        changeOrigin: true,
      },
      "/redoc": {
        target: "http://127.0.0.1:8765",
        changeOrigin: true,
      },
      "/openapi.json": {
        target: "http://127.0.0.1:8765",
        changeOrigin: true,
      },
      "/openapi.yaml": {
        target: "http://127.0.0.1:8765",
        changeOrigin: true,
      },
    },
  },
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: "./src/testSetup.ts",
  },
});
