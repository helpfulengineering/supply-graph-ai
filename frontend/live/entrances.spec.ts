import { test, expect, type Page } from "@playwright/test";

/**
 * Can people still join and sign in on the live site?
 *
 * Reads only. It fills in nothing and creates no account, so it is safe to run
 * against production.
 */
const POLICY = "/v1/api/identity/security-policy";

/** Opens a page and returns what the node says about who may join. */
async function open(page: Page, path: string) {
  // The node counts how often each form is opened. This check is not a visitor.
  await page.route("**/identity/form-opened", (route) => route.abort());
  // The pages show a form even when this call fails, so wait for the answer.
  const answered = page.waitForResponse((r) => r.url().includes(POLICY));
  await page.goto(path);
  const policy = await answered;
  expect(policy.status(), "the node did not answer").toBe(200);
  return (await policy.json()) as { registration: string };
}

test("the home page loads", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  await expect(
    page.getByRole("banner").getByRole("link", { name: "Sign in" }),
  ).toBeVisible();
});

test("the sign-up form loads, or the page says why not", async ({ page }) => {
  const { registration } = await open(page, "/register");
  const main = page.getByRole("main");
  if (registration !== "open") {
    await expect(
      main.getByText(/^(Sign-ups are closed|An invite is required)$/),
    ).toBeVisible();
    return;
  }
  await expect(main.getByLabel("Username")).toBeVisible();
  await expect(main.getByLabel("Password")).toBeVisible();
  await expect(
    main.getByRole("button", { name: "Create account" }),
  ).toBeEnabled();
});

test("the sign-in form loads and leads to recovery", async ({ page }) => {
  await open(page, "/login");
  const main = page.getByRole("main");
  await expect(main.getByLabel("Username")).toBeVisible();
  await expect(main.getByLabel("Password")).toBeVisible();
  await expect(
    main.getByRole("button", { name: "Sign in", exact: true }),
  ).toBeEnabled();
  await main.getByRole("link", { name: "Forgot your password?" }).click();
  await expect(main.getByLabel("Recovery code")).toBeVisible();
  await expect(main.getByLabel("New password")).toBeVisible();
});
