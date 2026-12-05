import { defineConfig, devices } from "@playwright/test";

// Capturas visuais das telas com a API mockada (ver e2e/visual.spec.ts).
// Sempre contra o build + preview, nunca contra o dev server.
export default defineConfig({
  testDir: "./e2e",
  outputDir: "./e2e/.resultados",
  fullyParallel: false,
  workers: 1,
  reporter: "line",
  use: {
    baseURL: "http://localhost:4183",
    ...devices["Desktop Chrome"],
    viewport: { width: 1440, height: 900 },
    locale: "pt-BR",
    timezoneId: "America/Belem",
  },
  webServer: {
    command: "npm run build && npx vite preview --port 4183 --strictPort",
    url: "http://localhost:4183",
    reuseExistingServer: false,
    timeout: 180_000,
  },
});
