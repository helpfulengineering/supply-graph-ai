import { test, expect } from "./mock-api";
import { expectNoA11yViolations } from "./a11y";
import { storageConfigFixture } from "../src/test/fixtures";

test("settings session is reachable without an admin key (paste bootstrap)", async ({
  page,
}, testInfo) => {
  test.skip(testInfo.project.name === "real-api", "mocked whoami only");
  await page.goto("/settings/session");
  await expect(page.getByRole("heading", { name: "Settings" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "API key" })).toBeVisible();
  // The account entry lives in the hamburger sitemap. With no session it is
  // the way to sign in. The paste field on this page is still here for a key.
  await page.getByRole("button", { name: "Site menu" }).click();
  await expect(
    page.getByRole("dialog").getByRole("link", { name: "Sign in" }),
  ).toBeVisible();
  await expect(page.getByRole("link", { name: "API key" })).toBeVisible();
  await page.getByRole("button", { name: "Close menu" }).click();
  await expect(page.getByRole("link", { name: "Keys & accounts" })).toHaveCount(
    0,
  );
});

test("settings session a11y with mocked admin whoami", async ({
  page,
}, testInfo) => {
  test.skip(testInfo.project.name === "real-api", "mocked whoami only");
  await page.addInitScript(() => {
    sessionStorage.setItem("ohm_api_key", "test-admin-token");
  });
  await page.goto("/settings/session");
  await expect(page.getByRole("heading", { name: "Settings" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "API key" })).toBeVisible();
  // With an admin whoami the sitemap's account entry reads "Settings".
  await page.getByRole("button", { name: "Site menu" }).click();
  await expect(page.getByRole("link", { name: /^Settings/ })).toBeVisible();
  await page.getByRole("button", { name: "Close menu" }).click();
  await expectNoA11yViolations(page);
});

test("settings identities / grants / spaces tabs (F3)", async ({
  page,
}, testInfo) => {
  test.skip(testInfo.project.name === "real-api", "mocked identity APIs only");
  await page.addInitScript(() => {
    sessionStorage.setItem("ohm_api_key", "test-admin-token");
  });

  await page.goto("/settings/identities");
  await expect(
    page.getByRole("heading", { name: "Mint identity" }),
  ).toBeVisible();
  await expect(page.getByRole("link", { name: "Identities" })).toBeVisible();
  await expectNoA11yViolations(page);

  // Every /settings/* route renders the same SettingsPage, which picks its
  // panel from usePathname(). Between the click and the route committing,
  // that hook still returns the OLD path, so the previous tab's panel is
  // what is on screen — asserting the new panel without waiting for the URL
  // races the transition. It loses often enough to fail this spec on the
  // contributor's own tree (2 of 3 full-suite runs, dev server).
  await page.getByRole("link", { name: "Grants" }).click();
  await page.waitForURL(/\/settings\/grants(\?|$)/);
  await expect(
    page.getByRole("heading", { name: "List grants" }),
  ).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "Bootstrap edge grant" }),
  ).toBeVisible();
  await expectNoA11yViolations(page);

  await page.getByRole("link", { name: "Spaces" }).click();
  await page.waitForURL(/\/settings\/spaces(\?|$)/);
  await expect(
    page.getByRole("heading", { name: "Claim space" }),
  ).toBeVisible();
  await expect(page.getByText(/did:key:z6MktestSpace/)).toBeVisible();
  await expectNoA11yViolations(page);

  await page.getByRole("link", { name: "Reputation" }).click();
  await page.waitForURL(/\/settings\/reputation(\?|$)/);
  await expect(
    page.getByRole("heading", { name: "Reputation lookup" }),
  ).toBeVisible();
  await page
    .getByLabel("Subject DID")
    .fill("did:key:z6MktestPerson0000000000000000000000001");
  await page.getByRole("button", { name: "Look up" }).click();
  await expect(page.getByText("certified")).toBeVisible();
  await expect(page.getByText("domain_bound")).toBeVisible();
  await expect(page.getByText("vouch")).toBeVisible();
  await expectNoA11yViolations(page);

  // Same race as the Grants transition above — these three were left without
  // the wait when it was added.
  await page.getByRole("link", { name: "Bindings" }).click();
  await page.waitForURL(/\/settings\/bindings(\?|$)/);
  await expect(
    page.getByRole("heading", { name: "Domain bind" }),
  ).toBeVisible();
  await expect(page.getByText("oauth:github:octocat")).toBeVisible();
  await page
    .getByLabel("Subject DID")
    .first()
    .fill("did:key:z6MktestPerson0000000000000000000000001");
  await page.getByRole("textbox", { name: "Domain" }).fill("example.org");
  await page.getByRole("button", { name: "Start" }).click();
  await expect(
    page.getByText("https://example.org/.well-known/ohm-did.json"),
  ).toBeVisible();
  await expect(page.getByRole("button", { name: "Copy JSON" })).toBeVisible();
  await expectNoA11yViolations(page);

  await page.getByRole("link", { name: "Directory" }).click();
  await page.waitForURL(/\/settings\/directory(\?|$)/);
  await expect(
    page.getByRole("heading", { name: "Directory", exact: true }),
  ).toBeVisible();
  await expect(page.getByText("https://ohm.example.org")).toBeVisible();
  await expectNoA11yViolations(page);

  await page.getByRole("link", { name: "Federation" }).click();
  await page.waitForURL(/\/settings\/federation(\?|$)/);
  await expect(
    page.getByRole("heading", { name: "Node status" }),
  ).toBeVisible();
  await expect(page.getByText("Peer B")).toBeVisible();
  await page.getByRole("button", { name: "Sync", exact: true }).click();
  await expect(page.getByText(/Sync finished/)).toBeVisible();
  await expectNoA11yViolations(page);
});

