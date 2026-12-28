import { test, expect } from "./mock-api";
import { expectNoA11yViolations } from "./a11y";

/**
 * A facility's machines, in a real browser. What each button sends is covered in
 * `MachinesView.test`. This is what only a browser shows: that every step of the
 * form is accessible, and that the focus follows the steps.
 */
test("register a machine: form, review, registered (mocked)", async ({
  page,
}, testInfo) => {
  test.skip(testInfo.project.name === "real-api", "uses a fixture id");
  await page.route("**/api/okw/okw-1/machines/draft", (route) =>
    route.fulfill({
      json: {
        machine: {},
        errors: [],
        warnings: [{ field: "size", message: "no size" }],
        missing: ["make", "model"],
        summary: "Will match: Laser Cutting.",
        narrowed_processes: ["laser_cutting"],
      },
    }),
  );
  await page.route("**/api/okw/okw-1/machines", (route) =>
    route.request().method() === "POST"
      ? route.fulfill({
          status: 201,
          json: {
            machines: [],
            summary: "",
            revision: "facility-r2",
            narrowed_processes: ["laser_cutting"],
            leftover_declarations: ["laser_cutting"],
          },
        })
      : route.fallback(),
  );

  await page.goto("/facilities/okw-1");
  await page.getByRole("link", { name: "Manage machines" }).click();
  await expect(page).toHaveURL(/\/facilities\/okw-1\/machines/);
  await expect(
    page.getByRole("heading", { name: "Trotec LS-1630" }),
  ).toBeVisible();
  await expectNoA11yViolations(page);

  await page.getByRole("button", { name: "Register a machine" }).click();
  await expect(
    page.getByRole("heading", { name: "Register a machine" }),
  ).toBeFocused();
  await page.getByLabel(/What it does/).selectOption("laser_cutting");
  await page.getByLabel("Name", { exact: true }).fill("Big laser");
  await page.getByText("More details").click();
  await expectNoA11yViolations(page);

  await page.getByRole("button", { name: "Review" }).click();
  await expect(
    page.getByRole("heading", { name: "Check before you register" }),
  ).toBeFocused();
  await expectNoA11yViolations(page);

  await page.getByRole("button", { name: "Register", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Registered." })).toBeFocused();
  await expectNoA11yViolations(page);
});
