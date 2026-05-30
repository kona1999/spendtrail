import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    // Dev proxy: Vite forwards /api/* → FastAPI on :8000 and strips the /api
    // prefix. This mirrors how FastAPI routers behave in dev mode (no prefix).
    proxy: {
      "/api": {
        target: "http://localhost:8000",
        changeOrigin: true,
        rewrite: (p) => p.replace(/^\/api/, ""),
      },
    },
  },
  build: {
    // Output to web/dist — copied into the Docker image by the Dockerfile
    outDir: "dist",
    sourcemap: false,
  },
});
