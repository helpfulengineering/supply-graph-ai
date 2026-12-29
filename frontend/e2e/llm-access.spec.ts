import { llmAccessFixture } from "../src/test/fixtures";
import { expectNoA11yViolations } from "./a11y";
import { test, expect } from "./mock-api";

// Who may use the language model: chosen in Settings, said on Generate.

// eslint-disable-next-line no-empty-pattern -- Playwright requires the destructuring form here, and this hook needs no fixture.
test.beforeEach(async ({}, testInfo) => {
  test.skip(testInfo.project.name === "real-api", "mocked journey");
});

test("an admin opens the language model to everyone, knowing who pays", async ({
  page,
}) => {
  let state = { ...llmAccessFixture };
  await page.addInitScript(() =>
    sessionStorage.setItem("ohm_api_key", "admin-token"),
  );
  await page.route("**/v1/api/llm/access", async (route) => {
    if (route.request().method() === "PUT")
      state = { ...state, ...route.request().postDataJSON() };
    await route.fulfill({ json: state });
  });
  await page.goto("/settings/llm");
  const panel = page.getByRole("region", {
    name: "Who can use the language model",
  });
  await panel.getByRole("radio", { name: /^Everyone/ }).check();
  const save = panel.getByRole("button", { name: "Save" });
  await expect(save).toBeDisabled();
  await expectNoA11yViolations(page);

  await panel.getByRole("checkbox", { name: /strangers can spend/ }).check();
  await save.click();
  await expect(panel.getByRole("status")).toContainText("Saved");

  await page.reload();
  await expect(panel.getByRole("radio", { name: /^Everyone/ })).toBeChecked();
});

test("a visitor learns before generating that the model needs an account", async ({
  page,
}) => {
  await page.route("**/v1/api/llm/access", (route) =>
    route.fulfill({
      json: { ...llmAccessFixture, will_run: false, reason: "needs_account" },
    }),
  );
  await page.goto("/okh/generate");
  await expect(
    page.getByText(/language model needs an account here/),
  ).toBeVisible();
  await expectNoA11yViolations(page);
  await page.getByRole("main").getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("dialog")).toBeVisible();
});

test("a refusal is on screen where the visitor pressed Generate", async ({
  page,
}) => {
  await page.setViewportSize({ width: 360, height: 740 });
  await page.route("**/api/okh/generate-from-url/jobs", (route) =>
    route.fulfill({ status: 401, json: { detail: "raw" } }),
  );
  await page.goto("/okh/generate");
  await page.getByLabel(/Repository URL/i).fill("https://github.com/acme/w");
  await page.getByRole("button", { name: "Generate", exact: true }).click();
  await expect(
    page.getByText(/language model needs an account on this node/),
  ).toBeInViewport();
});
