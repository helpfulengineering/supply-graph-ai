"use client";

import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { KeyRound } from "lucide-react";
import { PageHero } from "../../components/layout/PageHero";
import { LoadingSpinner } from "../../components/ui/LoadingSpinner";
import { EmptyState } from "../../components/ui/EmptyState";
import { PANEL } from "../../components/ui/surface";
import { SECTION_TITLE } from "../../components/ui/typography";
import { RecoverForm } from "./AccountForms";
import {
  operatorName,
  useCountOpened,
  useEntrance,
  useSecurityPolicy,
} from "./entrance";
import { RecoveryKeep } from "./RecoveryKeep";

/**
 * The way back in.
 *
 * There is no email. The recovery code is the way back in: it sets a new
 * password, revokes every key and session, and signs this browser in.
 */
export function RecoverView() {
  const router = useRouter();
  const { next, signIn, signUp } = useEntrance();
  const policy = useSecurityPolicy();
  const [newCode, setNewCode] = useState<string | null>(null);
  const proceed = () => router.push(next ?? "/account");
  const off = policy.data?.open_registration === false;
  useCountOpened("recovery", off);

  if (newCode) {
    return (
      <>
        <PageHero title="Your new password is set" />
        <RecoveryKeep code={newCode} replacement onContinue={proceed} />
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

  if (off) {
    return (
      <>
        <PageHero title="Set a new password" />
        <EmptyState
          icon={KeyRound}
          heading="Recovery codes are turned off on this node"
          body={`To get back in, contact ${operatorName(policy.data)}.`}
        />
      </>
    );
  }

  return (
    <>
      <PageHero title="Set a new password" />
      <section className={PANEL}>
        <h2 className={SECTION_TITLE}>Use your recovery code</h2>
        <p className="mt-1 text-sm text-muted-foreground">
          You keep the same account and everything in it. This signs you in
          here, signs you out everywhere else, and turns off any keys you made
          for scripts.
        </p>
        <RecoverForm
          onDone={({ recovery_code }) =>
            recovery_code ? setNewCode(recovery_code) : proceed()
          }
        />
        <p className="mt-4 text-sm text-muted-foreground">
          Remembered it?{" "}
          <Link href={signIn} className="underline">
            Sign in
          </Link>
        </p>
      </section>
      <section className={`${PANEL} mt-4`}>
        <h2 className={SECTION_TITLE}>No recovery code?</h2>
        <p className="mt-1 text-sm text-muted-foreground">
          Without the password or the code, there is no way back into that
          account. You can{" "}
          <Link href={signUp} className="underline">
            create a new account
          </Link>
          , but the designs and facilities you added stay with the old one, and
          you cannot edit them from the new one.
        </p>
      </section>
    </>
  );
}
