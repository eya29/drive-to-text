import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// The API runs on its own port in development. Proxying it (and its docs) keeps the browser on one origin,
// as in production where FastAPI serves the built app: no CORS to configure.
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
  },
});
