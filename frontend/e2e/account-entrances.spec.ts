import { test, expect } from "./mock-api";

/**
 * The first thing a new visitor tries is adding something. Every step from
 * there to the form has to work without hearing about API keys.
 */
for (const { from, button, form, heading } of [
  {
    from: "/okh",
    button: "New design",
    form: "/okh/new",
    heading: "New design",
  },
  {
    from: "/facilities",
    button: "New facility",
    form: "/facilities/new",
    heading: "New facility",
  },
]) {
  test(`a signed-out visitor registers from "${button}" and lands on the form`, async ({
    page,
  }, testInfo) => {
    test.skip(testInfo.project.name === "real-api", "mocked registration only");
    let signedUp = false;
    await page.route("**/api/identity/register", (route) => {
      signedUp = true;
      return route.fulfill({
        status: 201,
        json: {
          account_id: "acc-1",
          did: "did:key:z6Mk",
          display_name: "Ada",
          recovery_code: "code-1",
        },
      });
    });
    await page.route("**/api/identity/whoami", (route) =>
      signedUp
        ? route.fulfill({
            json: {
              name: "Ada",
              account_id: "acc-1",
              permissions: ["read", "write"],
              capabilities: [],
            },
          })
        : route.fulfill({ status: 401, json: { detail: "Not signed in" } }),
    );

    await page.goto(from);
    await page.getByRole("button", { name: button }).first().click();
    await expect(page).toHaveURL((url) => url.pathname === form);
    const main = page.locator("main");
    await expect(main).not.toContainText("API key");

    await main.getByRole("link", { name: "Create account" }).click();
    await expect(page).toHaveURL((url) => url.pathname === "/register");
    await expect(main).not.toContainText("API key");
    await page.getByLabel("Username").fill("ada");
    await page.getByLabel("Password").fill("correct horse battery");
    await page.getByLabel("Display name").fill("Ada");
    await page.getByRole("button", { name: "Create account" }).click();
    await page.getByLabel("I have saved this recovery code").check();
    await page.getByRole("button", { name: "Continue" }).click();

    await expect(page).toHaveURL((url) => url.pathname === form);
    await expect(page.getByRole("heading", { name: heading })).toBeVisible();
    await expect(main.getByRole("link", { name: "Sign in" })).toHaveCount(0);
  });
}

test("a session that ends mid-form is picked up again without losing the form", async ({
  page,
}, testInfo) => {
  test.skip(testInfo.project.name === "real-api", "mocked session only");
  let live = true;
  await page.addInitScript(() => localStorage.setItem("ohm_session_hint", "1"));
  await page.route("**/api/identity/whoami", (route) =>
    live
      ? route.fulfill({
          json: { name: "Ada", permissions: ["read", "write"] },
        })
      : route.fulfill({ status: 401, json: { detail: "Not signed in" } }),
  );
  await page.route("**/api/okw/create**", (route) =>
    route.fulfill({ status: 401, json: { detail: "Not signed in" } }),
  );
  await page.route("**/api/identity/login", (route) => {
    live = true;
    return route.fulfill({ json: { name: "Ada" } });
  });

  await page.goto("/facilities/new");
  const main = page.locator("main");
  await page.getByLabel(/^Name/).fill("Ada Lab");
  await page.getByLabel(/^City/).fill("Lyon");
  await page.getByLabel(/^Country/).fill("France");
  await page.getByLabel("3D Printing").check();
  live = false;
  await main.getByRole("button", { name: "Create facility" }).click();

  await main.getByRole("button", { name: "Sign in again" }).click();
  const box = page.getByRole("dialog");
  // Signing up here would close the box before the recovery code was read.
  await expect(box.getByRole("button", { name: "Create one" })).toHaveCount(0);
  await box.getByLabel("Username").fill("ada");
  await box.getByLabel("Password").fill("correct horse");
  await box.getByRole("button", { name: "Sign in", exact: true }).click();

  await expect(box).toHaveCount(0);
  await expect(page.getByLabel(/^Name/)).toHaveValue("Ada Lab");
  await expect(main.getByText(/session has ended/)).toHaveCount(0);
});
