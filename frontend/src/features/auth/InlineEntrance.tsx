"use client";

import { useState, type FormEvent } from "react";
import { createPortal } from "react-dom";
import { FIELD, LABEL } from "../../components/ui/field";
import { PANEL } from "../../components/ui/surface";
import { SECTION_TITLE } from "../../components/ui/typography";
import { useAuth } from "../../context/AuthContext";
import { ApiError } from "../../api/ohm/client";
import { loginPerson, registerPerson } from "../../api/ohm/identity";
import { signupRefusal, useSecurityPolicy } from "./entrance";

export type Entrance = "signup" | "signin";

/**
 * Sign-up and sign-in that stay on the page that opened them (#572).
 *
 * Leaving for /register threw away an in-progress generation: the edited
 * result and the repository address. This signs the person in where they
 * are, and names the node and who runs it, because that is whose node the
 * account is on.
 */
export function InlineEntrance({
  start,
  onClose,
}: {
  start: Entrance;
  onClose: () => void;
}) {
  const { noteSession } = useAuth();
  const [signingUp, setSigningUp] = useState(start === "signup");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [recoveryCode, setRecoveryCode] = useState<string | null>(null);

  const policy = useSecurityPolicy().data;
  const nodeName = policy?.node_name || "this node";
  const operatorName = policy?.operator_name || "its operator";
  const refusal = signingUp ? signupRefusal(policy) : null;
  const incomplete =
    !username.trim() || !password || (signingUp && !displayName.trim());

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    if (incomplete) return;
    setSubmitting(true);
    setError(null);
    try {
      let code: string | null | undefined;
      if (signingUp) {
        const account = await registerPerson({
          username: username.trim(),
          password,
          display_name: displayName.trim(),
        });
        code = account.recovery_code;
      } else {
        await loginPerson(username.trim(), password);
      }
      await noteSession();
      if (code) setRecoveryCode(code);
      else onClose();
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.message
          : "This node could not be reached. Try again.",
      );
    } finally {
      setSubmitting(false);
    }
  }

  return createPortal(
    <div className="fixed inset-0" style={{ zIndex: "var(--z-overlay)" }}>
      <div
        className="absolute inset-0 bg-black/50"
        onClick={recoveryCode ? undefined : onClose}
        aria-hidden="true"
      />
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="inline-signup-title"
        className={`${PANEL} absolute left-1/2 top-1/2 w-[min(30rem,calc(100vw-2rem))] -translate-x-1/2 -translate-y-1/2 p-5`}
      >
        <h2 id="inline-signup-title" className={SECTION_TITLE}>
          {signingUp
            ? `Create an account on ${nodeName}`
            : `Sign in to ${nodeName}`}
        </h2>
        <p className="mt-1 text-sm text-muted-foreground">
          Run by {operatorName}.
          {signingUp &&
            " A username, a password and a display name. Nothing else is asked for."}
        </p>
        {refusal ? (
          <p className="mt-4 text-sm">{refusal}</p>
        ) : recoveryCode ? (
          <div className="mt-4 space-y-3">
            <p className="text-sm">
              Recovery code: <span className="font-mono">{recoveryCode}</span>
            </p>
            <p className="text-sm text-muted-foreground">
              Save this somewhere other than this browser. It is the way back in
              if you forget the password.
            </p>
            <button
              type="button"
              onClick={onClose}
              className="rounded-md bg-primary px-3 py-1.5 text-sm font-medium text-on-accent"
            >
              Continue
            </button>
          </div>
        ) : (
          <form onSubmit={onSubmit} className="mt-4 space-y-3">
            <label className={LABEL}>
              Username
              <input
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                autoComplete="username"
                required
                className={`${FIELD} mt-1 w-full`}
              />
            </label>
            <label className={LABEL}>
              Password
              <input
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                autoComplete={signingUp ? "new-password" : "current-password"}
                required
                className={`${FIELD} mt-1 w-full`}
              />
            </label>
            {signingUp && (
              <label className={LABEL}>
                Display name
                <input
                  value={displayName}
                  onChange={(e) => setDisplayName(e.target.value)}
                  autoComplete="name"
                  required
                  className={`${FIELD} mt-1 w-full`}
                />
              </label>
            )}
            {error && (
              <p role="alert" className="text-sm text-destructive">
                {error}
              </p>
            )}
            <button
              type="submit"
              disabled={submitting || incomplete}
              className="rounded-md bg-primary px-3 py-1.5 text-sm font-medium text-on-accent disabled:opacity-50"
            >
              {signingUp
                ? submitting
                  ? "Creating account…"
                  : "Create account"
                : submitting
                  ? "Signing in…"
                  : "Sign in"}
            </button>
          </form>
        )}
        {!recoveryCode && (
          <p className="mt-4 text-sm text-muted-foreground">
            {signingUp ? "Already have an account? " : "No account yet? "}
            <button
              type="button"
              onClick={() => {
                setSigningUp(!signingUp);
                setError(null);
              }}
              className="underline"
            >
              {signingUp ? "Sign in instead" : "Create one"}
            </button>
          </p>
        )}
      </div>
    </div>,
    document.body,
  );
}
