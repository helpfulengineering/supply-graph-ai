import { test, expect, type Page } from "./mock-api";
import { expectNoA11yViolations } from "./a11y";

/**
 * Near me on the network map (#698), in a real browser.
 *
 * The list, the radius, the failure sentences and the privacy contract are
 * covered with a map double in `NetworkView.nearMe.test` and `useNearMe.test`.
 * What only a browser can show is the part the double fakes: the browser's own
 * geolocation answering, the position and circle actually drawn on the map and
 * framed in view, and the position being gone after a reload.
 */

const TOTAL = 40;
const HERE = { latitude: 40, longitude: 5 };

/** Forty spaces on an 8x5 grid; from the south-west corner, only a few are near. */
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
  await page.locator(".leaflet-container").waitFor({ state: "visible" });
  await expect(page.getByText(/spaces? in view/)).toBeVisible();
}

/** Whether the circle sits wholly inside the map, i.e. the map framed it. */
async function circleIsFramed(page: Page): Promise<boolean> {
  const map = await page.locator(".leaflet-container").boundingBox();
  const circle = await page.locator(".near-me-circle").boundingBox();
  if (!map || !circle) return false;
  return (
    circle.x >= map.x - 1 &&
    circle.y >= map.y - 1 &&
    circle.x + circle.width <= map.x + map.width + 1 &&
    circle.y + circle.height <= map.y + map.height + 1
  );
}

test.describe("near me on the map (mocked)", () => {
  test.use({
    geolocation: HERE,
    permissions: ["geolocation"],
    locale: "de-DE",
  });

  test.beforeEach(async ({ page }, testInfo) => {
    test.skip(testInfo.project.name === "real-api", "asserts fixture data");
    await routeGrid(page);
  });

  test("draws you and the radius, framed in view, and lists only what is near", async ({
    page,
  }) => {
    await openMap(page);
    await page.getByRole("button", { name: "Near me" }).click();

    await expect(
      page.getByText(/^Within 25 km of you: 1 space$/),
    ).toBeVisible();
    await expect(page.locator(".near-me-position")).toHaveCount(1);
    await expect(page.locator(".near-me-circle")).toHaveCount(1);
    await expect.poll(() => circleIsFramed(page)).toBe(true);
    await expect(page.getByText("0.0 km away")).toBeVisible();

    await page.getByLabel("Distance").selectOption("250");
    await expect(
      page.getByText(/^Within 250 km of you: 4 spaces$/),
    ).toBeVisible();
    await expect.poll(() => circleIsFramed(page)).toBe(true);
  });

  test("frames the radius when it changes while the map is still zooming", async ({
    page,
  }) => {
    await openMap(page);
    await page.getByRole("button", { name: "Near me" }).click();
    await expect(page.locator(".near-me-circle")).toHaveCount(1);
    await expect.poll(() => circleIsFramed(page)).toBe(true);

    // Done inside the page so the change always lands during the zoom: Leaflet
    // drops any view set while a zoom animates, and that lasts only 250ms.
    const midZoom = await page.evaluate(async () => {
      const frame = () => new Promise(requestAnimationFrame);
      while (document.querySelector(".leaflet-zoom-anim")) await frame();
      document.querySelector<HTMLElement>(".leaflet-control-zoom-in")!.click();
      while (!document.querySelector(".leaflet-zoom-anim")) await frame();
      const distance =
        document.querySelector<HTMLSelectElement>("#near-me-radius")!;
      distance.value = "250";
      distance.dispatchEvent(new Event("change", { bubbles: true }));
      return document.querySelector(".leaflet-zoom-anim") !== null;
    });
    expect(midZoom).toBe(true);

    await expect(
      page.getByText(/^Within 250 km of you: 4 spaces$/),
    ).toBeVisible();
    await expect.poll(() => circleIsFramed(page)).toBe(true);
  });

  test("opens the map on the radius when Near me was turned on in the list", async ({
    page,
  }) => {
    await page.goto("/facilities");
    await page.getByRole("button", { name: "Near me" }).click();
    await page.getByLabel("Distance").selectOption("250");
    await expect(
      page.getByText(/^Within 250 km of you: 4 spaces$/),
    ).toBeVisible();

    await page.getByRole("radio", { name: "Map" }).click();
    await expect(page.locator(".near-me-circle")).toHaveCount(1);
    // Past the 250ms a zoom takes, so a frame that is then lost is caught.
    await page.waitForTimeout(600);
    expect(await circleIsFramed(page)).toBe(true);
  });

  test("Clear takes both off the map and puts the list back", async ({
    page,
  }) => {
    await openMap(page);
    await page.getByRole("button", { name: "Near me" }).click();
    await expect(page.locator(".near-me-circle")).toHaveCount(1);

    await page.getByRole("button", { name: "Clear location" }).click();

    await expect(page.locator(".near-me-circle")).toHaveCount(0);
    await expect(page.locator(".near-me-position")).toHaveCount(0);
    await expect(page.getByText(/spaces? in view/)).toBeVisible();
  });

  test("a reload forgets it, and neither the address nor storage ever held it", async ({
    page,
  }) => {
    await openMap(page);
    // Everything the page keeps, bar the persisted query cache: that is public
    // server data written on a throttle, so a slow runner lands the write
    // between the two snapshots and the comparison fails for a reason that has
    // nothing to do with the position.
    const stored = () =>
      page.evaluate(() => {
        const { "ohm-query-cache": _cache, ...local } = { ...localStorage };
        return JSON.stringify([local, { ...sessionStorage }]);
      });
    const before = await stored();

    await page.getByRole("button", { name: "Near me" }).click();
    await expect(page.locator(".near-me-circle")).toHaveCount(1);
    await page.getByLabel("Distance").selectOption("50");

    expect(new URL(page.url()).search).toBe("?view=map");
    expect(await stored()).toBe(before);

    await page.reload();
    await page.locator(".leaflet-container").waitFor({ state: "visible" });

    await expect(page.locator(".near-me-circle")).toHaveCount(0);
    await expect(page.getByRole("button", { name: "Near me" })).toBeVisible();
  });

  test("has no accessibility violations while a position is held", async ({
    page,
  }) => {
    await openMap(page);
    await page.getByRole("button", { name: "Near me" }).click();
    await expect(page.locator(".near-me-circle")).toHaveCount(1);
    await expectNoA11yViolations(page);
  });
});

test.describe("near me when the browser says no (mocked)", () => {
  test.use({ permissions: [], locale: "de-DE" });

  test.beforeEach(async ({ page }, testInfo) => {
    test.skip(testInfo.project.name === "real-api", "asserts fixture data");
    await routeGrid(page);
  });

  test("gives one sentence and leaves the map as it was", async ({ page }) => {
    await openMap(page);
    await page.getByRole("button", { name: "Near me" }).click();

    await expect(page.getByText(/blocked for this site/i)).toBeVisible();
    await expect(page.locator(".near-me-circle")).toHaveCount(0);
    await expect(page.getByText(/spaces? in view/)).toBeVisible();
    await expect(page.getByRole("button", { name: "Near me" })).toBeEnabled();
  });
});
