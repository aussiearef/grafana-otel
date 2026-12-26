import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  build: { assetsInlineLimit: 0 }, // The Content Security Policy does not allow data: fonts.
  server: { proxy: { "/api": "http://localhost:8080" } },
  test: { environment: "jsdom", include: ["tests/**/*.test.{ts,tsx}"] },
});
