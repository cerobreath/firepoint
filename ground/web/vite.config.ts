/// <reference types="vitest/config" />
import { resolve } from "node:path"

import tailwindcss from "@tailwindcss/vite"
import react from "@vitejs/plugin-react"
import { defineConfig, type Plugin } from "vite"

import { THEME_BOOTSTRAP_SCRIPT } from "./src/lib/theme-bootstrap.ts"

const api = process.env.FP_API_PROXY ?? "http://localhost:8080"

const themeBootstrap = (): Plugin => ({
  name: "theme-bootstrap",
  transformIndexHtml: () => [
    { tag: "script", children: THEME_BOOTSTRAP_SCRIPT, injectTo: "head" },
  ],
})

export default defineConfig({
  plugins: [react(), tailwindcss(), themeBootstrap()],
  resolve: {
    alias: {
      "@": resolve(import.meta.dirname, "./src"),
    },
  },
  optimizeDeps: { exclude: ["maplibre-gl"] },
  server: {
    proxy: {
      "/api": { target: api, changeOrigin: false, xfwd: true },
      "/basemap": { target: api, changeOrigin: false },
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
    testTimeout: 20_000,
    include: ["src/**/*.test.{ts,tsx}", "architecture/**/*.test.ts"],
    exclude: ["**/node_modules/**"],
    coverage: { include: ["src/**"] },
  },
})
