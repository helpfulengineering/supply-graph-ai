"use client";

/**
 * Where a visitor goes for an account, and how they get back.
 *
 * Every page that needs an account uses these, so there is one answer to
 * "where does this link lead" and one description of a node's sign-up setting.
 */
import { useEffect } from "react";
import { usePathname, useSearchParams } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import {
  fetchSecurityPolicy,
  registrationIsOpen,
  reportFormOpened,
  type SecurityPolicyPublic,
} from "../../api/ohm/identity";
import type { AccountAction } from "./formRefusal";

type Policy = Pick<
  SecurityPolicyPublic,
  "registration" | "open_registration" | "operator_name"
>;

const ENTRANCES = ["/login", "/register", "/recover", "/setup"];

/**
 * The path to return to, or null when it is not a page on this site.
 *
 * `next` comes from the address bar, so anyone can write one into a link they
 * send. It is resolved the way a browser would resolve it, and the result is
 * checked again: "/..//evil.example" stays on this origin but normalises to a
 * path that a browser then reads as another host.
 */
export function safeReturnPath(raw: string | null | undefined): string | null {
  if (!raw?.startsWith("/")) return null;
  const here = "http://this-site.invalid";
  let url: URL;
  try {
    url = new URL(raw, here);
  } catch {
    return null;
  }
  if (url.origin !== here || url.pathname.startsWith("//")) return null;
  if (ENTRANCES.includes(url.pathname)) return null;
  return url.pathname + url.search + url.hash;
}

export function accountHref(
  page: "/login" | "/register" | "/recover",
  next: string | null,
  invite?: string | null,
): string {
  const params = new URLSearchParams();
  if (invite) params.set("invite", invite);
  if (next) params.set("next", next);
  return params.size ? `${page}?${params}` : page;
}

/**
 * Links to sign-in, sign-up and recovery that return here. On those pages,
 * "here" is wherever the visitor was already headed, so moving between them
 * loses neither that nor an invite.
 */
export function useEntrance() {
  const pathname = usePathname() ?? "/";
  const params = useSearchParams();
  const atEntrance = ENTRANCES.includes(pathname);
  const next = safeReturnPath(
    atEntrance ? params.get("next") : `${pathname}?${params}`,
  );
  const invite = atEntrance ? params.get("invite") : null;
  return {
    atEntrance,
    next,
    signIn: accountHref("/login", next, invite),
    signUp: accountHref("/register", next, invite),
    recover: accountHref("/recover", next),
  };
}

export function useSecurityPolicy(enabled = true) {
  return useQuery({
    queryKey: ["identity", "security-policy"],
    queryFn: fetchSecurityPolicy,
    staleTime: 5 * 60_000,
    retry: false,
    enabled,
  });
}

/**
 * Counts that someone came for a form, once each time `shown` becomes true.
 *
 * Without it, a form nobody manages to send looks the same to the operator as a
 * form nobody opened. The other forms are not counted: that person is in.
 */
export function useCountOpened(form: AccountAction, shown = true) {
  useEffect(() => {
    if (!shown || form === "password_change" || form === "admin_unlock") return;
    reportFormOpened(form);
  }, [form, shown]);
}

export function operatorName(policy: Policy | undefined): string {
  return policy?.operator_name || "the operator of this node";
}

/** Why a stranger cannot sign up here and who to ask, or null when they can. */
export function signupRefusal(policy: Policy | undefined): string | null {
  if (!policy || registrationIsOpen(policy)) return null;
  return policy.registration === "invite"
    ? `New accounts here need an invite link. To get one, contact ${operatorName(policy)}.`
    : `This node is closed to new sign-ups. To ask about joining, contact ${operatorName(policy)}.`;
}
