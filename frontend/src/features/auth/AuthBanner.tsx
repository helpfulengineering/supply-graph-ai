"use client";

import Link from "next/link";
import { useAuth } from "../../context/AuthContext";
import { signupRefusal, useEntrance, useSecurityPolicy } from "./entrance";
import { SignInAgain } from "./SignInAgain";

/**
 * Banner for 401/403 failures.
 *
 * Signing in or signing up answers a visitor's 401, so both are offered when
 * nobody is signed in. Neither fixes a signed-in visitor's 403, so they get
 * the message alone. On the sign-in and sign-up pages the form is the answer.
 */
export function AuthBanner() {
  const { authFailure, clearAuthFailure, signedIn, sessionEnded } = useAuth();
  const { atEntrance, signIn, signUp } = useEntrance();
  const offer = Boolean(authFailure) && !signedIn && !atEntrance;
  const policy = useSecurityPolicy(offer);

  if (!authFailure) return null;

  return (
    <div
      role="alert"
      className="border-b border-warning/30 bg-warning/10 px-6 py-3 text-sm text-warning"
    >
      <div className="mx-auto flex max-w-7xl items-start justify-between gap-4">
        <p>
          {authFailure} {offer && sessionEnded && <SignInAgain />}
          {offer && !sessionEnded && (
            <>
              <Link href={signIn} className="font-medium underline">
                Sign in
              </Link>
              {policy.data && !signupRefusal(policy.data) && (
                <>
                  {" or "}
                  <Link href={signUp} className="font-medium underline">
                    create an account
                  </Link>
                </>
              )}
            </>
          )}
        </p>
        <button
          type="button"
          onClick={clearAuthFailure}
          className="shrink-0 text-warning underline"
          aria-label="Dismiss authentication message"
        >
          Dismiss
        </button>
      </div>
    </div>
  );
}
