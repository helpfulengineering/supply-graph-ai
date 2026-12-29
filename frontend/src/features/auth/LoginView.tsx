"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { PageHero } from "../../components/layout/PageHero";
import { PANEL } from "../../components/ui/surface";
import { SECTION_TITLE } from "../../components/ui/typography";
import { useAuth } from "../../context/AuthContext";
import { SignInForm } from "./AccountForms";
import { useEntrance, useSecurityPolicy } from "./entrance";

/**
 * Username and password. The session arrives as a cookie the page cannot read.
 */
export function LoginView() {
  const { signedIn, user } = useAuth();
  const router = useRouter();
  const { next, signUp } = useEntrance();
  const nodeName = useSecurityPolicy().data?.node_name || "this node";
  const [done, setDone] = useState(false);
  const [insecure, setInsecure] = useState(false);

  useEffect(() => {
    setInsecure(window.location.protocol === "http:");
  }, []);

  return (
    <>
      <PageHero title="Sign in" />
      {done || (signedIn && user) ? (
        <section className={PANEL}>
          <h2 className={SECTION_TITLE}>You are signed in</h2>
          <p className="mt-3 text-sm text-muted-foreground">
            <Link href={next ?? "/account"} className="underline">
              {next ? "Continue" : "Your records"}
            </Link>
          </p>
        </section>
      ) : (
        <section className={PANEL}>
          <h2 className={SECTION_TITLE}>Sign in to {nodeName}</h2>
          <p className="mt-1 text-sm text-muted-foreground">
            Use the username and password you chose on this node. An account
            from another node does not work here.
          </p>
          {insecure && (
            <p className="mt-2 text-sm text-warning">
              This page is not using HTTPS. A password sent here can be read on
              the network.
            </p>
          )}
          <SignInForm
            onDone={() => {
              setDone(true);
              if (next) router.replace(next);
            }}
          />
          <p className="mt-4 text-sm text-muted-foreground">
            No account yet?{" "}
            <Link href={signUp} className="underline">
              Create account
            </Link>
          </p>
          <p className="mt-2 text-sm text-muted-foreground">
            <Link href="/settings/session" className="underline">
              Use an admin or script key
            </Link>
          </p>
        </section>
      )}
    </>
  );
}
