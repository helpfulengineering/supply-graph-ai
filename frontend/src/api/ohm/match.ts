import type { components } from "../generated/schema";
import {
  apiBaseUrl,
  apiClient,
  ApiError,
  errorMessage,
  requestIdFromError,
} from "./client";

export type LargestPart = components["schemas"]["LargestPart"];

export interface RunMatchParams {
  /** Catalogue design id. Omit when matching an inline manifest. */
  okhId?: string;
  /**
   * A full OKH manifest to match directly, without it being in the catalogue.
   *
   * This is what lets a design generated from a repository URL be matched
   * immediately: generation deliberately does not save (no accounts means no
   * owner or provenance), so there is no id to match by. The API accepts
   * `okh_manifest` as an alternative to `okh_id`.
   */
  okhManifest?: Record<string, unknown>;
  /** Cooking-domain design id (mutually exclusive with okhId/okhManifest). */
  recipeId?: string;
  maxResults?: number;
  qualityLevel?: string;
  strictMode?: boolean;
  /**
   * Which matching domain to use.
   *
   * Optional on the server, which auto-detects when it is absent — so leaving
   * it unset is a real choice rather than a missing field, and the selector
   * offers "Detect automatically" as its first option.
   */
  domain?: string;
  /** Size to assume for this run where the design states none. */
  largestPart?: LargestPart;
  /** Restrict matching to these facility IDs; empty/undefined means all. */
  okwIds?: string[];
  /** Match against the filtered network (local ∪ MoM); supersedes okwIds. */
  networkFilter?: Record<string, string | boolean>;
}

/**
 * Kept hand-written on purpose (#373).
 *
 * `POST /api/match` now declares a response model — a union discriminated on
 * `matching_mode` — but the *items* of `solutions` are typed `Dict[str, Any]`
 * there, deliberately: each carries a facility projection, a
 * `SupplyTree.to_dict()`, and `explanation` / `explanation_human` only when
 * `include_explanation` was requested. Freezing that server-side would filter
 * whichever part the request did not ask for.
 *
 * So there is no generated type to adopt here, and this stays the description
 * of what the UI reads. `RawMatchData` likewise stays a permissive superset of
 * both branches rather than the generated union: narrowing it would push a
 * discriminant check into every call site of the view model, which is a
 * refactor with its own tests to write, not a type swap.
 */
export interface RawSolution {
  facility_id?: string | null;
  facility_name?: string | null;
  confidence?: number;
  score?: number;
  rank?: number;
  /** Whether machine sizes were checked against part sizes. */
  machine_fit?: "verified" | "unverified" | "not_applicable" | null;
  /** Date of the copy, when machines of a facility synced from a peer are used. */
  status_as_of?: string | null;
  explanation_human?: string | null;
  /** Structured explanation; carries per-requirement match status. */
  explanation?: {
    requirement_matches?:
      { status?: string | null; requirement_value?: string | null }[] | null;
    missing_capabilities?: unknown[] | null;
    overall_status?: string | null;
    /** Mean of the per-requirement confidences; see matchViewModel. */
    overall_confidence?: number | null;
  } | null;
  match_type?: string | null;
  tree?: { id?: string | null } | null;
  /**
   * The full OKW facility record, as `facility.to_dict()` on the server.
   *
   * Typed loosely on purpose, like the rest of this interface: it is an OKW
   * document whose shape the match route does not narrow. What reads it —
   * contact export and the RFQ hand-off — goes through
   * `contact_export.facility_contact()` on the server rather than reaching into
   * the nesting here.
   */
  facility?: Record<string, unknown> | null;
}

export interface RawMatchData {
  solutions?: RawSolution[];
  coverage_gaps?: string[];
  human_summary?: { executive?: string; technical?: string } | null;
  match_summary_text?: string | null;
  total_solutions?: number;
  suggestions?: string[];
}

export interface RawMatchResponse {
  data?: RawMatchData;
}

