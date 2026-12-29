"use client";

import { signupRefusal, useSecurityPolicy } from "../auth/entrance";
import { PANEL_DANGER } from "../../components/ui/surface";
import { cn } from "@/lib/utils";

/**
 * Shown when a node refuses anonymous LLM generation (#565).
 *
 * The API's 401 tells a developer to pass a Bearer token; a first-time visitor
 * needs to hear that an account is the answer, where to get one, and that they
 * can still generate without the model meanwhile (#561). Both ways in open on
 * this page, so the repository address they typed is still there afterwards.
 * Signing up is offered only when this node accepts it, as `AuthBanner` does.
 *
 * A node open to everyone refuses for one reason only: visitors have used up
 * the day's runs.
 */
export function LlmAccountNotice({
  limitReached,
  onContinueWithoutLlm,
  onSignUp,
  onSignIn,
}: {
  limitReached: boolean;
  onContinueWithoutLlm: () => void;
  onSignUp: () => void;
  onSignIn: () => void;
}) {
  const policy = useSecurityPolicy().data;
  const canSignUp = policy && !signupRefusal(policy);

  return (
    <div role="alert" className={cn(PANEL_DANGER, "space-y-3 text-sm")}>
      <p className="text-foreground">
        {limitReached
          ? "This node does not have enough language model runs left today for visitors who are not signed in."
          : "Generating with the language model needs an account on this node."}{" "}
        {canSignUp && (
          <>
            <button
              type="button"
              onClick={onSignUp}
              className="font-medium underline"
            >
              Create account
            </button>
            {" or "}
          </>
        )}
        <button
          type="button"
          onClick={onSignIn}
          className="font-medium underline"
        >
          Sign in
        </button>
        , then generate again.
      </p>
      <button
        type="button"
        onClick={onContinueWithoutLlm}
        className="rounded-md border border-border px-3 py-1.5 font-medium hover:bg-muted"
      >
        Generate without the language model
      </button>
    </div>
  );
}
