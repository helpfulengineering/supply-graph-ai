"use client";

import { useState, useSyncExternalStore } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { Link2Off } from "lucide-react";
import { PageHero } from "../../components/layout/PageHero";
import { EmptyState } from "../../components/ui/EmptyState";
import { FIELD_SM } from "../../components/ui/field";
import { LoadingSpinner } from "../../components/ui/LoadingSpinner";
import { PANEL } from "../../components/ui/surface";
import { SECTION_TITLE } from "../../components/ui/typography";
import { useAuth } from "../../context/AuthContext";
import { ApiError } from "../../api/ohm/client";
import { checkSetupLink } from "../../api/ohm/identity";
import { SetupForm } from "./AccountForms";
import { operatorName, useSecurityPolicy } from "./entrance";
import { FirstSteps } from "./FirstSteps";
import { formRefusal } from "./formRefusal";
import { RecoveryKeep } from "./RecoveryKeep";

function onHashChange(changed: () => void) {
  window.addEventListener("hashchange", changed);
  return () => window.removeEventListener("hashchange", changed);
}

/**
 * Where a link from an admin leads: choose how to sign in, once.
 *
 * The secret is after the `#`, which browsers keep to themselves, so it is not in
 * any request log. It is sent to the node in a request body instead.
 */
export function SetupView() {
  const router = useRouter();
  const { user } = useAuth();
  const policy = useSecurityPolicy().data;
  const token = useSyncExternalStore(
    onHashChange,
    () => window.location.hash.slice(1),
    () => null,
  );
  const link = useQuery({
    // Under "identity" so that it is never written to localStorage.
    queryKey: ["identity", "setup-link", token],
    queryFn: () => checkSetupLink(token!),
    enabled: Boolean(token),
    // Asked once. What the form goes on to say is newer than this answer.
    staleTime: Infinity,
    gcTime: 0,
    retry: false,
  });
  const [done, setDone] = useState<{
    code: string;
    isNew: boolean;
    admin: boolean;
  }>();
  const [finished, setFinished] = useState(false);

  if (finished) return <FirstSteps admin={done?.admin} />;

  if (done) {
    return (
      <>
        <PageHero
          title={
            done.isNew ? "Your account is ready" : "Your new password is set"
          }
        />
        <RecoveryKeep
          code={done.code}
          replacement={!done.isNew}
          onContinue={() =>
            done.isNew ? setFinished(true) : router.push("/account")
          }
        />
      </>
    );
  }

  if (token === null || link.isLoading) {
    return (
      <div className="flex justify-center py-16">
        <LoadingSpinner />
      </div>
    );
  }

  if (!link.data) {
    // A fault or a full minute says nothing about the link.
    const refused =
      !token ||
      (link.error instanceof ApiError &&
        link.error.status < 500 &&
        link.error.status !== 429);
    const why = token
      ? formRefusal("sign_up", link.error, operatorName(policy)).form
      : `Part of the link is missing. Copy all of it, or ask ${operatorName(policy)} for a new one.`;
    return (
      <>
        <PageHero title="Set up your sign-in" />
        <EmptyState
          icon={Link2Off}
          heading={
            refused ? "This link does not work" : "The link was not checked"
          }
          body={why}
          action={
            <div className="flex flex-wrap items-center gap-4">
              {!refused && (
                <button
                  type="button"
                  className={FIELD_SM}
                  onClick={() => void link.refetch()}
                >
                  Try again
                </button>
              )}
              <Link href="/login" className="text-sm underline">
                Sign in
              </Link>
            </div>
          }
        />
      </>
    );
  }

  const isNew = link.data.kind === "setup";
  return (
    <>
      <PageHero title={isNew ? "Set up your account" : "Set a new password"} />
      <section className={PANEL}>
        <h2 className={SECTION_TITLE}>
          {isNew
            ? "Choose how you will sign in"
            : `Your username is ${link.data.username}`}
        </h2>
        <p className="mt-1 text-sm text-muted-foreground">
          {isNew && link.data.admin
            ? "This makes you the admin of this node. You use the same account every day, and enter your password again to change the node. You are not asked for an email address."
            : isNew
              ? `This account works only on ${policy?.node_name || "this node"}, run by ${operatorName(policy)}. You are not asked for an email address.`
              : "You keep the same account and everything in it. This signs you in here, signs you out everywhere else, and turns off any keys you made for scripts."}
        </p>
        {user && (
          <p className="mt-2 text-sm text-muted-foreground">
            You are signed in as {user.name} now. This signs you in to the
            account the link is for instead.
          </p>
        )}
        <SetupForm
          key={token}
          token={token}
          link={link.data}
          onDone={({ recovery_code }) => {
            // Spent, and not something to leave in the address bar.
            window.history.replaceState(null, "", "/setup");
            setDone({
              code: recovery_code ?? "",
              isNew,
              admin: link.data.admin,
            });
          }}
        />
      </section>
    </>
  );
}
