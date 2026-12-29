import { test, expect } from "./mock-api";
import { expectNoA11yViolations } from "./a11y";
import { matchResponseFixture } from "../src/test/fixtures";

test("the largest part goes with the request, and results say if size was checked (mocked)", async ({
  page,
}, testInfo) => {
  test.skip(testInfo.project.name === "real-api", "inspects the request body");
  let body: { largest_part?: unknown } | null = null;
  await page.route("**/v1/api/match", async (route) => {
    body = route.request().postDataJSON();
    await route.fulfill({ json: matchResponseFixture });
  });

  await page.goto("/match?okw_id=okw-1");
  await page.getByLabel("Search designs").fill("Ventilator");
  await page.getByRole("option", { name: /Open Ventilator/i }).click();
  await page.getByRole("radio", { name: "inches" }).click();
  await page.getByLabel("Length (in)").fill("12");
  await expect(page.getByRole("button", { name: /run match/i })).toBeDisabled();
  await page.getByLabel("Width (in)").fill("12");
  await page.getByRole("button", { name: /run match/i }).click();

  await expect(page.getByText("Size verified", { exact: true })).toBeVisible();
  await expect(
    page.getByText("Size not verified", { exact: true }),
  ).toBeVisible();
  expect(body!.largest_part).toEqual({ length: 12, width: 12, unit: "in" });
  await expectNoA11yViolations(page);
});
