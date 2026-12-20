/**
 * The rectangle a reader draws on the network map (#697), and how it travels in
 * the address as `?area=south,west,north,east`.
 *
 * Every way of making one goes through `makeArea`, so what reaches the list and
 * the address is always ordered, on the globe, and no finer than about ten
 * metres.
 */
export interface Area {
  south: number;
  west: number;
  north: number;
  east: number;
}

const round = (n: number) => Math.round(n * 1e4) / 1e4;
const clamp = (n: number, limit: number) =>
  Math.min(limit, Math.max(-limit, n));

/** Two coordinates as [low, high], on the globe and rounded. */
function span(a: number, b: number, limit: number): [number, number] {
  const [x, y] = [a, b].map((v) => round(clamp(v, limit)));
  return [Math.min(x, y), Math.max(x, y)];
}

/**
 * The box between two corners, or null when it has no area.
 *
 * Clamped because a map panned past the antimeridian reports longitudes beyond
 * ±180. Null for a zero-size box so a click without a drag draws nothing.
 */
export function makeArea(
  lat1: number,
  lon1: number,
  lat2: number,
  lon2: number,
): Area | null {
  const [south, north] = span(lat1, lat2, 90);
  const [west, east] = span(lon1, lon2, 180);
  return south === north || west === east ? null : { south, west, north, east };
}

export function areaToParam({ south, west, north, east }: Area): string {
  return [south, west, north, east].join(",");
}

/** The area an address names, or null for anything that is not four numbers. */
export function areaFromParam(value: string | null): Area | null {
  const parts = value?.split(",").map((s) => (s.trim() ? Number(s) : NaN));
  if (!parts || parts.length !== 4 || !parts.every(Number.isFinite))
    return null;
  return makeArea(parts[0], parts[1], parts[2], parts[3]);
}

export function spacesInArea<T extends { lat: number; lon: number }>(
  spaces: T[],
  { south, west, north, east }: Area,
): T[] {
  return spaces.filter(
    (s) => s.lat >= south && s.lat <= north && s.lon >= west && s.lon <= east,
  );
}
