import {
  expect,
  type Browser,
  type BrowserContext,
  type Page,
} from "@playwright/test";
import { apiOk } from "./api";
import { uatEnv } from "./env";
import { field } from "./ohm";

/**
 * A person is a browser context: its own cookies and its own session storage,
 * which is what "a private window per person" means in the runbook.
 *
 * A token goes in through the page a real person would use, Settings → Session.
 * Writing it into storage would skip the very form the runbook asks a person to
 * use, and a regression in that form would then pass.
 */
export interface Visitor {
  context: BrowserContext;
  page: Page;
}

/**
 * Each visitor has their own address, as people do. The node allows five
 * sign-ins and five unlocks a minute per address, and the stories together
 * need more. 198.18.0.0/15 is reserved for testing.
 */
export async function newVisitor(browser: Browser): Promise<Visitor> {
  const part = () => Math.floor(Math.random() * 256);
  const context = await browser.newContext({
    extraHTTPHeaders: { "X-Forwarded-For": `198.18.${part()}.${part()}` },
  });
  const page = await context.newPage();
  return { context, page };
}

/** Paste a token at /settings/session and wait until the node has accepted it. */
export async function pasteToken(
  page: Page,
  token: string,
  expectedName: string,
): Promise<void> {
  await page.goto("/settings/session");
  await page.getByLabel("Token").fill(token);
  await page.getByRole("button", { name: "Save" }).click();
  const identity = page.getByRole("region", { name: "Current identity" });
  await expect(identity.getByText(expectedName, { exact: true })).toBeVisible();
}

/** On New design, choose "Paste JSON" and put a manifest in. */
export async function pasteDesign(page: Page, manifest: object): Promise<void> {
  await page.getByRole("radio", { name: "Paste JSON" }).click();
  await page
    .getByLabel("JSON", { exact: true })
    .fill(JSON.stringify(manifest, null, 2));
}

/** Sign in with a password, and wait until the header says who it is. */
export async function signIn(
  page: Page,
  username: string,
  password: string,
  expectedName: string,
): Promise<void> {
  await page.goto("/login");
  const main = page.getByRole("main");
  await main.getByLabel("Username").fill(username);
  await main.getByLabel("Password").fill(password);
  await main.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(
    page.getByRole("banner").getByRole("link", { name: expectedName }),
  ).toBeVisible();
}

/**
 * A member made through the API, for a story that starts after sign-up. Uses a
 * setup link, which works whatever an earlier story set sign-ups to.
 */
export async function register(
  name: string,
  password: string,
): Promise<{ id: string; user: string }> {
  const user = `${name.toLowerCase()}-${Date.now().toString(36)}`;
  const post = (path: string, body: object) =>
    apiOk(uatEnv().bootstrapKey, "POST", path, body) as Promise<
      Record<string, unknown>
    >;
  const link = await post("/api/identity/setup-links", { display_name: name });
  const made = await post("/api/identity/setup-links/use", {
    token: field(link, "token"),
    username: user,
    password,
  });
  return { id: field(made, "account_id"), user };
}

export async function openSettings(page: Page, tab: string) {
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
