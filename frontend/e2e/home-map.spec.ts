import { test, expect } from "./mock-api";

/**
 * The home page map is for looking at (#702).
 *
 * It used to raise a "Spaces in view" sheet over itself on the first gesture,
 * which covered half the map the reader had just reached for. Pointer, wheel
 * and key are the three ways the map is moved, so all three are tried, and what
 * is asserted is the absence of the cause rather than of one named element:
 * nothing painted over the map from a fixed position.
 */

test("dragging, zooming and pressing a key on the home map raise nothing over it", async ({
  page,
}) => {
  await page.goto("/");
  const map = page.locator(".leaflet-container");
  await map.waitFor({ state: "visible" });
  const box = await map.boundingBox();
  if (!box) throw new Error("the map has no box to act on");
  const x = box.x + box.width / 2;
  const y = box.y + box.height / 2;
  const panePosition = () =>
    page.locator(".leaflet-map-pane").evaluate((el) => el.style.transform);
  const before = await panePosition();

  await page.mouse.move(x, y);
  await page.mouse.down();
  await page.mouse.move(x - 40, y - 20, { steps: 8 });
  await page.mouse.up();
  await page.mouse.wheel(0, -300);
  await map.focus();
  await page.keyboard.press("ArrowRight");

  // The map still answers: the drag moved it.
  await expect.poll(panePosition).not.toBe(before);

  // And nothing was raised over it.
  await expect(
    page.getByRole("complementary", { name: "Spaces in view" }),
  ).toHaveCount(0);
  const fixedOverMap = await page.evaluate(
    ([px, py]) =>
      document
        .elementsFromPoint(px!, py!)
        .filter((el) => getComputedStyle(el).position === "fixed")
        .map((el) => el.tagName),
    [x, y],
  );
  expect(fixedOverMap).toEqual([]);
});
