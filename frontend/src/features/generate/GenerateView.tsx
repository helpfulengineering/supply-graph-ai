"use client";

/**
 * Generate an OKH manifest from one or more repository URLs.
 *
 * Submit-then-poll against async Celery jobs so generation can run longer than
 * the SPA nginx proxy timeout. Each URL is its own job with a real progress bar.
 *
 * An anonymous visitor can sign up here without leaving the page, so an
 * edited result and the repository address survive. Download, or hand the
 * reviewed manifest straight to matching — the API accepts an inline
 * `okh_manifest`.
 */

import { useEffect, useMemo, useState } from "react";
import { FIELD, FIELD_SM, LABEL } from "../../components/ui/field";
import {
  PANEL,
  PANEL_ACCENT,
  PANEL_BODY,
  PANEL_DANGER,
  PANEL_INSET,
  PANEL_WARNING,
} from "../../components/ui/surface";
import { BODY_MUTED, CARD_TITLE } from "../../components/ui/typography";
import { PageHero } from "../../components/layout/PageHero";
import { useQueries, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { withNavState } from "../../lib/navState";
import { ApiError } from "../../api/ohm/client";
import {
  createOkh,
  getGenerateJobEvents,
  getGenerateJobStatus,
  putGenerationProvenance,
  revokeGenerateJob,
  submitGenerateJobs,
  type GenerateJobRef,
  type GenerateJobStatus,
  type OkhQualityReport,
} from "../../api/ohm/okh";
import { toQualityBanner } from "./qualityBanner";
import { downloadManifest } from "./serialize";
import { useProcessDerivation } from "./useProcessDerivation";
import { missingRequired } from "./manifestTiers";
import { TieredEditor } from "./TieredEditor";
import { ProvenanceRecord } from "./ProvenanceRecord";
import { ReopenRecord } from "./ReopenRecord";
import { LlmAccountNotice } from "./LlmAccountNotice";
import { LlmForecast, LlmOutcome } from "./LlmStatus";
import { fetchLLMAccess } from "../../api/ohm/llm";
import { InlineEntrance, type Entrance } from "../auth/InlineEntrance";
import { AffiliationPicker } from "../create/AffiliationPicker";
import { useAuth } from "../../context/AuthContext";
import {
  liveRecordFrom,
  readGenerationProvenance,
  type GenerationProvenance,
} from "./generationProvenance";
import { plannedStages, stageLabel as labelFor } from "./jobProgress";
import { parseRepoUrlList } from "./urlValidation";
import {
  aggregatePercent,
  isTerminalJobState,
  progressPercent,
  stageLabel,
} from "./jobProgress";
import { cn } from "@/lib/utils";

type Manifest = Record<string, unknown>;

/**
 * Turn a failure into something a person can act on. The shared-token quota
 * case is called out specifically because it is expected to happen in normal
 * use, and "429" tells a non-technical user nothing.
 */
export function generationErrorMessage(err: unknown): string {
  if (err instanceof ApiError) {
    switch (err.status) {
      case 404:
        return "That repository couldn't be read. It may be private, misspelled, or moved — only public repositories are supported.";
      case 429:
        return "The shared rate limit for reading repositories has been reached. Please try again in a little while.";
      case 422:
        return `The repository couldn't be processed: ${err.message}`;
      case 503:
        return "Background generation isn't available on this node right now. Please try again later.";
      case 504:
      case 408:
        return "The repository took too long to read. Very large repositories can exceed the time limit.";
      default:
        return err.status >= 500
          ? "Something went wrong while reading the repository. Please try again."
          : err.message;
    }
  }
  return err instanceof Error ? err.message : "Generation failed.";
}

function ProgressBar({
  label,
  value,
  id,
}: {
  label: string;
  value: number;
  id: string;
}) {
  return (
    <div className="space-y-1">
      <div className="flex justify-between gap-2 text-sm">
        <span className="text-foreground">{label}</span>
        <span className="tabular-nums text-muted-foreground">{value}%</span>
      </div>
      {/* role on the track so a 0% fill is still an accessible, visible control */}
      <div
        id={id}
        role="progressbar"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={value}
        aria-label={label}
        className="h-2 overflow-hidden rounded-full bg-muted"
      >
        <div
          className="h-full rounded-full bg-primary transition-[width] duration-300"
          style={{ width: `${value}%` }}
        />
      </div>
    </div>
  );
}

/**
 * Time since the run began, ticking.
 *
 * Its own component so the second-by-second re-render stays here rather than
 * driving the whole view — the progress bar and the job list only change when
 * the server says something new.
 */
function Elapsed({ since }: { since: number }) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(id);
  }, []);
  const seconds = Math.max(0, Math.round((now - since) / 1000));
  return (
    <p className="text-xs tabular-nums text-muted-foreground">
      {seconds < 60
        ? `${seconds}s elapsed`
        : `${Math.floor(seconds / 60)}m ${seconds % 60}s elapsed`}
    </p>
  );
}

