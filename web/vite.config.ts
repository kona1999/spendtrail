import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  // Sub-path deploys (GitHub Pages demo at /spendtrail/) set VITE_BASE; the
  // Docker/App Service build serves from the root.
  base: process.env.VITE_BASE ?? "/",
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
    rollupOptions: {
      output: {
        // Split rarely-changing vendor libs into their own chunks so they stay
        // cached across app deploys (users only re-download the small app chunk
        // when our code changes). Plotly is already its own lazy chunk.
        manualChunks: {
          "react-vendor": ["react", "react-dom", "react-router-dom"],
          "data-vendor": ["@tanstack/react-query", "@supabase/supabase-js", "axios"],
        },
      },
    },
  },
});