test("matching rules: check a file against the loaded set", async ({
  page,
}, testInfo) => {
  test.skip(testInfo.project.name === "real-api", "mocked whoami only");
  await page.addInitScript(() => {
    sessionStorage.setItem("ohm_api_key", "test-admin-token");
  });
  await page.goto("/settings/matching");

  await expect(
    page.getByRole("heading", { name: "Capability rules" }),
  ).toBeVisible();
  // The loaded set reads as a sentence about what each rule does, not as ids.
  await expect(
    page.getByText("cnc_milling satisfies machining, milling"),
  ).toBeVisible();

  // Checking is the whole operation now. Applying an import was removed
  // because it could not work: it mutated an in-memory dict, so it applied to
  // one worker and vanished on the next restart while reporting success
  // (#457). What survives is the useful half — seeing what a rules file would
  // do to this node, before shipping it in the image.
  await page
    .getByLabel("Check a rules file")
    .fill("domain: manufacturing\nrules: []\n");
  // exact, or "Check" also matches "Check processes" and "Check file types".
  await page.getByRole("button", { name: "Check", exact: true }).click();

  // Twice on the page by design: the terse summary beside the button, and the
  // sentence that spells out which domains it lands in.
  await expect(page.getByText("1 new · 1 changed").first()).toBeVisible();

  await expectNoA11yViolations(page);
});

test("matching rules: the panel offers no way to change them", async ({
  page,
}, testInfo) => {
  test.skip(testInfo.project.name === "real-api", "mocked whoami only");
  await page.addInitScript(() => {
    sessionStorage.setItem("ohm_api_key", "test-admin-token");
  });
  await page.goto("/settings/matching");

  // Rules ship with the image and load at startup (#457). Import and reset
  // used to be offered here and could not work: both mutated an in-memory
  // dict, so they applied to one worker and vanished on the next restart while
  // reporting success. The API refuses them now, and the panel must not offer
  // what the API will refuse.
  await expect(page.getByRole("button", { name: "Reset rules" })).toHaveCount(
    0,
  );
  await expect(page.getByRole("button", { name: "Import" })).toHaveCount(0);

  // Checking a rule set against the running node is still the supported path.
  // exact, or "Check" also matches "Check processes" and "Check file types".
  await expect(
    page.getByRole("button", { name: "Check", exact: true }),
  ).toBeVisible();
});

test("storage: no restart-pending banner when nothing is pending (#548)", async ({
  page,
}, testInfo) => {
  test.skip(testInfo.project.name === "real-api", "mocked storage config only");
  await page.addInitScript(() => {
    sessionStorage.setItem("ohm_api_key", "test-admin-token");
  });
  await page.goto("/settings/storage");

  await expect(
    page.getByRole("heading", { name: "Current configuration" }),
  ).toBeVisible();
  await expect(page.getByText(/restart pending/i)).toHaveCount(0);
  await expectNoA11yViolations(page);
});

test("storage: a pending restart shows a banner with both backends (#545, #548)", async ({
  page,
}, testInfo) => {
  test.skip(testInfo.project.name === "real-api", "mocked storage config only");
  await page.addInitScript(() => {
    sessionStorage.setItem("ohm_api_key", "test-admin-token");
  });
  // Overrides the mock-api fixture's default (a route added inside the test
  // body runs before the one the fixture registered on the page, per
  // Playwright's most-recent-first matching).
  await page.route("**/v1/api/storage/config", (route) => {
    if (route.request().method() !== "GET") return route.fallback();
    return route.fulfill({
      json: {
        ...storageConfigFixture,
        data: {
          ...storageConfigFixture.data,
          runtime: {
            restart_required: true,
            live_provider: "local",
            live_bucket: "/var/ohm-data",
            saved_provider: "azure_blob",
            saved_bucket: "production",
            since: "2026-09-20T18:40:17+00:00",
          },
        },
      },
    });
  });

  await page.goto("/settings/storage");

  const banner = page
    .getByRole("status")
    .filter({ hasText: /restart pending/i });
  await expect(banner).toBeVisible();
  await expect(banner).toContainText("local: /var/ohm-data");
  await expect(banner).toContainText("azure_blob: production");
  await expectNoA11yViolations(page);
});
