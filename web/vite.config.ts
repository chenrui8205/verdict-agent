import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Dev: Vite on :5173 proxies the API to the FastAPI backend on :8000.
// Prod: `npm run build` emits ../verdict/serve/web_dist, which FastAPI serves at /.
export default defineConfig({
  plugins: [react()],
  build: { outDir: "../verdict/serve/web_dist", emptyOutDir: true },
  server: {
    port: 5173,
    proxy: {
      "/v1": { target: "http://localhost:8000", changeOrigin: true },
    },
  },
});
