import { test, expect, type Page } from "@playwright/test";
import { ohmAsBootstrap } from "./ohm";
import { newVisitor, openSettings, register, signIn } from "./people";
import { shot } from "./shot";

/**
 * An admin adds a person, who gets in with the link. Later that person has lost
 * both password and recovery code, and another link lets them back in.
 *
 * The link is opened the way it arrives: pasted into a browser that has never
 * been to this node.
 */
const ADMIN_PASSWORD = "a much longer phrase";
const PASSWORD = "a first long phrase";
const NEW_PASSWORD = "a second long phrase";

async function saveCode(page: Page, heading: string) {
  await expect(page.getByRole("group", { name: heading })).toBeVisible();
  await page.getByLabel("I have saved this recovery code").check();
  await page.getByRole("button", { name: "Continue" }).click();
}

test("@new-visitor is added by an admin, and let back in after losing everything", async ({
  browser,
}, testInfo) => {
  const admin = await register("Grace", ADMIN_PASSWORD);
  await ohmAsBootstrap(["identity", "accounts", "make-admin", admin.id]);
  const username = `linus-${Date.now().toString(36)}`;
  const person = `Linus ${username}`;
  const workshop = `Workshop ${username}`;
  const office = await newVisitor(browser);
  const home = await newVisitor(browser);
  const later = await newVisitor(browser);
  await home.page.setViewportSize({ width: 360, height: 800 });
  const settings = office.page.getByRole("main");
  const linkShown = async () => {
    const box = settings.getByRole("group", {
      name: `Send this link to ${person}`,
    });
    return (await box.locator("pre").innerText()).trim();
  };
  let link = "";

  try {
    await test.step("the admin adds a person and gets a link", async () => {
      await signIn(office.page, admin.user, ADMIN_PASSWORD, "Grace");
      await openSettings(office.page, "Keys & accounts");
      await settings
        .getByLabel("Your password", { exact: true })
        .fill(ADMIN_PASSWORD);
      await settings
        .getByRole("button", { name: "Unlock admin access" })
        .click();
      await settings.getByLabel("Display name").fill(person);
      await settings.getByRole("button", { name: "Add a person" }).click();
      link = await linkShown();
      await expect(
        settings
          .getByRole("listitem")
          .filter({ hasText: person })
          .getByText("Cannot sign in yet"),
      ).toBeVisible();
      await shot(office.page, testInfo, "setup-link-01-added");
    });

    await test.step("the person opens it and chooses how to sign in", async () => {
      const main = home.page.getByRole("main");
      await home.page.goto(link);
      await expect(main.getByLabel("Display name")).toHaveValue(person);
      await main.getByLabel("Username").fill(username);
      await main.getByLabel("Password").fill(PASSWORD);
      await shot(home.page, testInfo, "setup-link-02-choose");
      await main.getByRole("button", { name: "Set up account" }).click();
      await saveCode(home.page, "Save your recovery code");
      await main.getByRole("link", { name: "List a facility" }).click();
      await main.getByLabel(/^Name/).fill(workshop);
      await main.getByLabel(/^City/).fill("Lyon");
      await main.getByLabel(/^Country/).fill("France");
      await main.getByLabel("3D Printing").first().check();
      await main.getByRole("button", { name: "Create facility" }).click();
      await expect(main.getByRole("heading", { name: workshop })).toBeVisible();
    });

    await test.step("the link does not work twice, and the page says so", async () => {
      await later.page.goto(link);
      await expect(
        later.page.getByText(/already been used.*To get a new link, contact/),
      ).toBeVisible();
      await shot(later.page, testInfo, "setup-link-03-used");
    });

    await test.step("having lost both, they are told to ask, and get a link", async () => {
      const main = later.page.getByRole("main");
      await main.getByRole("link", { name: "Sign in" }).click();
      await main.getByRole("link", { name: "Forgot your password?" }).click();
      await expect(main.getByText(/for a password reset link/)).toBeVisible();
      await office.page.reload();
      await settings
        .getByRole("button", { name: `Create reset link: ${person}` })
        .click();
      link = await linkShown();
    });

    await test.step("they set a new password and find their workshop", async () => {
      const main = later.page.getByRole("main");
      await later.page.goto(link);
      await expect(
        main.getByText(`Your username is ${username}`),
      ).toBeVisible();
      await main.getByLabel("New password").fill(NEW_PASSWORD);
      await main.getByRole("button", { name: "Set new password" }).click();
      await saveCode(later.page, "Save your new recovery code");
      await expect(
        main.getByText(/A link from an admin was used/),
      ).toBeVisible();
      await shot(later.page, testInfo, "setup-link-04-account");
      await main.getByRole("link", { name: workshop }).click();
      await expect(main.getByRole("heading", { name: workshop })).toBeVisible();
    });

    await test.step("the browser they had before is signed out", async () => {
      await home.page.goto("/account");
      await expect(
        home.page.getByRole("banner").getByRole("link", { name: "Sign in" }),
      ).toBeVisible();
    });
  } finally {
    await Promise.all([office, home, later].map((v) => v.context.close()));
  }
});
