export interface Point {
  lat: number;
  lon: number;
}

export type Unit = "km" | "mi";

export const RADIUS_PRESETS = [5, 10, 25, 50, 100, 250];

const EARTH_RADIUS_KM = 6371.0088;
const KM_PER_MILE = 1.609344;
const MILE_REGIONS = new Set(["US", "GB", "LR", "MM"]);

const rad = (deg: number) => (deg * Math.PI) / 180;

/** Great-circle distance (haversine), which also takes the short way round the antimeridian. */
export function distanceKm(a: Point, b: Point): number {
  const dLat = rad(b.lat - a.lat);
  const dLon = rad(b.lon - a.lon);
  const h =
    Math.sin(dLat / 2) ** 2 +
    Math.cos(rad(a.lat)) * Math.cos(rad(b.lat)) * Math.sin(dLon / 2) ** 2;
  return 2 * EARTH_RADIUS_KM * Math.asin(Math.sqrt(h));
}

/** The spaces within `radiusKm` of `centre`, nearest first, each with its distance. */
export function spacesNear<T extends Point>(
  spaces: T[],
  centre: Point,
  radiusKm: number,
): { space: T; km: number }[] {
  return spaces
    .map((space) => ({ space, km: distanceKm(centre, space) }))
    .filter((near) => near.km <= radiusKm)
    .sort((a, b) => a.km - b.km);
}

/** Miles where the locale's region measures roads in them; kilometres otherwise. */
export function unitForLocale(locale: string): Unit {
  try {
    const { region } = new Intl.Locale(locale).maximize();
    return region && MILE_REGIONS.has(region) ? "mi" : "km";
  } catch {
    return "km";
  }
}

export const toKm = (value: number, unit: Unit) =>
  unit === "mi" ? value * KM_PER_MILE : value;

/** A distance in the chosen unit: a decimal while it is small, whole numbers once it is not. */
export function formatDistance(km: number, unit: Unit): string {
  const value = unit === "mi" ? km / KM_PER_MILE : km;
  return `${value < 10 ? value.toFixed(1) : Math.round(value)} ${unit}`;
}
