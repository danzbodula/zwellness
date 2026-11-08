import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// The backend serves dist/. For development, `npm run dev` forwards data calls to a backend on 8930.
const api = ["/login", "/logout", "/status", "/notes", "/ask", "/books", "/sources", "/sites", "/research",
  "/protocols", "/labs", "/corrections", "/jobs"];

export default defineConfig({
  plugins: [react()],
  base: "./",
  build: { outDir: "dist", emptyOutDir: true, assetsInlineLimit: 0 },
  server: {
    host: "127.0.0.1",
    port: 5173,
    proxy: Object.fromEntries(api.map((p) => [p, "http://127.0.0.1:8930"])),
  },
});
