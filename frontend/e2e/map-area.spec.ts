import { test, expect, type Page } from "./mock-api";
import { expectNoA11yViolations } from "./a11y";

/**
 * Drawing a box on the network map (#697), in a real browser.
 *
 * The list-takes-over logic is covered with a double in `NetworkView.map.test`.
 * What only a browser can show is the gesture itself: that a drag in draw mode
 * draws instead of panning, that Escape abandons it, and that the box survives a
 * reload. Counts, not pixels, are asserted: the map frames its own data, so
 * where a space lands is not something a test should know.
 */

const TOTAL = 40;

/** Forty spaces on an 8x5 grid, enough spread that a box holds some, not all. */
async function routeGrid(page: Page): Promise<void> {
  const spaces = Array.from({ length: TOTAL }, (_, i) => ({
    id: `urn:mak:space/grid-${i}`,
    name: `Grid Workshop ${i}`,
    lat: 40 + Math.floor(i / 8) * 1.5,
    lon: 5 + (i % 8) * 1.5,
    source: "mom",
    city: "Somewhere",
    region: null,
    country: "IT",
    status: "active",
    processes: ["cnc_machining"],
    access_type: null,
    url: "https://example.org",
    ambiguous: false,
  }));
  await page.route("**/api/okw/spaces*", (route) =>
    route.fulfill({
      json: {
        success: true,
        spaces,
        total: spaces.length,
        local_count: 0,
        mom_count: spaces.length,
        dropped_no_coords: 0,
        mom_available: true,
      },
    }),
  );
}

async function openMap(page: Page) {
  await page.goto("/facilities?view=map");
  const map = page.locator(".leaflet-container");
  await map.waitFor({ state: "visible" });
  await expect(page.getByText(/spaces? in view/)).toBeVisible();
  const box = await map.boundingBox();
  if (!box) throw new Error("the map has no box to drag over");
  return box;
}

/** A drag, as a hand does it: down, a run of moves, up. */
async function drag(
  page: Page,
  from: { x: number; y: number },
  to: { x: number; y: number },
  finish = true,
) {
  await page.mouse.move(from.x, from.y);
  await page.mouse.down();
  await page.mouse.move(to.x, to.y, { steps: 8 });
  if (finish) await page.mouse.up();
}

const mapPaneTransform = (page: Page) =>
  page.locator(".leaflet-map-pane").evaluate((el) => el.style.transform);

async function areaCount(page: Page): Promise<number> {
  const text = await page.getByText(/^Area: \d+ spaces?$/).textContent();
  return Number(/\d+/.exec(text ?? "")![0]);
}

test.describe("drawing a box on the map (mocked)", () => {
  test.beforeEach(async ({ page }, testInfo) => {
    test.skip(testInfo.project.name === "real-api", "asserts fixture data");
    await routeGrid(page);
  });

  test("a drag in Select-area mode draws a box instead of panning, and the list is what is inside", async ({
    page,
  }) => {
    const box = await openMap(page);
    const before = await mapPaneTransform(page);

    await page.getByRole("button", { name: "Select area" }).click();
    await drag(
      page,
      { x: box.x + box.width * 0.15, y: box.y + box.height * 0.2 },
      { x: box.x + box.width * 0.55, y: box.y + box.height * 0.8 },
    );

    const inside = await areaCount(page);
    expect(inside).toBeGreaterThan(0);
    expect(inside).toBeLessThan(TOTAL);
    await expect(page.locator(".network-area")).toHaveCount(1);
    // The map stayed where it was: the drag was a drawing, not a pan.
    expect(await mapPaneTransform(page)).toBe(before);
    // Nor did the page scroll, though the drag ran past the window's edge.
    expect(await page.evaluate(() => window.scrollY)).toBe(0);
    // One box, one gesture: the mode switches itself off.
    await expect(
      page.getByRole("button", { name: "Select area" }),
    ).toHaveAttribute("aria-pressed", "false");

    // Panning now moves the map and leaves the selection where it is.
    await drag(
      page,
      { x: box.x + box.width * 0.5, y: box.y + box.height * 0.5 },
      { x: box.x + box.width * 0.4, y: box.y + box.height * 0.45 },
    );
    expect(await mapPaneTransform(page)).not.toBe(before);
    expect(await areaCount(page)).toBe(inside);
  });

  test("Escape abandons a draw in progress and leaves nothing behind", async ({
    page,
  }) => {
    const box = await openMap(page);

    await page.getByRole("button", { name: "Select area" }).click();
    await drag(
      page,
      { x: box.x + box.width * 0.2, y: box.y + box.height * 0.2 },
      { x: box.x + box.width * 0.6, y: box.y + box.height * 0.7 },
      false,
    );
    await page.keyboard.press("Escape");
    await page.mouse.up();

    await expect(page.getByText(/^Area:/)).toHaveCount(0);
    await expect(page.locator(".network-area")).toHaveCount(0);
    await expect(
      page.getByRole("button", { name: "Select area" }),
    ).toHaveAttribute("aria-pressed", "false");
  });

  test("pressing Select area again turns the mode off, rather than starting a box under the button", async ({
    page,
  }) => {
    await openMap(page);
    const toggle = page.getByRole("button", { name: "Select area" });

    await toggle.click();
    await expect(toggle).toHaveAttribute("aria-pressed", "true");
    await toggle.click();

    await expect(toggle).toHaveAttribute("aria-pressed", "false");
    await expect(page.locator(".network-area")).toHaveCount(0);
  });

  test("a click without a drag draws nothing", async ({ page }) => {
    const box = await openMap(page);

    await page.getByRole("button", { name: "Select area" }).click();
    await page.mouse.click(box.x + box.width * 0.4, box.y + box.height * 0.4);

    await expect(page.getByText(/^Area:/)).toHaveCount(0);
  });

  test("'Use this view' turns what the map frames into the selection, with no drag", async ({
    page,
  }) => {
    await openMap(page);
    const framed = Number(
      /\d+/.exec(
        (await page.getByText(/spaces? in view/).textContent()) ?? "",
      )![0],
    );

    await page
      .getByRole("button", { name: "Use this view as the area" })
      .click();

    expect(await areaCount(page)).toBe(framed);
    await expect(page.locator(".network-area")).toHaveCount(1);
  });

  test("the box is in the address, survives a reload, and clears away", async ({
    page,
  }) => {
    await openMap(page);
    await page
      .getByRole("button", { name: "Use this view as the area" })
      .click();
    const inside = await areaCount(page);
    await expect(page).toHaveURL(/area=/);

    await page.reload();
    await expect(page.locator(".leaflet-container")).toBeVisible();
    expect(await areaCount(page)).toBe(inside);
    await expect(page.locator(".network-area")).toHaveCount(1);

    await page.getByRole("button", { name: "Clear area" }).click();
    await expect(page).not.toHaveURL(/area=/);
    await expect(page.locator(".network-area")).toHaveCount(0);
  });

  test("the controls and the chip pass the accessibility checks", async ({
    page,
  }) => {
    await openMap(page);
    await page
      .getByRole("button", { name: "Use this view as the area" })
      .click();
    await expect(
      page.getByRole("button", { name: "Clear area" }),
    ).toBeVisible();

    await expectNoA11yViolations(page);
  });
});
