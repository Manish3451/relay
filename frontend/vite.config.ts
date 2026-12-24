import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// Dev: the UI on :5180 forwards API, WebSocket and Twilio paths to FastAPI on :8030.
// Production: FastAPI serves the built files from the same origin, so no proxy exists there.
const API = "http://localhost:8030";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  build: { outDir: "dist", chunkSizeWarningLimit: 900 },
  server: {
    port: 5180,
    strictPort: true,
    proxy: {
      "/api": API,
      "/v1": API,
      "/telephony": API,
      "/ws": { target: API.replace("http", "ws"), ws: true },
    },
  },
});
