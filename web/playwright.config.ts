import { defineConfig } from "@playwright/test";

// Runs against the real Next.js server (`npm run build && npm start`) and the FastAPI backend (BACKEND_URL).
export default defineConfig({
  testDir: "tests/e2e",
  use: { baseURL: process.env.WEB_URL ?? "http://localhost:3000", trace: "retain-on-failure" },
  webServer: process.env.WEB_URL ? undefined : { command: "npm run start", port: 3000, reuseExistingServer: true },
});
