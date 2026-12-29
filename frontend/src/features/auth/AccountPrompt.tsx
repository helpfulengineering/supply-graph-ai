"use client";

import Link from "next/link";
import type { ReactNode } from "react";
import { PANEL_WARNING } from "../../components/ui/surface";
import { useAuth } from "../../context/AuthContext";
import {
  operatorName,
  signupRefusal,
  useEntrance,
  useSecurityPolicy,
} from "./entrance";

/**
 * "You need an account to …", said before the work starts.
 *
 * Renders nothing for someone who may write, so a page can always include it.
 * The three people it speaks to need different things: a visitor needs an
 * account, someone whose session ended needs to sign in again, and someone
 * signed in without permission needs a person, not a link.
 */
export function AccountPrompt({
  action,
  className = `${PANEL_WARNING} text-sm text-warning-ink`,
  children,
}: {
  /** Completes "You need an account to …". */
  action: string;
  className?: string;
  /** What they can still do without one. */
  children?: ReactNode;
}) {
  const { hasWrite, isLoading, signedIn, user, sessionEnded } = useAuth();
  const { signIn, signUp } = useEntrance();
  const show = !hasWrite && !isLoading;
  const policy = useSecurityPolicy(show).data;
  if (!show) return null;

  const link = "font-medium underline";
  let message: ReactNode;
  if (signedIn && user) {
    message = `You are signed in as ${user.name}, but you do not have permission to ${action}. To ask for it, contact ${operatorName(policy)}.`;
  } else if (signedIn) {
    message =
      "This node could not check your account. Reload the page to retry.";
  } else if (sessionEnded) {
    message = (
      <>
        Your session has ended.{" "}
        <Link href={signIn} className={link}>
          Sign in again
        </Link>{" "}
        to {action}.
      </>
    );
  } else {
    const refusal = signupRefusal(policy);
    message = (
      <>
        You need an account to {action}. {refusal && `${refusal} `}
        {refusal ? (
          "Already have an account? "
        ) : (
          <>
            <Link href={signUp} className={link}>
              Create account
            </Link>{" "}
            or{" "}
          </>
        )}
        <Link href={signIn} className={link}>
          Sign in
        </Link>
        {!refusal && ", and you will come straight back here"}.
      </>
    );
  }

  return (
    <p className={className}>
      {message}
      {children && <> {children}</>}
    </p>
  );
}
