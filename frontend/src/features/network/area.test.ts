import { describe, expect, it } from "vitest";
import { areaFromParam, areaToParam, makeArea, spacesInArea } from "./area";

describe("makeArea", () => {
  it("orders the corners, whichever way the box was dragged", () => {
    expect(makeArea(52.6, 13.6, 52.4, 13.2)).toEqual({
      south: 52.4,
      west: 13.2,
      north: 52.6,
      east: 13.6,
    });
  });

  it("rounds to about ten metres, so the address stays short", () => {
    expect(makeArea(52.400049, 13.2, 52.6, 13.600051)).toEqual({
      south: 52.4,
      west: 13.2,
      north: 52.6,
      east: 13.6001,
    });
  });

  it("clamps to the globe, since a panned map can report the next world over", () => {
    expect(makeArea(-95, -190, 95, 190)).toEqual({
      south: -90,
      west: -180,
      north: 90,
      east: 180,
    });
  });

  it("is nothing when the box has no area, as a click without a drag does", () => {
    expect(makeArea(52.5, 13.4, 52.5, 13.6)).toBeNull();
    expect(makeArea(52.4, 13.4, 52.6, 13.4)).toBeNull();
  });
});

describe("the ?area= parameter", () => {
  const area = { south: 52.4, west: 13.2, north: 52.6, east: 13.6 };

  it("round-trips south,west,north,east", () => {
    expect(areaToParam(area)).toBe("52.4,13.2,52.6,13.6");
    expect(areaFromParam("52.4,13.2,52.6,13.6")).toEqual(area);
  });

  it.each([
    null,
    "",
    "nonsense",
    "52.4,13.2,52.6",
    "52.4,13.2,52.6,13.6,1",
    "52.4,13.2,52.6,east",
    "52.4,13.2,52.6,",
    "52.4,13.2,52.4,13.6",
  ])("ignores %j rather than breaking the page", (value) => {
    expect(areaFromParam(value)).toBeNull();
  });
});

describe("spacesInArea", () => {
  const area = { south: 52.4, west: 13.2, north: 52.6, east: 13.6 };
  const inside = { id: "in", lat: 52.5, lon: 13.4 };
  const onTheEdge = { id: "edge", lat: 52.4, lon: 13.6 };
  const north = { id: "north", lat: 53, lon: 13.4 };
  const west = { id: "west", lat: 52.5, lon: 12 };

  it("keeps what is inside the box, edges included, and nothing else", () => {
    expect(spacesInArea([north, inside, west, onTheEdge], area)).toEqual([
      inside,
      onTheEdge,
    ]);
  });
});
