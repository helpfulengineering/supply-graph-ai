"use client";

import { useQuery } from "@tanstack/react-query";
import { fetchApiRelease, fetchWebBuild } from "../../api/ohm/utility";
import { cn } from "@/lib/utils";
import { describeRelease } from "./release";

// What is running does not change under an open page, and a failed read is not
// worth hammering: the stamp is a courtesy, and says less rather than erroring.
const ONCE = { staleTime: Infinity, retry: false } as const;

/**
 * The running release, in the footer (#704).
 *
 * The web app and the API roll out separately, so each is read from where it is
 * served and shown together: a deploy that reached one and not the other reads
 * as a mismatch instead of a mystery.
 */
export function ReleaseStamp() {
  const api = useQuery({ queryKey: ["release", "api"], queryFn: fetchApiRelease, ...ONCE });
  const web = useQuery({ queryKey: ["release", "web"], queryFn: fetchWebBuild, ...ONCE });

  const release = describeRelease({
    web: web.data ?? null,
    api: api.data ?? null,
  });
  if (!release) return null;

  return (
    <p
      data-mismatch={release.mismatch || undefined}
      title={
        release.mismatch
          ? "The web app and the API are running different builds, so a deploy may be unfinished."
          : `API ${api.data?.build ?? "not reporting"} · web ${web.data ?? "not reporting"}`
      }
      className={cn("text-xs", release.mismatch && "font-medium text-warning")}
    >
      {release.text}
    </p>
  );
}
