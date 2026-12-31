import { test, expect } from "./mock-api";
import { expectNoA11yViolations } from "./a11y";
import { lockedAdminFixture, whoamiAdminFixture } from "../src/test/fixtures";

/** The two places an admin is asked for their password, as they look. */
test.beforeEach(async ({ page }, testInfo) => {
  test.skip(testInfo.project.name === "real-api", "mocked accounts only");
  await page.addInitScript(() => localStorage.setItem("ohm_session_hint", "1"));
});

for (const width of [1280, 320]) {
  test(`a locked admin is asked in place, at ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 800 });
    await page.route("**/v1/api/identity/whoami", (route) =>
      route.fulfill({ json: lockedAdminFixture }),
    );
    await page.goto("/settings/keys");
    await expect(
      page.getByLabel("Your password", { exact: true }),
    ).toBeVisible();
    await expect(page.getByRole("heading", { name: "Scripts" })).toHaveCount(0);
    await expectNoA11yViolations(page);
  });

  test(`access that has locked is asked for on top, at ${width}px`, async ({
    page,
  }) => {
    await page.setViewportSize({ width, height: 800 });
    await page.route("**/v1/api/identity/whoami", (route) =>
      route.fulfill({ json: { ...whoamiAdminFixture, admin_role: true } }),
    );
    await page.route("**/v1/api/identity/setup-links", (route) =>
      route.request().method() === "POST"
        ? route.fulfill({
            status: 403,
            json: { detail: "Enter it.", reason: "admin_password_needed" },
          })
        : route.fallback(),
    );
    await page.goto("/settings/keys");
    await expect(page.getByText(/Admin access is unlocked/)).toBeVisible();
    await page.getByLabel("Display name").fill("Fab Lab");
    await page.getByRole("button", { name: "Add a person" }).click();
    await expect(
      page.getByRole("dialog", { name: "Enter your password" }),
    ).toBeVisible();
    await expect(
      page.getByLabel("Your password", { exact: true }),
    ).toBeFocused();
    await expectNoA11yViolations(page);
    await page.keyboard.press("Escape");
    await expect(page.getByLabel("Display name")).toHaveValue("Fab Lab");
    await expect(page.getByText(/this was not done/).first()).toBeVisible();
  });
}
