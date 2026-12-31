import { test, expect } from "@playwright/test";
import { ohmAsBootstrap } from "./ohm";
import { newVisitor } from "./people";
import { shot } from "./shot";

/**
 * Someone who has just installed a node opens the link it printed, becomes its
 * admin and gets to its storage settings. They never paste a key.
 */
const PASSWORD = "a much longer phrase";

test("@new-visitor sets up a new node with the link it printed", async ({
  browser,
}, testInfo) => {
  // Only a node with no admin gives this link, and other stories make admins.
  const accounts = await ohmAsBootstrap<{ id: string; admin: boolean }[]>([
    "identity",
    "accounts",
    "list",
  ]);
  for (const { id } of accounts.filter((account) => account.admin)) {
    await ohmAsBootstrap(["identity", "accounts", "remove-admin", id]);
  }
  const link = await ohmAsBootstrap<{ token: string }>([
    "identity",
    "setup-link",
    "create",
    "--admin",
  ]);
  const { context, page } = await newVisitor(browser);
  const main = page.getByRole("main");

  try {
    await test.step("the link asks how they will sign in", async () => {
      await page.goto(`/setup#${link.token}`);
      await expect(main.getByText(/the admin of this node/)).toBeVisible();
      await main
        .getByLabel("Username")
        .fill(`owner-${Date.now().toString(36)}`);
      await main.getByLabel("Password").fill(PASSWORD);
      await main.getByLabel("Display name").fill("Mitra");
      await shot(page, testInfo, "first-admin-01-choose");
      await main.getByRole("button", { name: "Set up account" }).click();
      await page.getByLabel("I have saved this recovery code").check();
      await page.getByRole("button", { name: "Continue" }).click();
      await shot(page, testInfo, "first-admin-02-first-steps");
    });

    await test.step("their password opens the storage settings", async () => {
      await main
        .getByRole("link", { name: "Choose where this node keeps its data" })
        .click();
      await main.getByLabel("Your password", { exact: true }).fill(PASSWORD);
      await main.getByRole("button", { name: "Unlock admin access" }).click();
      await expect(
        main.getByRole("heading", { name: "Change backend" }),
      ).toBeVisible();
      await shot(page, testInfo, "first-admin-03-storage");
    });

    await test.step("no key was put in the browser", async () => {
      const key = await page.evaluate(() =>
        sessionStorage.getItem("ohm_api_key"),
      );
      expect(key).toBeNull();
    });
  } finally {
    await context.close();
  }
});
