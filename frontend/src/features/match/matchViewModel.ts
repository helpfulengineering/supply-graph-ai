import type { RawMatchResponse } from "../../api/ohm/match";

/**
 * Match view-model (pure, unit-tested) — module 2 of the architecture.
 *
 * Narrows the raw match envelope into a ranked, presentation-ready view:
 * solutions sorted by confidence (then rank), the plain-language summary,
 * coverage gaps, and a total. No React.
 */

import { requirementStats, type RequirementStats } from "./nearMiss";

export interface RankedSolution {
  facilityName: string;
  facilityId: string | null;
  confidence: number;
  score: number;
  rank: number;
  explanation: string | null;
  /** Per-solution supply-tree id when the API returned one on the solution. */
  treeId: string | null;
  /**
   * The facility object the API returned, carried rather than rebuilt.
   *
   * `POST /api/match` puts the full OKW record on each solution
   * (`facility.to_dict()`), contact details and all. Dropping it here is what
   * made #501 possible: the RFQ hand-off synthesised a hollow replacement, so
   * every generated RFQ went out reading "Location not specified" with no way
   * to reach the facility it named. Contact export reads the same object, so
   * there is exactly one source for it.
   */
  facility: Record<string, unknown> | null;
  /**
   * Requirement coverage from the structured explanation. Null when the API
   * did not supply one — which must not be read as "nothing missing".
   */
  coverage: RequirementStats | null;
  /** Null when size does not apply to this match, or the API said nothing. */
  machineFit: "verified" | "unverified" | null;
  /** For a synced facility whose machines are used: how old their status is. */
  statusAsOf: string | null;
}

export interface MatchView {
  solutions: RankedSolution[];
  coverageGaps: string[];
  summary: string | null;
  totalSolutions: number;
}

export function toMatchView(raw: RawMatchResponse): MatchView {
  const data = raw.data ?? {};
  const solutions: RankedSolution[] = (data.solutions ?? [])
    .map((s) => ({
      facilityName: s.facility_name ?? "Unknown facility",
      facilityId: s.facility_id ?? null,
      // `confidence` is coverage-derived and reads 1.0 whenever everything
      // matched; `overall_confidence` is the mean of the per-requirement
      // figures the card's own text quotes. Showing the former put "confidence
      // 100%" next to "(confidence: 95%)" on the same card.
      confidence: s.explanation?.overall_confidence ?? s.confidence ?? 0,
      score: s.score ?? 0,
      rank: s.rank ?? 0,
      explanation: s.explanation_human ?? null,
      treeId: s.tree?.id ?? null,
      facility: (s.facility as Record<string, unknown> | undefined) ?? null,
      coverage: requirementStats(
        s.explanation as Parameters<typeof requirementStats>[0],
      ),
      machineFit:
        s.machine_fit === "verified" || s.machine_fit === "unverified"
          ? s.machine_fit
          : null,
      statusAsOf: s.status_as_of ?? null,
    }))
    .sort((a, b) => b.confidence - a.confidence || a.rank - b.rank);

  return {
    solutions,
    coverageGaps: data.coverage_gaps ?? [],
    summary: data.human_summary?.executive ?? data.match_summary_text ?? null,
    totalSolutions: data.total_solutions ?? solutions.length,
  };
}

/** Stable key for selecting a ranked solution in the UI. */
export function solutionSelectionKey(s: RankedSolution, index: number): string {
  return s.facilityId ?? s.treeId ?? `rank-${s.rank}-${index}`;
}
