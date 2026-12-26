import { defineConfig } from "@playwright/test";

// Start the application with the fake OpenAI API first: see "Testing" in README.md.
export default defineConfig({
  testDir: "e2e",
  outputDir: "test-results",
  fullyParallel: true,
  workers: 4,
  timeout: 30_000,
  use: { baseURL: process.env.BASE_URL ?? "http://localhost:18081", browserName: "chromium" },
});
