import type { Page } from "@playwright/test";
import { test, expect } from "./mock-api";
import {
  fixturesByPath,
  okhListFixture,
  whoamiAdminFixture,
} from "../src/test/fixtures";

/**
 * What one person leaves behind for the next one at the same computer.
 *
 * In a browser because the leak was in the wiring: each part was right alone,
 * and the saved query cache still held the key and the records.
 */
const KEY = "a-pasted-admin-key";
const PRIVATE = "Open Ventilator";

test.beforeEach(({ page: _page }, testInfo) => {
  test.skip(testInfo.project.name === "real-api", "mocked accounts only");
});

/** A node that shows its records only to whoever holds the key or session. */
async function serve(page: Page, session: { live: boolean }) {
  // On the context, so that a second tab talks to the same node.
  await page.unrouteAll();
  await page.context().route("**/v1/api/**", async (route) => {
    const { pathname } = new URL(route.request().url());
    const known = session.live || route.request().headers().authorization;
    if (pathname.endsWith("/identity/logout")) {
      // Slow, so anything asked again too early is still answered as them.
      await new Promise((done) => setTimeout(done, 300));
      session.live = false;
      return route.fulfill({ json: { signed_out: true } });
    }
    if (pathname.endsWith("/identity/whoami") && !known) {
      return route.fulfill({ status: 401, json: { detail: "Not signed in" } });
    }
    if (pathname === "/v1/api/okh" && !known) {
      return route.fulfill({ json: { ...okhListFixture, items: [] } });
    }
    return route.fulfill({ json: fixturesByPath[pathname] ?? {} });
  });
}

const saved = (page: Page) =>
  page.evaluate(() => JSON.stringify({ ...localStorage }));

async function expectNoRecords(page: Page) {
  await page.goto("/okh");
  await expect(page.locator("html")).toHaveAttribute("data-fetching", "0");
  await expect(page.getByRole("heading", { name: "Designs" })).toBeVisible();
  await expect(page.getByText(PRIVATE)).toHaveCount(0);
}

test("a pasted key and what it showed are gone with the tab", async ({
  page,
}) => {
  await serve(page, { live: false });
  await page.goto("/settings/session");
  await page.getByLabel("Token").fill(KEY);
  await page.getByRole("button", { name: "Save" }).click();
  await expect(
    page.getByRole("region", { name: "Current identity" }),
  ).toContainText(whoamiAdminFixture.name);
  await page.goto("/okh");
  await expect(page.getByText(PRIVATE).first()).toBeVisible();
  await page.waitForTimeout(1500); // The cache is written once a second.
  expect(await saved(page)).not.toContain(KEY);

  const next = await page.context().newPage();
  await page.close();
  await expectNoRecords(next);
});

test("signing out takes the person's records with them", async ({ page }) => {
  await serve(page, { live: true });
  await page.addInitScript(() => {
    if (!sessionStorage.getItem("seeded")) {
      sessionStorage.setItem("seeded", "1");
      localStorage.setItem("ohm_session_hint", "1");
    }
  });
  await page.goto("/okh");
  await expect(page.getByText(PRIVATE).first()).toBeVisible();
  await page.waitForTimeout(1500);
  expect(await saved(page), "calibration: it was saved").toContain(PRIVATE);

  await page.goto("/account");
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(
    page.getByRole("banner").getByRole("link", { name: "Sign in" }),
  ).toBeVisible();
  await page.waitForTimeout(1800);
  expect(await saved(page)).not.toContain(PRIVATE);
  await expectNoRecords(page);
});
