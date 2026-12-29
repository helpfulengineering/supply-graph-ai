"use client";

import Link from "next/link";
import type { ReactNode } from "react";
import type { LLMAccess } from "../../api/ohm/llm";
import { BODY_MUTED } from "../../components/ui/typography";
import { useAuth } from "../../context/AuthContext";

/** Whether the next run uses the language model, said before it starts. */
export function LlmForecast({
  access,
  skipped,
  onSignIn,
}: {
  access: LLMAccess;
  skipped: boolean;
  onSignIn: () => void;
}) {
  const { isAdmin } = useAuth();
  const signIn = (
    <button type="button" onClick={onSignIn} className="font-medium underline">
      Sign in
    </button>
  );
  const settings = isAdmin && (
    <>
      {" "}
      <Link href="/settings/llm" className="font-medium underline">
        Change this in Settings
      </Link>
      .
    </>
  );
  const reasons: Record<string, ReactNode> = {
    disabled: <>The language model is switched off on this node.{settings}</>,
    not_configured: (
      <>
        The language model will not be used: no provider is connected to this
        node.{settings}
      </>
    ),
    needs_account: (
      <>
        The language model needs an account here. {signIn} to use it, or skip it
        to generate without one.
      </>
    ),
    daily_limit: (
      <>
        Today&apos;s language model runs for visitors are used up. {signIn} to
        use it now, or skip it to generate without one.
      </>
    ),
  };

  return (
    <p className={`${BODY_MUTED} mt-3`}>
      {skipped
        ? "The language model will not be used: you chose to skip it."
        : access.will_run
          ? "The language model will be used."
          : reasons[access.reason ?? ""]}
    </p>
  );
}

/**
 * What the finished run did, for the outcomes the node's own recommendations
 * leave out: it explains a failure or a refusal, and stays quiet about these.
 */
const OUTCOMES: Record<string, string> = {
  used: "The language model helped fill in this design.",
  not_requested: "Generated without the language model: you chose to skip it.",
  skipped:
    "Generated without the language model: the repository's own files were enough.",
};

export function LlmOutcome({
  status,
  onRunAgain,
}: {
  status: string | null | undefined;
  /** Set when another run would use the model. */
  onRunAgain?: () => void;
}) {
  if (!status) return null;
  return (
    <div className="mt-3 space-y-2 text-sm text-muted-foreground">
      {OUTCOMES[status] && <p>{OUTCOMES[status]}</p>}
      {status !== "used" && status !== "skipped" && onRunAgain && (
        <div>
          <button
            type="button"
            onClick={onRunAgain}
            className="rounded-md border border-border px-3 py-1.5 font-medium text-foreground hover:bg-muted"
          >
            Run again with the language model
          </button>
          <p className="mt-1">
            This replaces the design below, including anything you changed.
          </p>
        </div>
      )}
    </div>
  );
}