export function GenerateView() {
  const router = useRouter();
  const { signedIn } = useAuth();
  const [entrance, setEntrance] = useState<Entrance | null>(null);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [onBehalfOf, setOnBehalfOf] = useState("");
  const [url, setUrl] = useState("");
  const [urlError, setUrlError] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [jobs, setJobs] = useState<GenerateJobRef[]>([]);
  const [active, setActive] = useState(false);
  const [manifest, setManifest] = useState<Manifest | null>(null);
  const derivation = useProcessDerivation(manifest, setManifest);
  const [provenance, setProvenance] = useState<GenerationProvenance | null>(
    null,
  );
  const [noLlm, setNoLlm] = useState(false);
  const [needsAccount, setNeedsAccount] = useState(false);
  // Signing up from the account message must leave the typed address in place
  // and let the next Generate use the language model.
  useEffect(() => {
    if (signedIn) setNeedsAccount(false);
  }, [signedIn]);
  const queryClient = useQueryClient();
  // Read afresh each visit: an operator may have just changed it, and every
  // run by a visitor moves the daily count. A node that cannot say costs the
  // line about it, never the page.
  const access = useQuery({
    queryKey: ["llm", "access", signedIn],
    queryFn: fetchLLMAccess,
    retry: false,
    staleTime: 0,
  }).data;
  const willUseLlm = !noLlm && access?.will_run !== false;
  const [startedAt, setStartedAt] = useState<number | null>(null);
  const [report, setReport] = useState<OkhQualityReport | null>(null);
  const [selectedJobId, setSelectedJobId] = useState<string | null>(null);

  const statusQueries = useQueries({
    queries: jobs.map((job) => ({
      queryKey: ["okh-generate-job", job.job_id] as const,
      queryFn: () => getGenerateJobStatus(job.job_id),
      enabled: active && jobs.length > 0,
      refetchInterval: (q: {
        state: { data: GenerateJobStatus | undefined };
      }) => (isTerminalJobState(q.state.data?.state) ? false : 1000),
      retry: false,
    })),
  });

  // The run log for a single job, so finished stages stay on screen instead of
  // being replaced by whatever is running now. Status reports the current stage
  // only, and it is overwritten on every update — a stage shorter than the poll
  // never appears there at all (#375).
  //
  // One job only: a batch already gets a row each in the list below, and nine
  // stages times N repositories is a wall, not a status.
  const soleJob = jobs.length === 1 ? jobs[0] : null;
  const soleState = statusQueries[0]?.data?.state;
  const eventsQuery = useQuery({
    queryKey: ["okh-generate-job-events", soleJob?.job_id] as const,
    queryFn: () => getGenerateJobEvents(soleJob!.job_id),
    enabled: Boolean(soleJob),
    refetchInterval: isTerminalJobState(soleState) ? false : 1000,
    retry: false,
  });
  const ranStages = eventsQuery.data?.events ?? [];

  const liveRecord =
    ranStages.length > 0
      ? liveRecordFrom(ranStages, soleJob?.url ?? null)
      : null;

  const statuses = useMemo(() => {
    return jobs.map((job, i) => {
      const data = statusQueries[i]?.data;
      return {
        ...job,
        state: data?.state ?? "PENDING",
        stage: data?.stage,
        fraction: data?.fraction,
        message: data?.message,
        error: data?.error,
        manifest: data?.manifest,
        provenance: data?.provenance,
        quality_report: data?.quality_report,
      };
    });
  }, [jobs, statusQueries]);

  const allTerminal =
    jobs.length > 0 && statuses.every((s) => isTerminalJobState(s.state));

  useEffect(() => {
    if (!active || !allTerminal) return;
    setActive(false);
    const successes = statuses.filter(
      (s) => s.state === "SUCCESS" && s.manifest,
    );
    const failures = statuses.filter((s) => s.state === "FAILURE");
    if (successes.length === 0) {
      if (failures.length > 0) {
        setError(
          failures[0].error
            ? `Generation failed: ${failures[0].error}`
            : "Generation failed.",
        );
      } else if (!error) {
        setError("Generation was cancelled.");
      }
      return;
    }
    const pick = successes[0];
    setSelectedJobId(pick.job_id);
    derivation.load(pick.manifest as Manifest);
    // Parsed rather than cast: the server types this Dict[str, Any], so codegen
    // vouches for nothing. A malformed record costs this panel, not the run.
    setProvenance(readGenerationProvenance(pick.provenance));
    setReport((pick.quality_report as OkhQualityReport | null) ?? null);
    if (failures.length > 0) {
      setError(
        `${failures.length} of ${statuses.length} URL${statuses.length === 1 ? "" : "s"} failed. Showing a successful result.`,
      );
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps -- finalize once when the batch ends
  }, [active, allTerminal, statuses]);

  const run = async (withoutLlm = noLlm, source = url) => {
    const parsed = parseRepoUrlList(source);
    if (!parsed.valid) {
      setUrlError(parsed.message ?? "That URL can't be used.");
      return;
    }
    setUrlError(null);
    setError(null);
    setNeedsAccount(false);
    derivation.load(null);
    setReport(null);
    setSelectedJobId(null);
    setJobs([]);
    setActive(true);

    try {
      setStartedAt(Date.now());
      const batch = await submitGenerateJobs(parsed.urls, {
        noLlm: withoutLlm,
      });
      setJobs(batch.jobs);
    } catch (err) {
      setActive(false);
      if (err instanceof ApiError && err.status === 401 && !withoutLlm) {
        setNeedsAccount(true);
      } else {
        setError(generationErrorMessage(err));
      }
    }
    void queryClient.invalidateQueries({ queryKey: ["llm", "access"] });
  };

  // The repositories that were read, not whatever the box says by now.
  const runAgainWithLlm = () => {
    const source = jobs.map((job) => job.url).join(", ");
    setUrl(source);
    setNoLlm(false);
    void run(false, source);
  };

  const save = async () => {
    if (!manifest) return;
    setSaving(true);
    setSaveError(null);
    try {
      const { id } = await createOkh(manifest, {
        onBehalfOf: onBehalfOf.trim() || undefined,
      });
      if (provenance) await putGenerationProvenance(id, provenance);
      router.push(`/okh/${id}`);
    } catch (err) {
      setSaveError(
        err instanceof ApiError ? err.message : "Couldn't save this design.",
      );
      setSaving(false);
    }
  };

  const cancel = async () => {
    const running = statuses.filter((s) => !isTerminalJobState(s.state));
    await Promise.allSettled(running.map((s) => revokeGenerateJob(s.job_id)));
    setActive(false);
    setError("Generation was cancelled.");
  };

  const banner = manifest ? toQualityBanner(report) : null;
  const missing = manifest ? missingRequired(manifest) : [];
  // Nothing leaves the editor while its process copies may name a removed process.
  const blocked = missing.length > 0 || derivation.state !== "current";
  const aggregate = aggregatePercent(statuses);
  const showProgress = active || (jobs.length > 0 && !manifest && !allTerminal);

  return (
    <div className="space-y-6">
      <div>
        {/* Stages of one flow, not places — and two of the three do not exist
            until you run it: the progress list and the manifest editor are
            rendered conditionally, so anchors to them would be dead links on
            the page as first loaded. Terms rather than a string so that reads
            as the decision it is. */}
        <PageHero
          title="Generate a design from a URL"
          crumb={[
            { label: "repository" },
            { label: "extraction" },
            { label: "review" },
          ]}
        />
        <p className="mt-1 max-w-2xl text-sm text-muted-foreground">
          Point OHM at a public GitHub or GitLab repository and it will read
          what's there into a structured design record. You can paste several
          URLs separated by commas. Extraction is imperfect by nature — you
          review and correct it before doing anything with it.
        </p>
      </div>

      <div className={PANEL}>
        <label htmlFor="repo-url" className={LABEL}>
          Repository URL(s)
        </label>
        <div className="mt-1.5 flex gap-2">
          <input
            id="repo-url"
            type="text"
            value={url}
            disabled={active}
            placeholder="https://github.com/owner/project, https://gitlab.com/…"
            onChange={(e) => {
              setUrl(e.target.value);
              if (urlError) setUrlError(null);
            }}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !active) void run();
            }}
            aria-invalid={urlError ? true : undefined}
            aria-describedby={urlError ? "repo-url-error" : "repo-url-hint"}
            className={`${FIELD} flex-1`}
          />
          <button
            type="button"
            onClick={() => void run()}
            disabled={active}
            className="rounded-md bg-primary px-5 py-2 text-sm font-semibold text-on-accent hover:bg-primary disabled:opacity-60"
          >
            {active ? "Reading…" : "Generate"}
          </button>
        </div>
        <p id="repo-url-hint" className="mt-1.5 text-xs text-muted-foreground">
          Separate multiple repositories with commas.
        </p>

        {/* min-h-7: the responsive lane measures a checkbox's LABEL, since the
            row is what a thumb hits. A flex label is block-level and so spans
            the panel, and at the line-height of its text it sat at 20px —
            under the 24px WCAG 2.5.8 floor. */}
        <label className="mt-3 flex min-h-7 items-center gap-2 text-sm text-foreground">
          <input
            type="checkbox"
            checked={noLlm}
            disabled={active}
            onChange={(e) => setNoLlm(e.target.checked)}
            className="h-4 w-4 rounded border-border"
          />
          Skip the language model
        </label>
        <p className="mt-1 text-xs text-muted-foreground">
          Faster, and it never invents a field — but it reads less out of prose,
          so more of the manifest comes back empty.
        </p>
        {access && (
          <LlmForecast
            access={access}
            skipped={noLlm}
            onSignIn={() => setEntrance("signin")}
          />
        )}
        {urlError && (
          <p
            id="repo-url-error"
            role="alert"
            className="mt-1.5 text-sm text-destructive"
          >
            {urlError}
          </p>
        )}
      </div>

      {/* Beside the button that caused it: further down, a phone shows nothing
          happening. */}
      {needsAccount && (
        <LlmAccountNotice
          limitReached={access?.access === "everyone"}
          onSignUp={() => setEntrance("signup")}
          onSignIn={() => setEntrance("signin")}
          onContinueWithoutLlm={() => {
            setNoLlm(true);
            void run(true);
          }}
        />
      )}

      {error && (
        <p
          role="alert"
          className={cn(
            PANEL_DANGER,
            "text-sm text-destructive bg-destructive/10",
          )}
        >
          {error}
        </p>
      )}

      {!showProgress && !manifest && !provenance && (
        <>
          <div className={cn(PANEL, PANEL_BODY)}>
            <h2 className={CARD_TITLE}>What will happen</h2>
            <p className={cn(BODY_MUTED, "mt-1")}>
              {plannedStages(willUseLlm).length} stages, typically under a
              minute. Each records what it produced, so every field in the
              result can be traced back to the layer that made it.
            </p>
            <ol className="mt-3 flex flex-wrap gap-x-2 gap-y-1.5">
              {plannedStages(willUseLlm).map((stage, i) => (
                <li
                  key={stage}
                  className={cn(
                    "text-sm text-muted-foreground",
                    i > 0 && "border-l border-border pl-2",
                  )}
                >
                  {labelFor(stage)}
                </li>
              ))}
            </ol>
          </div>
          <ReopenRecord onOpen={setProvenance} />
        </>
      )}

      {showProgress && (
        <div role="status" className={cn(PANEL_ACCENT, "space-y-4")}>
          <ProgressBar
            id="generate-aggregate-progress"
            label={
              jobs.length > 1
                ? `Overall progress (${statuses.filter((s) => s.state === "SUCCESS").length}/${jobs.length} done)`
                : stageLabel(statuses[0]?.stage, statuses[0]?.state)
            }
            value={aggregate}
          />
          {startedAt !== null && <Elapsed since={startedAt} />}
          {statuses.length > 1 && (
            <ul className="space-y-3">
              {statuses.map((s) => (
                <li key={s.job_id}>
                  <p className="mb-1 truncate font-mono text-xs text-muted-foreground">
                    {s.url}
                  </p>
                  <ProgressBar
                    id={`generate-progress-${s.job_id}`}
                    label={stageLabel(s.stage, s.state)}
                    value={progressPercent(s.state, s.fraction)}
                  />
                </li>
              ))}
            </ul>
          )}
          {active && (
            <button
              type="button"
              onClick={() => void cancel()}
              className={FIELD_SM}
            >
              Cancel
            </button>
          )}
        </div>
      )}

      {/* Not gated on showProgress: that goes false the moment the batch is
          terminal, and a failed run's stages are the only account of how far
          it got. `live` drops with it, so the heading stops claiming the run
          is still going. */}
      {!provenance && liveRecord && (
        <ProvenanceRecord record={liveRecord} live={!allTerminal} />
      )}

      {allTerminal &&
        statuses.filter((s) => s.state === "SUCCESS" && s.manifest).length >
          1 && (
          <div className="flex flex-wrap gap-2">
            {statuses
              .filter((s) => s.state === "SUCCESS" && s.manifest)
              .map((s) => (
                <button
                  key={s.job_id}
                  type="button"
                  onClick={() => {
                    setSelectedJobId(s.job_id);
                    derivation.load(s.manifest as Manifest);
                    // Also swapped, or the record would describe the run the
                    // reader just navigated away from.
                    setProvenance(readGenerationProvenance(s.provenance));
                    setReport(
                      (s.quality_report as OkhQualityReport | null) ?? null,
                    );
                  }}
                  className={
                    selectedJobId === s.job_id
                      ? "rounded-md bg-primary px-3 py-1.5 text-sm text-on-accent"
                      : "rounded-md border border-border px-3 py-1.5 text-sm"
                  }
                >
                  Review {s.url?.replace(/^https:\/\//, "")}
                </button>
              ))}
          </div>
        )}

      {manifest && banner && (
        <>
          <div className={banner.tone === "warn" ? PANEL_WARNING : PANEL_INSET}>
            <p className="text-sm font-medium text-foreground">
              {banner.headline}
            </p>
            {banner.recommendations.length > 0 && (
              <ul className="mt-2 list-disc pl-5 text-sm text-muted-foreground">
                {banner.recommendations.map((r) => (
                  <li key={r}>{r}</li>
                ))}
              </ul>
            )}
            <LlmOutcome
              status={report?.llm_status}
              onRunAgain={access?.will_run ? runAgainWithLlm : undefined}
            />
          </div>

          <div className={PANEL}>
            <TieredEditor manifest={manifest} onChange={derivation.edit} />
          </div>

          {provenance && <ProvenanceRecord record={provenance} />}

          {signedIn && (
            <AffiliationPicker
              value={onBehalfOf}
              onChange={setOnBehalfOf}
              disabled={saving}
              className={`${FIELD} mt-1 w-full max-w-sm`}
            />
          )}

          <div className="flex flex-wrap items-center gap-3">
            <button
              type="button"
              disabled={blocked}
              onClick={() => downloadManifest(manifest, "yaml")}
              className="rounded-md bg-primary px-5 py-2 text-sm font-semibold text-on-accent hover:bg-primary disabled:opacity-60"
            >
              Download YAML
            </button>
            <button
              type="button"
              disabled={blocked}
              onClick={() => downloadManifest(manifest, "json")}
              className={`${FIELD} px-5 font-semibold disabled:opacity-60`}
            >
              Download JSON
            </button>
            {signedIn ? (
              <button
                type="button"
                disabled={saving || blocked}
                onClick={() => void save()}
                className={`${FIELD} px-5 font-semibold disabled:opacity-60`}
              >
                {saving ? "Saving…" : "Save to this node"}
              </button>
            ) : (
              <button
                type="button"
                onClick={() => setEntrance("signup")}
                className={`${FIELD} px-5 font-semibold`}
              >
                Sign in to save
              </button>
            )}
            <button
              type="button"
              disabled={blocked}
              onClick={() =>
                router.push(
                  withNavState("/match", {
                    okhManifest: manifest,
                    okhTitle:
                      typeof manifest.title === "string"
                        ? manifest.title
                        : undefined,
                  }),
                )
              }
              className={`${FIELD} px-5 font-semibold disabled:opacity-60`}
            >
              Find who can build this
            </button>
            {derivation.state === "updating" && (
              <p role="status" className="text-sm text-muted-foreground">
                Updating the process requirements…
              </p>
            )}
            {derivation.state === "failed" && (
              <p role="alert" className="text-sm text-warning">
                Couldn&apos;t bring the process requirements in line with the
                process list, so the file would be inconsistent.{" "}
                <button
                  type="button"
                  onClick={derivation.retry}
                  className="font-medium underline"
                >
                  Try again
                </button>
              </p>
            )}
            {missing.length > 0 && (
              <p className="text-sm text-warning">
                Fill in {missing.length} required field
                {missing.length === 1 ? "" : "s"} first.
              </p>
            )}
            {saveError && (
              <p role="alert" className="text-sm text-destructive">
                {saveError}
              </p>
            )}
          </div>

          <p className="text-xs text-muted-foreground">
            Download keeps a copy on this computer.
          </p>
        </>
      )}
      {entrance && (
        <InlineEntrance start={entrance} onClose={() => setEntrance(null)} />
      )}
    </div>
  );
}
