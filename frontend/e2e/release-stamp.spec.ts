import { test, expect, type Page } from "./mock-api";
import { expectNoA11yViolations } from "./a11y";

/**
 * The footer says which release is serving (#704), in a real browser.
 *
 * Unit tests cover what each combination of answers says. What only a browser
 * shows is that the line is on a real page, reads from the two places it claims
 * to (the web origin's `/build-info.json` and the API's version route), and that
 * the warning state, which is the one that matters when a deploy half-landed,
 * is legible enough to pass the contrast check.
 */

const API_BUILD = "9ff79be63ca34d4d8fd0ea92aa6adae4001a94f4";

async function routeRelease(page: Page, web: string): Promise<void> {
  await page.route("**/v1/api/utility/version", (route) =>
    route.fulfill({ json: { version: "0.17.0", build: API_BUILD } }),
  );
  await page.route("**/build-info.json", (route) =>
    route.fulfill({ json: { build: web } }),
  );
}

test.describe("release stamp (mocked)", () => {
  test.beforeEach(({ page: _page }, testInfo) => {
    test.skip(testInfo.project.name === "real-api", "asserts fixture data");
  });

  test("names the release and one build when web and API agree", async ({ page }) => {
    await routeRelease(page, API_BUILD);
    await page.goto("/");

    const stamp = page.getByRole("contentinfo").getByText("v0.17.0 · 9ff79be");
    await expect(stamp).toBeVisible();
    await expect(stamp).not.toHaveAttribute("data-mismatch");
  });

  test("flags the mismatch, legibly, when the web app is on an older build", async ({
    page,
  }) => {
    await routeRelease(page, "f9d60172008e92528344c35a293419f535cb1d2a");
    await page.goto("/");

    const stamp = page
      .getByRole("contentinfo")
      .getByText("v0.17.0 · API 9ff79be · web f9d6017");
    await expect(stamp).toHaveAttribute("data-mismatch", "true");
    await expectNoA11yViolations(page);
  });
});