/** Run a domain-aware match for an OKH design; returns the raw envelope. */
export async function runMatch(
  params: RunMatchParams,
): Promise<RawMatchResponse> {
  // The API requires exactly one of okh_id / okh_manifest / okh_url and 422s
  // with "Must provide either..." when given none — reachable from the UI, and
  // opaque by the time it reaches a toast. Guarded here.
  //
  // Deliberately NOT also checking that okh_id is a UUID: the deployed API
  // parses it as one, but that is the server's rule to enforce. Duplicating it
  // here rejects instances whose ids are shaped differently (the mocked lane,
  // for one) and puts the client in the business of guessing the server's
  // schema. A server that rejects the id says so, and formatValidationError
  // below makes that answer readable.
  //
  // `recipeId` is the third accepted carrier — the cooking domain posts a
  // recipe where manufacturing posts a design — and it is spelled out in the
  // body builder immediately below. Omitting it here rejected every cooking
  // match before it reached the network.
  if (!params.okhManifest && !params.okhId && !params.recipeId) {
    throw new ApiError(400, "Select a design before running a match.");
  }

  const { data, error, response } = await apiClient.POST("/api/match", {
    // The generated schema marks many match-request fields as required, but the
    // API defaults them server-side; the minimal set below is what the endpoint
    // needs (verified against the live endpoint). Cast to satisfy the strict
    // generated body type without enumerating server-defaulted fields.
    body: {
      // Exactly one of these carries the design; the API accepts any of them.
      ...(params.okhManifest
        ? { okh_manifest: params.okhManifest }
        : params.recipeId
          ? { recipe_id: params.recipeId }
          : { okh_id: params.okhId }),
      max_results: params.maxResults ?? 10,
      include_human_summary: true,
      include_explanation: true,
      quality_level: params.qualityLevel,
      strict_mode: params.strictMode,
      // Omitted rather than nulled when unset: absent is what makes the server
      // auto-detect, which is a different instruction from "no domain".
      ...(params.domain ? { domain: params.domain } : {}),
      ...(params.largestPart ? { largest_part: params.largestPart } : {}),
      // Network match (local ∪ MoM) can combine with an explicit id subset.
      ...(params.networkFilter ? { network_filter: params.networkFilter } : {}),
      ...(params.okwIds && params.okwIds.length > 0
        ? { okw_ids: params.okwIds }
        : {}),
    } as never,
  });
  if (error || !response.ok) {
    throw new ApiError(
      response.status,
      errorMessage(error, `Match failed (HTTP ${response.status})`),
      requestIdFromError(error, response),
    );
  }
  return (data ?? {}) as RawMatchResponse;
}

/** A design a facility can produce (reverse-match result row). */
export interface FacilityDesign {
  okh_id: string;
  okh_title: string | null;
  confidence: number;
  rank: number;
}

export interface FacilityDesignsResult {
  facility_name: string | null;
  designs: FacilityDesign[];
  total_designs: number;
}

/**
 * Reverse match: the designs a facility can produce, ranked by confidence.
 *
 * Uses a raw fetch (not the generated client) because POST /api/match/facility
 * is newer than the committed OpenAPI schema; swap to `apiClient` once the
 * schema is regenerated. Goes through globalThis.fetch so MSW still intercepts.
 */
export async function fetchDesignsForFacility(
  okwId: string,
  opts: { minConfidence?: number; maxResults?: number } = {},
): Promise<FacilityDesignsResult> {
  const response = await globalThis.fetch(`${apiBaseUrl}/api/match/facility`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      okw_id: okwId,
      min_confidence: opts.minConfidence ?? 0.1,
      max_results: opts.maxResults ?? 10,
    }),
  });
  const body = await response.json().catch(() => null);
  if (!response.ok) {
    throw new ApiError(
      response.status,
      errorMessage(
        body,
        `Failed to load producible designs (HTTP ${response.status})`,
      ),
      requestIdFromError(body, response),
    );
  }
  const data = (body as { data?: Partial<FacilityDesignsResult> })?.data ?? {};
  return {
    facility_name: data.facility_name ?? null,
    designs: (data.designs ?? []) as FacilityDesign[],
    total_designs: data.total_designs ?? data.designs?.length ?? 0,
  };
}

export interface MatchDomain {
  /** The key the API matches on ("manufacturing"). */
  id: string;
  /** Display label ("Manufacturing & Hardware Production"). Not a valid `domain`. */
  name: string;
  status?: string | null;
  version?: string | null;
  supported_input_types?: string[] | null;
}

/**
 * The domains this node can match in.
 *
 * Richer than /api/utility/domains, which the app already calls: this carries
 * status, version and supported input types, which is what makes a selector
 * worth having rather than a list of names.
 */
export async function listMatchDomains(): Promise<MatchDomain[]> {
  const { data, error, response } = await apiClient.GET("/api/match/domains");
  if (error || !response.ok) {
    throw new ApiError(
      response.status,
      errorMessage(error, `Could not load domains (HTTP ${response.status})`),
    );
  }
  const body = (data ?? {}) as Record<string, unknown>;
  const payload = (body.data as Record<string, unknown>) ?? body;
  const items = (payload.domains ?? payload.items ?? []) as MatchDomain[];
  return Array.isArray(items) ? items : [];
}

/** What the export sends per facility — the API's own shape. */
export type ContactExportBody =
  components["schemas"]["ContactExportRequest"];

/**
 * Export selected match results as a contact list.
 *
 * Returns the file and the name the server chose for it, because the name
 * carries the design and the date: two exports a week apart are meant to be
 * diffable in a directory, which needs them to be distinguishable there.
 *
 * `parseAs: "blob"` because the body is CSV or a JSON *file*, not a JSON
 * envelope — without it openapi-fetch parses it and the download arrives
 * mangled.
 */
export async function exportMatchContacts(
  body: ContactExportBody,
): Promise<{ blob: Blob; filename: string }> {
  const { data, error, response } = await apiClient.POST(
    "/api/match/export/contacts",
    { body, parseAs: "blob" },
  );
  if (error || !response.ok || !data) {
    throw new ApiError(
      response.status,
      errorMessage(error, "Could not export contacts"),
    );
  }
  const disposition = response.headers.get("content-disposition") ?? "";
  const match = /filename="([^"]+)"/.exec(disposition);
  return {
    blob: data as Blob,
    filename: match?.[1] ?? `contacts.${body.format ?? "csv"}`,
  };
}
