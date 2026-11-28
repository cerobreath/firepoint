/// <reference types="vitest/config" />
import { resolve } from "node:path"

import tailwindcss from "@tailwindcss/vite"
import react from "@vitejs/plugin-react"
import { defineConfig } from "vite"

const api = process.env.FP_API_PROXY ?? "http://localhost:8080"

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: {
    alias: {
      "@": resolve(import.meta.dirname, "./src"),
    },
  },
  optimizeDeps: { exclude: ["maplibre-gl"] },
  server: {
    proxy: {
      "/api": { target: api, changeOrigin: false, xfwd: true },
      "/healthz": api,
      "/readyz": api,
    },
  },
  build: {
    outDir: process.env.FP_WEB_OUT ?? "../src/firepoint_ground/static",
    emptyOutDir: true,
    chunkSizeWarningLimit: 1500,
  },
  test: {
    globals: true,
    environment: "jsdom",
    setupFiles: "./src/testing/setup-tests.ts",
    include: ["src/**/*.test.{ts,tsx}", "architecture/**/*.test.ts"],
    exclude: ["**/node_modules/**"],
    coverage: { include: ["src/**"] },
  },
})
