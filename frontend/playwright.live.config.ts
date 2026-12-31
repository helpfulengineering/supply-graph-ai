import { defineConfig, devices } from "@playwright/test";

/**
 * Opens a site that is already running, after a release:
 *
 *     npm run check:live
 *
 * A config of its own because the main one starts a server, and because nothing
 * that runs against `e2e/` may ever reach a real node.
 */
export default defineConfig({
  testDir: "./live",
  outputDir: "./artifacts/live-results",
  // A page can be slow in the first moments after a deploy.
  retries: 2,
  use: {
    ...devices["Desktop Chrome"],
    baseURL: process.env.LIVE_URL ?? "https://www.openhardwaremanager.org",
  },
});
