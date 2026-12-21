import { describe, expect, it } from "vitest";
import {
  RADIUS_PRESETS,
  distanceKm,
  formatDistance,
  spacesNear,
  toKm,
  unitForLocale,
} from "./nearMe";

const BERLIN = { lat: 52.52, lon: 13.405 };
const POTSDAM = { lat: 52.3906, lon: 13.0645 };
const PARIS = { lat: 48.8566, lon: 2.3522 };

describe("distanceKm", () => {
  it("is zero from a point to itself", () => {
    expect(distanceKm(BERLIN, BERLIN)).toBe(0);
  });

  it("matches known great-circle distances", () => {
    expect(distanceKm(BERLIN, POTSDAM)).toBeCloseTo(27.1, 0);
    expect(distanceKm(BERLIN, PARIS)).toBeCloseTo(878, -1);
  });

  it("is symmetric", () => {
    expect(distanceKm(BERLIN, PARIS)).toBeCloseTo(distanceKm(PARIS, BERLIN), 9);
  });

  it("goes the short way across the antimeridian", () => {
    const a = { lat: 0, lon: 179.5 };
    const b = { lat: 0, lon: -179.5 };
    expect(distanceKm(a, b)).toBeCloseTo(111.2, 0);
  });
});

describe("spacesNear", () => {
  const spaces = [
    { id: "paris", ...PARIS },
    { id: "potsdam", ...POTSDAM },
    { id: "berlin", ...BERLIN },
  ];

  it("keeps what is inside the radius, nearest first", () => {
    const near = spacesNear(spaces, BERLIN, 50);
    expect(near.map((n) => n.space.id)).toEqual(["berlin", "potsdam"]);
    expect(near[0]!.km).toBe(0);
    expect(near[1]!.km).toBeCloseTo(27.1, 0);
  });

  it("includes a space exactly on the edge", () => {
    const edge = distanceKm(BERLIN, POTSDAM);
    expect(spacesNear(spaces, BERLIN, edge).map((n) => n.space.id)).toContain(
      "potsdam",
    );
  });

  it("is empty when nothing is close enough", () => {
    expect(spacesNear(spaces, { lat: 0, lon: 0 }, 25)).toEqual([]);
  });
});

describe("units", () => {
  it("uses miles where miles are the road unit, kilometres elsewhere", () => {
    expect(unitForLocale("en-US")).toBe("mi");
    expect(unitForLocale("en-GB")).toBe("mi");
    expect(unitForLocale("en")).toBe("mi");
    expect(unitForLocale("de-DE")).toBe("km");
    expect(unitForLocale("fr")).toBe("km");
    expect(unitForLocale("en-AU")).toBe("km");
  });

  it("falls back to kilometres for a locale it cannot read", () => {
    expect(unitForLocale("not a locale!")).toBe("km");
  });

  it("converts a chosen radius to kilometres", () => {
    expect(toKm(25, "km")).toBe(25);
    expect(toKm(25, "mi")).toBeCloseTo(40.23, 2);
  });

  it("offers the agreed presets", () => {
    expect(RADIUS_PRESETS).toEqual([5, 10, 25, 50, 100, 250]);
  });

  it("formats a distance in the chosen unit, finer when close", () => {
    expect(formatDistance(0.04, "km")).toBe("0.0 km");
    expect(formatDistance(3.26, "km")).toBe("3.3 km");
    expect(formatDistance(27.1, "km")).toBe("27 km");
    expect(formatDistance(16.09344, "mi")).toBe("10 mi");
    expect(formatDistance(3.2, "mi")).toBe("2.0 mi");
  });
});
