import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Vite: the dev server (npm run dev) and the production bundler (npm run build).
export default defineConfig({
  plugins: [react()],
  server: { port: 5173 }, // the backend's CORS setting allows this origin
});
