import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./e2e",
  timeout: 180000,
  workers: 1,
  use: {
    browserName: "chromium",
    ...(process.env.KIP_BROWSER_CHANNEL ? {channel: process.env.KIP_BROWSER_CHANNEL} : {}),
    baseURL: "http://127.0.0.1:8765",
    actionTimeout: 12000,
    acceptDownloads: true,
    viewport: {width: 1440, height: 1050},
    screenshot: "off",
    trace: "off",
  },
});
