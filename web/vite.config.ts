import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// The API has no CORS yet, so in development Vite forwards API calls to it.
const api = "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react()],
  server: { proxy: { "/v1": api, "/healthz": api } },
});
