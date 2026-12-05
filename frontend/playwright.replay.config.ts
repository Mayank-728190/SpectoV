import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "./replay",
  workers: 1,
  use: {
    headless: true,
    channel: process.env.PW_CHANNEL || undefined,
    serviceWorkers: "block",
  },
});
