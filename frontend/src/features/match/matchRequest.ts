import type { LargestPart, RunMatchParams } from "../../api/ohm/match";
import type { Unit } from "../okw/machineModel";

/**
 * Match-request builder (pure, unit-tested) — module 4.
 *
 * Maps a System Mode preset to concrete match-request params. The API has no
 * single "mode" field; a mode is expressed via quality_level + strict_mode
 * (relaxed → strict). Mirrors the roadmap's minimal/standard/strict presets.
 */

export type SystemMode = "minimal" | "standard" | "strict";

export interface SystemModeInfo {
  mode: SystemMode;
  label: string;
  description: string;
}

export const SYSTEM_MODES: SystemModeInfo[] = [
  {
    mode: "minimal",
    label: "Minimal",
    description:
      "Coverage + dependency checks only, relaxed thresholds. Fastest — for crisis or low-data contexts where a partial answer now beats a perfect one later.",
  },
  {
    mode: "standard",
    label: "Standard",
    description: "Adds quality and completeness checks. The default balance.",
  },
  {
    mode: "strict",
    label: "Strict",
    description:
      "All validations and thresholds enforced. Highest confidence, slowest — for production commitments.",
  },
];

const MODE_PARAMS: Record<
  SystemMode,
  { qualityLevel: string; strictMode: boolean }
> = {
  minimal: { qualityLevel: "hobby", strictMode: false },
  standard: { qualityLevel: "professional", strictMode: false },
  strict: { qualityLevel: "medical", strictMode: true },
};

export interface LargestPartForm {
  length: string;
  width: string;
  height: string;
  unit: Unit;
}

export const NO_LARGEST_PART: LargestPartForm = {
  length: "",
  width: "",
  height: "",
  unit: "mm",
};

/** What was typed as the node takes it: nothing, a size, or what is wrong. */
export function readLargestPart({ unit, ...sides }: LargestPartForm): {
  part?: LargestPart;
  error: string | null;
} {
  const given = Object.entries(sides).filter(([, value]) => value !== "");
  if (given.length === 0) return { error: null };
  if (given.some(([, value]) => !(Number(value) > 0))) {
    return { error: "Sizes must be more than zero." };
  }
  if (given.length === 1) {
    return { error: "Give at least two of length, width and height." };
  }
  const lengths = given.map(([side, value]) => [side, Number(value)]);
  return { part: { ...Object.fromEntries(lengths), unit }, error: null };
}

export function buildMatchRequest(
  okhId: string,
  mode: SystemMode,
  maxResults?: number,
  okwIds?: string[],
  networkFilter?: Record<string, string | boolean>,
  domain?: string,
): RunMatchParams {
  const subset = okwIds && okwIds.length > 0 ? { okwIds } : {};
  // Empty string is the selector's "detect automatically", and the server
  // detects when the field is absent — so it is dropped rather than sent.
  const chosen = domain ? { domain } : {};
  // Network filter (local ∪ MoM) can combine with an explicit id subset so the
  // Match page can pick individual MoM/local spaces from the network list.
  if (networkFilter) {
    return {
      okhId,
      ...MODE_PARAMS[mode],
      maxResults,
      networkFilter,
      ...subset,
      ...chosen,
    };
  }
  return { okhId, ...MODE_PARAMS[mode], maxResults, ...subset, ...chosen };
}

/**
 * Cooking-domain equivalent of `buildMatchRequest`: matches a recipe against a
 * set of kitchens (kitchen ids share the OKW id space — see
 * `KitchenCapability.is_cooking_capability`, so they pass through as okwIds).
 */
export function buildRecipeMatchRequest(
  recipeId: string,
  mode: SystemMode,
  maxResults?: number,
  kitchenIds?: string[],
): RunMatchParams {
  const subset = kitchenIds && kitchenIds.length > 0 ? { okwIds: kitchenIds } : {};
  return { recipeId, ...MODE_PARAMS[mode], maxResults, ...subset };
}

/**
 * Same, for a design that is not in the catalogue — a manifest generated from a
 * repository URL and reviewed in-session. Generation deliberately does not save,
 * so there is no id to match by.
 */
export function buildInlineMatchRequest(
  manifest: Record<string, unknown>,
  mode: SystemMode,
  maxResults?: number,
  okwIds?: string[],
  networkFilter?: Record<string, string | boolean>,
): RunMatchParams {
  const subset = okwIds && okwIds.length > 0 ? { okwIds } : {};
  const base = { okhManifest: manifest, ...MODE_PARAMS[mode], maxResults };
  return networkFilter
    ? { ...base, networkFilter, ...subset }
    : { ...base, ...subset };
}
