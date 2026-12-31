import { test, expect } from "@playwright/test";
import { api, apiOk } from "./api";
import { ohmAsBootstrap } from "./ohm";
import { newVisitor, openSettings, register, signIn } from "./people";
import { shot } from "./shot";

/**
 * An admin gives a script its own key, replaces it, and stops the script.
 *
 * The script is played by requests with the key read off the page, against a real
 * node: only there does a key made in the browser meet the record it owns.
 */
const ADMIN_PASSWORD = "a much longer phrase";

test("@new-visitor who runs the node looks after a script", async ({
  browser,
}, testInfo) => {
  const admin = await register("Grace", ADMIN_PASSWORD);
  await ohmAsBootstrap(["identity", "accounts", "make-admin", admin.id]);
  const name = `import-${admin.user}`;
  const id = crypto.randomUUID();
  const workshop = {
    id,
    name: "Imported workshop",
    location: { address: { city: "Lyon", country: "France" } },
    facility_status: "Active",
  };
  const rename = (key: string) =>
    api(key, "PUT", `/api/okw/${id}`, { ...workshop, name: "Renamed" });

  const { context, page } = await newVisitor(browser);
  const main = page.getByRole("main");
  const row = main.getByRole("listitem").filter({ hasText: name });
  const keyShown = async () => {
    const box = main.getByRole("group", { name: `Copy the key for ${name}` });
    const key = (await box.locator("pre").innerText()).trim();
    await shot(page, testInfo, `scripts-0${++shots}-key`);
    await box.getByRole("button", { name: "Done" }).click();
    return key;
  };
  let shots = 0;
  let first = "";
  let second = "";
  page.on("dialog", (dialog) => void dialog.accept());

  try {
    await test.step("adds it and gets a key that writes", async () => {
      await signIn(page, admin.user, ADMIN_PASSWORD, "Grace");
      await openSettings(page, "Keys & accounts");
      await main
        .getByLabel("Your password", { exact: true })
        .fill(ADMIN_PASSWORD);
      await main.getByRole("button", { name: "Unlock admin access" }).click();
      await main.getByLabel("Script name").fill(name);
      await main.getByLabel("It can").selectOption("Read and write");
      await main.getByLabel("Its key lasts").selectOption("30 days");
      await main.getByRole("button", { name: "Add a script" }).click();
      first = await keyShown();
      await apiOk(first, "POST", "/api/okw/create", { content: workshop });
      await expect(row.getByText(/Key expires/)).toBeVisible();
    });

    await test.step("replaces the key, and the script keeps its record", async () => {
      await page.setViewportSize({ width: 360, height: 800 });
      await row.getByRole("button", { name: /^Replace key/ }).click();
      second = await keyShown();
      expect(second).not.toBe(first);
      expect((await rename(first)).status).toBe(401);
      expect((await rename(second)).status).toBe(200);
    });

    await test.step("disables it, and it stops", async () => {
      await row.getByRole("button", { name: /^Disable/ }).click();
      await expect(row.getByText("disabled", { exact: true })).toBeVisible();
      expect((await rename(second)).status).toBe(401);
      await shot(page, testInfo, "scripts-03-disabled");
    });
  } finally {
    await context.close();
  }
});
