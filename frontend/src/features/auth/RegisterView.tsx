"use client";

import { useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { UserPlus } from "lucide-react";
import { PageHero } from "../../components/layout/PageHero";
import { LoadingSpinner } from "../../components/ui/LoadingSpinner";
import { EmptyState } from "../../components/ui/EmptyState";
import { PANEL } from "../../components/ui/surface";
import { SECTION_TITLE } from "../../components/ui/typography";
import { useAuth } from "../../context/AuthContext";
import { SignUpForm } from "./AccountForms";
import {
  operatorName,
  signupRefusal,
  useCountOpened,
  useEntrance,
  useSecurityPolicy,
} from "./entrance";
import { RecoveryKeep } from "./RecoveryKeep";

const FIRST_STEPS = [
  { href: "/okh/new", label: "Add a design" },
  { href: "/facilities/new", label: "List a facility" },
  { href: "/okh", label: "Browse designs" },
];

/**
 * Self-service registration.
 *
 * A node operator should not be the only way to become someone on a node —
 * that is what would make one node structurally special rather than merely
 * well-known. A visitor chooses a username and a password and is signed in
 * by the cookie the response sets. The recovery code shown afterwards is the
 * one thing to keep.
 */
export function RegisterView() {
  const { user } = useAuth();
  const router = useRouter();
  const { next, signIn } = useEntrance();
  const inviteToken = useSearchParams().get("invite") ?? "";
  const policy = useSecurityPolicy();
  const [recoveryCode, setRecoveryCode] = useState<string | null>(null);
  const [finished, setFinished] = useState(false);

  // A node that does not accept registrations shows no registration form —
  // not a form that fails on submit.
  const invite = policy.data?.registration === "invite";
  const refusal = invite && inviteToken ? null : signupRefusal(policy.data);
  useCountOpened("sign_up", refusal !== null);

  function proceed() {
    // Someone who came from the home page was not on their way anywhere.
    if (next && !/^\/([?#]|$)/.test(next)) router.push(next);
    else setFinished(true);
  }

  if (finished) {
    return (
      <>
        <PageHero title="Your account is ready" />
        <section className={PANEL}>
          <h2 className={SECTION_TITLE}>What would you like to do first?</h2>
          <ul className="mt-3 space-y-2 text-sm">
            {FIRST_STEPS.map(({ href, label }) => (
              <li key={href}>
                <Link href={href} className="underline">
                  {label}
                </Link>
              </li>
            ))}
          </ul>
          <p className="mt-4 text-sm text-muted-foreground">
            What you add starts private. Only you can see it until you share it.
          </p>
        </section>
      </>
    );
  }

  if (recoveryCode) {
    return (
      <>
        <PageHero title="Your account is ready" />
        <RecoveryKeep code={recoveryCode} onContinue={proceed} />
      </>
    );
  }

  // Not `isPending`: that turns true again when the form asks after a failure,
  // which removed the form, which asked again when it came back, without end.
  if (!policy.isFetched) {
    return (
      <div className="flex justify-center py-16">
        <LoadingSpinner />
      </div>
    );
  }

  if (refusal) {
    return (
      <>
        <PageHero title="Create an account" />
        <EmptyState
          icon={UserPlus}
          heading={invite ? "An invite is required" : "Sign-ups are closed"}
          body={refusal}
          action={
            <Link href={signIn} className="text-sm underline">
              Sign in
            </Link>
          }
        />
      </>
    );
  }

  return (
    <>
      <PageHero title="Create an account" />
      <section className={PANEL}>
        <h2 className={SECTION_TITLE}>Choose how you will sign in</h2>
        <p className="mt-1 text-sm text-muted-foreground">
          This account works only on{" "}
          <span>{policy.data?.node_name || "this node"}</span>, run by{" "}
          <span>{operatorName(policy.data)}</span>. Other nodes need their own
          account. You are not asked for an email address.
        </p>
        {user && (
          <p className="mt-2 text-sm text-muted-foreground">
            You are already signed in as {user.name}. Creating another account
            signs you in to that one instead.
          </p>
        )}
        <SignUpForm
          invite={inviteToken}
          onDone={({ recovery_code }) =>
            recovery_code ? setRecoveryCode(recovery_code) : proceed()
          }
        />
        <p className="mt-4 text-sm text-muted-foreground">
          Already have an account?{" "}
          <Link href={signIn} className="underline">
            Sign in
          </Link>
        </p>
      </section>
    </>
  );
}
