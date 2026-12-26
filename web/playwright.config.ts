import { defineConfig } from "@playwright/test";

// `public` needs only the static build. `studio` starts the local Python server on a temporary workspace.
export default defineConfig({
  testDir: "tests/e2e",
  globalSetup: "./tests/e2e/setup.ts",
  timeout: 60_000,
  fullyParallel: true,
  workers: 4,
  forbidOnly: Boolean(process.env.CI),
  reporter: [["list"]],
  use: { browserName: "chromium", actionTimeout: 10_000, viewport: { width: 1440, height: 900 }, colorScheme: "dark", launchOptions: { args: ["--enable-unsafe-swiftshader"] } },
  projects: [
    { name: "public", testMatch: /public.*\.spec\.ts/, use: { baseURL: "http://127.0.0.1:4173/dreamlab/" } },
    { name: "studio", testMatch: /studio.*\.spec\.ts/ },
  ],
  webServer: { command: "node scripts/serve.mjs 4173 /dreamlab/", url: "http://127.0.0.1:4173/dreamlab/", reuseExistingServer: false },
});
