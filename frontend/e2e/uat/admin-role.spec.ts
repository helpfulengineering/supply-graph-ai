import { test, expect, type Page } from "@playwright/test";
import { uatEnv } from "./env";
import { apiOk } from "./api";
import { field, ohmAsBootstrap } from "./ohm";
import { newVisitor, signIn } from "./people";
import { shot } from "./shot";

/**
 * A member is made an admin, and runs the node from the browser with their own
 * password instead of a pasted key.
 *
 * On every pull request, against a real node: the web app, the lock on the node
 * and the request that is held and sent again only meet here.
 */
const MEMBER_PASSWORD = "short phrase";
const ADMIN_PASSWORD = "a much longer phrase";

async function register(name: string): Promise<{ id: string; user: string }> {
  const user = `${name.toLowerCase()}-${Date.now().toString(36)}`;
  const made = (await apiOk(
    uatEnv().bootstrapKey,
    "POST",
    "/api/identity/register",
    {
      username: user,
      password: MEMBER_PASSWORD,
      display_name: name,
    },
  )) as Record<string, unknown>;
  return { id: field(made, "account_id"), user };
}

async function openSettings(page: Page, tab: string) {
  await page.getByRole("button", { name: "Site menu" }).click();
  await page
    .getByRole("dialog")
    .getByRole("link", { name: /^Settings/ })
    .click();
  await page
    .getByRole("navigation", { name: "Settings" })
    .getByRole("link", { name: tab })
    .click();
}

test("@new-visitor is made an admin and runs the node with their password", async ({
  browser,
}, testInfo) => {
  const grace = await register("Grace");
  const ada = await register("Ada");
  await ohmAsBootstrap(["identity", "accounts", "make-admin", grace.id]);
  const { context, page } = await newVisitor(browser);
  const main = page.getByRole("main");
  const created = `Lab ${grace.user}`;

  try {
    await test.step("Settings asks for the password, and for a longer one", async () => {
      await signIn(page, grace.user, MEMBER_PASSWORD, "Grace");
      await openSettings(page, "Keys & accounts");
      await main
        .getByLabel("Your password", { exact: true })
        .fill(MEMBER_PASSWORD);
      const unlock = main.getByRole("button", { name: "Unlock admin access" });
      await unlock.click();
      await main.getByLabel("New password").fill(ADMIN_PASSWORD);
      await shot(page, testInfo, "admin-role-01-longer-password");
      await unlock.click();
      await expect(main.getByText(/Admin access is unlocked/)).toBeVisible();
    });

    await test.step("access locks behind a half-filled form, which is still sent", async () => {
      await main.getByLabel("Display name").fill(created);
      const other = await context.newPage();
      await other.goto("/settings/keys");
      await other.getByRole("button", { name: "Lock now" }).click();
      await expect(
        other.getByLabel("Your password", { exact: true }),
      ).toBeVisible();
      await other.close();

      await main.getByRole("button", { name: "Create account" }).click();
      const box = page.getByRole("dialog", { name: "Enter your password" });
      await page.setViewportSize({ width: 360, height: 800 });
      await shot(page, testInfo, "admin-role-02-asked-again");
      await box
        .getByLabel("Your password", { exact: true })
        .fill(ADMIN_PASSWORD);
      await box.getByRole("button", { name: "Unlock admin access" }).click();
      await expect(box).toBeHidden();
      await expect(main.getByText(created, { exact: true })).toHaveCount(1);
      await page.setViewportSize({ width: 1280, height: 800 });
    });

    await test.step("makes another member an admin, and stops them being one", async () => {
      await page.goto("/people/members");
      const row = main.getByRole("listitem").filter({ hasText: ada.user });
      await row.getByRole("button", { name: /^Make admin/ }).click();
      await row
        .getByRole("group")
        .getByRole("button", { name: "Make admin" })
        .click();
      await expect(row.getByText("Admin", { exact: true })).toBeVisible();
      await shot(page, testInfo, "admin-role-03-members");
      await row.getByRole("button", { name: /^Remove admin/ }).click();
      await row
        .getByRole("group")
        .getByRole("button", { name: "Remove admin" })
        .click();
      await expect(
        row.getByRole("button", { name: /^Make admin/ }),
      ).toBeVisible();
    });

    await test.step("stops being an admin while signed in", async () => {
      await ohmAsBootstrap(["identity", "accounts", "remove-admin", grace.id]);
      await page.goto("/settings/keys");
      await expect(page).toHaveURL((url) => url.pathname === "/");
      await expect(
        page.getByRole("banner").getByRole("link", { name: "Grace" }),
      ).toBeVisible();
    });
  } finally {
    await context.close();
  }
});
