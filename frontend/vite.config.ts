/**
 * Vite builds and serves the page; Vitest, configured here too, runs its tests.
 *
 * In development the API runs on its own port. Proxying it, and its docs, keeps the browser
 * on one origin, so the page calls relative URLs and no CORS has to be configured.
 */

import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

const API_URL = "http://localhost:8000";

export default defineConfig({
  plugins: [react()],
  server: {
    proxy: { "/api": API_URL, "/docs": API_URL, "/openapi.json": API_URL },
  },
  test: {
    environment: "jsdom",
    setupFiles: ["./src/test/setup.ts"],
    restoreMocks: true,
    // One time zone on every machine, so tests of local dates give the same answer.
    env: { TZ: "Africa/Tunis" },
  },
});
