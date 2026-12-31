"use client";

import { useQuery } from "@tanstack/react-query";
import { fetchSignupStats, type SignupDay } from "../../api/ohm/identity";
import { Badge } from "../../components/ui/Badge";
import { ErrorMessage } from "../../components/ui/ErrorMessage";
import { LoadingSpinner } from "../../components/ui/LoadingSpinner";
import { PanelGuide } from "../../components/ui/PanelGuide";
import { PANEL } from "../../components/ui/surface";
import { CARD_TITLE, SECTION_TITLE } from "../../components/ui/typography";
import type { RefusalReason } from "../auth/formRefusal";

/** A reason the node gains is a type error here until it has a name. */
const REASONS: Record<RefusalReason, string> = {
  username_taken: "username taken",
  username_invalid: "username not allowed",
  password_too_short: "password too short",
  password_too_long: "password too long",
  password_is_a_name: "password same as a name",
  password_common: "password too common",
  no_password: "account has no password",
  admin_password_needed: "admin password not entered",
  admin_password_weak: "password too weak for an admin",
  registration_closed: "sign-ups closed",
  invite_required: "no invite",
  invite_unknown: "invite not recognised",
  invite_revoked: "invite revoked",
  invite_expired: "invite expired",
  invite_used_up: "invite used up",
  setup_link_unknown: "setup or reset link not recognised",
  setup_link_expired: "setup or reset link expired",
  setup_link_used: "setup or reset link already used",
  setup_link_revoked: "setup or reset link cancelled",
  wrong_credentials: "wrong username or password",
  recovery_code_unknown: "recovery code not valid",
  recovery_off: "recovery turned off",
  account_disabled: "account disabled",
  https_required: "page not opened over https",
  origin_not_allowed: "sent from another site",
  rate_limited: "too many attempts",
  invalid_request: "form not filled in correctly",
  server_fault: "fault on this node",
};

const ACTIONS = [
  ["sign_up", "Sign-up"],
  ["sign_in", "Sign-in"],
  ["recovery", "Recovery"],
] as const;

type Tally = SignupDay["sign_up"];

/** "username taken 3, invite expired 1", most common first. */
function why(tallies: Tally[]): string {
  const totals = new Map<string, number>();
  for (const { reasons } of tallies)
    for (const [reason, n] of Object.entries(reasons))
      totals.set(reason, (totals.get(reason) ?? 0) + n);
  return [...totals]
    .sort(([, a], [, b]) => b - a)
    .map(([reason, n]) => `${REASONS[reason as RefusalReason] ?? reason} ${n}`)
    .join(", ");
}

function lastSevenDays(days: SignupDay[]): string {
  const from = new Date(Date.now() - 6 * 86_400_000).toISOString().slice(0, 10);
  const signUps = days.filter((d) => d.date >= from).map((d) => d.sign_up);
  const sum = (count: (t: Tally) => number) =>
    signUps.reduce((total, t) => total + count(t), 0);
  const joined = sum((t) => t.succeeded);
  const failed = sum((t) => t.refused + t.failed);

  if (!joined && !failed)
    return "Last 7 days: nobody tried to create an account.";
  return (
    `Last 7 days: ${joined} ${joined === 1 ? "account" : "accounts"} created. ` +
    (failed
      ? `${failed} ${failed === 1 ? "attempt" : "attempts"} did not work: ${why(signUps)}.`
      : "Every attempt worked.")
  );
}

function Day({ day }: { day: SignupDay }) {
  return (
    <li>
      <p className="flex flex-wrap items-center gap-2">
        <span className="font-medium">
          {new Date(day.date).toLocaleDateString(undefined, {
            timeZone: "UTC",
            weekday: "short",
            day: "numeric",
            month: "short",
          })}
        </span>
        {day.nobody_joined && <Badge variant="yellow">Nobody could join</Badge>}
        {day.server_fault && <Badge variant="red">Fault on this node</Badge>}
      </p>
      <ul className="mt-1 space-y-1 text-muted-foreground">
        {ACTIONS.map(([action, label]) => {
          const tally = day[action];
          const failed = tally.refused + tally.failed;
          if (!tally.opened && !tally.succeeded && !failed) return null;
          return (
            <li key={action}>
              {label}: opened {tally.opened}, worked {tally.succeeded}, did not
              work {failed}
              {failed ? ` (${why([tally])})` : ""}
            </li>
          );
        })}
      </ul>
    </li>
  );
}

/** Whether people can get in, and if not, why. Counts only, never who. */
export function SignupStatsPanel() {
  const stats = useQuery({
    queryKey: ["identity", "signup-stats"],
    queryFn: fetchSignupStats,
    staleTime: 0, // Not the hour other lists get: someone is waiting to join
  });
  const flagged = stats.data?.filter((d) => d.nobody_joined || d.server_fault);

  return (
    <section className={PANEL}>
      <h2 className={SECTION_TITLE}>Joining and signing in</h2>
      <PanelGuide
        intro="How often people tried to get in, and what stopped them. These are counts only: they cannot tell you who it was."
        docsHref="/docs/guides/manage-people/#is-anyone-failing-to-join"
        docsLabel="What the numbers mean and what to do"
      />
      {stats.isPending && <LoadingSpinner />}
      {stats.error && (
        <ErrorMessage error={stats.error} retry={() => void stats.refetch()} />
      )}
      {stats.data && (
        <div className="mt-3 space-y-4 text-sm">
          <p>{lastSevenDays(stats.data)}</p>
          {!!flagged?.length && (
            <div>
              <h3 className={CARD_TITLE}>Days to look into</h3>
              <ul className="mt-2 space-y-3">
                {flagged.map((day) => (
                  <Day key={day.date} day={day} />
                ))}
              </ul>
            </div>
          )}
          {stats.data.length > 0 && (
            <details>
              <summary className="flex min-h-11 cursor-pointer items-center underline underline-offset-2">
                Every day, last 30 days
              </summary>
              <p className="text-muted-foreground">
                Days are in UTC. A day with no activity is not listed.
              </p>
              <ul className="mt-2 space-y-3">
                {stats.data.map((day) => (
                  <Day key={day.date} day={day} />
                ))}
              </ul>
            </details>
          )}
        </div>
      )}
    </section>
  );
}
