import { defineConfig } from "@playwright/test";

// The API is mocked with page.route in the test, so only the UI server is started.
export default defineConfig({
  testDir: "./e2e",
  use: { baseURL: "http://localhost:3101" },
  webServer: {
    command: "npm run build && npx next start --port 3101",
    url: "http://localhost:3101",
    reuseExistingServer: !process.env.CI,
    timeout: 180_000,
  },
});
