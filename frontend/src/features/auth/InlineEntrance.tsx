"use client";

import { useRef, useState } from "react";
import { createPortal } from "react-dom";
import { PANEL } from "../../components/ui/surface";
import { SECTION_TITLE } from "../../components/ui/typography";
import { useDialogFocus } from "../../lib/useDialogFocus";
import { SignInForm, SignUpForm } from "./AccountForms";
import {
  operatorName,
  signupRefusal,
  useCountOpened,
  useSecurityPolicy,
} from "./entrance";
import { RecoveryKeep } from "./RecoveryKeep";

export type Entrance = "signup" | "signin";

/**
 * Sign-up and sign-in that stay on the page that opened them (#572).
 *
 * Leaving for /register or /login throws away work in progress: a generated
 * design, or a form half filled in when the session ended. This signs the
 * person in where they are, and names the node, because that is whose node the
 * account is on.
 */
export function InlineEntrance({
  start,
  signInOnly = false,
  onClose,
}: {
  start: Entrance;
  /** Set where signing in unmounts this box, which would lose a new code. */
  signInOnly?: boolean;
  onClose: () => void;
}) {
  const panel = useRef<HTMLDivElement>(null);
  const [signingUp, setSigningUp] = useState(start === "signup");
  const [recoveryCode, setRecoveryCode] = useState<string | null>(null);
  const policy = useSecurityPolicy().data;
  const nodeName = policy?.node_name || "this node";
  const refusal = signingUp ? signupRefusal(policy) : null;
  useCountOpened("sign_up", refusal !== null);

  // The code is shown once, so only Continue closes the box while it is up.
  const dismiss = () => {
    if (!recoveryCode) onClose();
  };
  useDialogFocus(panel, { active: true, onClose: dismiss });

  let title = `Sign in to ${nodeName}`;
  if (recoveryCode) title = "Your account is ready";
  else if (signingUp) title = `Create an account on ${nodeName}`;

  return createPortal(
    <div className="fixed inset-0" style={{ zIndex: "var(--z-overlay)" }}>
      <div
        className="absolute inset-0 bg-black/50"
        onClick={dismiss}
        aria-hidden="true"
      />
      <div
        ref={panel}
        role="dialog"
        aria-modal="true"
        aria-labelledby="inline-entrance-title"
        className={`${PANEL} absolute left-1/2 top-1/2 max-h-[calc(100dvh-2rem)] w-[min(30rem,calc(100vw-2rem))] -translate-x-1/2 -translate-y-1/2 overflow-y-auto p-5`}
      >
        <h2 id="inline-entrance-title" className={SECTION_TITLE}>
          {title}
        </h2>
        {recoveryCode ? (
          <div className="mt-4">
            <RecoveryKeep code={recoveryCode} onContinue={onClose} />
          </div>
        ) : (
          <>
            {refusal ? (
              <p className="mt-4 text-sm">{refusal}</p>
            ) : signingUp ? (
              <>
                <p className="mt-1 text-sm text-muted-foreground">
                  It works only on this node, run by {operatorName(policy)}.
                </p>
                <SignUpForm
                  onDone={({ recovery_code }) =>
                    recovery_code ? setRecoveryCode(recovery_code) : onClose()
                  }
                />
              </>
            ) : (
              <SignInForm onDone={onClose} recoverInNewTab />
            )}
            <div className="mt-4 flex flex-wrap items-center justify-between gap-3 text-sm text-muted-foreground">
              {!signInOnly && (
                <p>
                  {signingUp ? "Already have an account? " : "No account yet? "}
                  <button
                    type="button"
                    onClick={() => setSigningUp(!signingUp)}
                    className="underline"
                  >
                    {signingUp ? "Sign in instead" : "Create one"}
                  </button>
                </p>
              )}
              <button type="button" onClick={onClose} className="underline">
                Cancel
              </button>
            </div>
          </>
        )}
      </div>
    </div>,
    document.body,
  );
}
