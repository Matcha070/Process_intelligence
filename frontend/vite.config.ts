import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// The SPA calls /api/*; in dev Vite forwards it to FastAPI (uvicorn on :8000).
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/api": {
        target: process.env.UPI_API_URL ?? "http://localhost:8000",
        changeOrigin: true,
        rewrite: (path) => path.replace(/^\/api/, ""),
      },
    },
  },
});
