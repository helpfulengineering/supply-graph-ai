import { test, expect, type Page } from "@playwright/test";
import { uatEnv } from "./env";
import { newVisitor } from "./people";
import { shot } from "./shot";

/**
 * Someone who has never been here adds a workshop, leaves, and gets back in.
 *
 * Runs on every pull request, against a real node. It opens the home page and
 * from there only clicks: typing an address would hide a link that has gone
 * missing, and a missing link is how people were locked out before.
 */
const FIRST_PASSWORD = "a first long phrase";
const CHANGED_PASSWORD = "a changed long phrase";
const NEW_PASSWORD = "a second long phrase";

/** Keeps the recovery code shown once, and carries on. */
async function keepRecoveryCode(page: Page, heading: string): Promise<string> {
  const panel = page.getByRole("group", { name: heading });
  const code = await panel.locator("pre").innerText();
  await page.getByLabel("I have saved this recovery code").check();
  await page.getByRole("button", { name: "Continue" }).click();
  return code.trim();
}

async function expectAt(page: Page, path: string) {
  await expect(page).toHaveURL((url) => url.pathname === path);
}

for (const width of [1280, 360]) {
  test(`@new-visitor joins, adds a workshop and gets back in, at ${width}px`, async ({
    browser,
  }, testInfo) => {
    uatEnv(); // Refuses a node that was not declared disposable.
    const { context, page } = await newVisitor(browser);
    await page.setViewportSize({ width, height: 800 });
    const username = `visitor-${width}-${Date.now().toString(36)}`;
    const person = `Visitor ${width}`;
    const workshop = `Workshop ${username}`;
    const header = page.getByRole("banner");
    const main = page.getByRole("main");
    let code = "";

    const signOut = async () => {
      await header.getByRole("link", { name: person }).click();
      await main.getByRole("button", { name: "Sign out" }).click();
      await expect(header.getByRole("link", { name: "Sign in" })).toBeVisible();
    };
    const expectSignedIn = () =>
      expect(header.getByRole("link", { name: person })).toBeVisible();

    try {
      await test.step("from the home page to New facility", async () => {
        await page.goto("/");
        await page.getByRole("button", { name: "Site menu" }).click();
        await page
          .getByRole("dialog")
          .getByRole("link", { name: /^Facilities/ })
          .click();
        await expectAt(page, "/facilities");
        await main.getByRole("button", { name: "New facility" }).click();
        await expectAt(page, "/facilities/new");
      });

      await test.step("creates an account and comes back to the form", async () => {
        await main.getByRole("link", { name: "Create account" }).click();
        await main.getByLabel("Username").fill(username);
        await main.getByLabel("Password").fill(FIRST_PASSWORD);
        await main.getByLabel("Display name").fill(person);
        await main.getByRole("button", { name: "Create account" }).click();
        code = await keepRecoveryCode(page, "Save your recovery code");
        await expectAt(page, "/facilities/new");
        await expectSignedIn();
      });

      await test.step("saves the facility", async () => {
        await main.getByLabel(/^Name/).fill(workshop);
        await main.getByLabel(/^City/).fill("Lyon");
        await main.getByLabel(/^Country/).fill("France");
        await main.getByLabel("3D Printing").first().check();
        await main.getByRole("button", { name: "Create facility" }).click();
        await expect(
          main.getByRole("heading", { name: workshop }),
        ).toBeVisible();
        await shot(page, testInfo, `new-visitor-${width}-01-facility`);
      });

      await test.step("changes the password while signed in", async () => {
        await header.getByRole("link", { name: person }).click();
        await main.getByRole("button", { name: "Change password" }).click();
        await main.getByLabel("Current password").fill(FIRST_PASSWORD);
        const next = main.getByLabel("New password");
        await next.fill("password123");
        await main.getByRole("button", { name: "Set new password" }).click();
        await expect(main.getByText(/Many people use that/)).toBeVisible();
        await shot(page, testInfo, `new-visitor-${width}-02-common-password`);
        await next.fill(CHANGED_PASSWORD);
        await main.getByRole("button", { name: "Set new password" }).click();
        await expect(main.getByText(/Your password is changed/)).toBeVisible();
        await expectSignedIn();
      });

      await test.step("signs out, and in again from the header", async () => {
        await signOut();
        await header.getByRole("link", { name: "Sign in" }).click();
        await main.getByLabel("Username").fill(username);
        await main.getByLabel("Password").fill(CHANGED_PASSWORD);
        await main
          .getByRole("button", { name: "Sign in", exact: true })
          .click();
        await expectSignedIn();
      });

      await test.step("signs out, and recovers from the sign-in page", async () => {
        await signOut();
        await header.getByRole("link", { name: "Sign in" }).click();
        await main.getByRole("link", { name: "Forgot your password?" }).click();
        await main.getByLabel("Recovery code").fill(code);
        await main.getByLabel("New password").fill(NEW_PASSWORD);
        await main.getByRole("button", { name: "Set new password" }).click();
        const next = await keepRecoveryCode(
          page,
          "Save your new recovery code",
        );
        expect(next).not.toBe(code);
        await expectSignedIn();
      });

      await test.step("finds the facility still there", async () => {
        await header.getByRole("link", { name: person }).click();
        await main.getByRole("link", { name: workshop }).click();
        await expect(
          main.getByRole("heading", { name: workshop }),
        ).toBeVisible();
        await shot(page, testInfo, `new-visitor-${width}-03-still-there`);
      });
    } finally {
      await context.close();
    }
  });
}
