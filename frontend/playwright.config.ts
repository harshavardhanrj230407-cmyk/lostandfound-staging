import { defineConfig, devices } from "@playwright/test";

const pythonCmd = process.env.PYTHON_CMD || "python";
const useSystemChrome = process.env.FINDIT_E2E_CHROME === "1";

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  workers: 1,
  retries: process.env.CI ? 1 : 0,
  timeout: 45_000,
  expect: {
    timeout: 10_000,
  },
  reporter: [["list"], ["html", { open: "never" }]],
  use: {
    baseURL: "http://localhost:3000",
    trace: "on-first-retry",
    screenshot: "only-on-failure",
  },
  projects: [
    {
      name: "desktop",
      use: {
        ...devices["Desktop Chrome"],
        channel: useSystemChrome ? "chrome" : undefined,
        viewport: { width: 1280, height: 800 },
      },
    },
    {
      name: "mobile",
      use: {
        ...devices["Pixel 5"],
        channel: useSystemChrome ? "chrome" : undefined,
        viewport: { width: 375, height: 812 },
      },
    },
  ],
  webServer: [
    {
      command: `${pythonCmd} ../backend/scripts/run_e2e_server.py`,
      url: "http://127.0.0.1:8000/ready",
      reuseExistingServer: !process.env.CI,
      timeout: 60_000,
    },
    {
      command: "npm run dev",
      url: "http://localhost:3000",
      reuseExistingServer: !process.env.CI,
      timeout: 90_000,
      env: {
        NEXT_PUBLIC_API_BASE_URL: "http://localhost:8000",
      },
    },
  ],
});
