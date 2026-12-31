"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { askForAdminPassword } from "../../api/ohm/client";
import {
  listAccounts,
  listMembers,
  setAdmin,
  type AccountSummary,
} from "../../api/ohm/identity";
import { Badge } from "../../components/ui/Badge";
import { LoadingSpinner } from "../../components/ui/LoadingSpinner";
import { PanelGuide } from "../../components/ui/PanelGuide";
import { FIELD_SM } from "../../components/ui/field";
import { PANEL } from "../../components/ui/surface";
import { CARD_TITLE, SECTION_TITLE } from "../../components/ui/typography";
import { useAuth } from "../../context/AuthContext";
import { humanizeProcessId } from "../network/deriveFilterOptions";

const BUTTON = `${FIELD_SM} font-medium hover:bg-muted`;

/** Make a member an admin, or stop them being one, after saying what it means. */
function AdminRole({
  account,
  name,
}: {
  account: AccountSummary;
  name: string;
}) {
  const queryClient = useQueryClient();
  const [confirming, setConfirming] = useState(false);
  const change = useMutation({
    mutationFn: () => setAdmin(account.id!, !account.admin),
    onSuccess: async () => {
      // It may be their own role that changed, so who they are is asked again too.
      await queryClient.invalidateQueries({ queryKey: ["identity"] });
      setConfirming(false);
    },
  });
  const verb = account.admin ? "Remove admin" : "Make admin";

  if (!confirming) {
    return (
      <button
        type="button"
        aria-label={`${verb}: ${name}`}
        onClick={() => {
          change.reset();
          setConfirming(true);
        }}
        className={BUTTON}
      >
        {verb}
      </button>
    );
  }
  return (
    <div
      role="group"
      aria-label={`${verb}: ${name}`}
      className="w-full space-y-2 rounded-lg border border-border p-3"
    >
      <p>
        {account.admin
          ? `${name} will no longer be able to change this node, and their admin keys stop working. Their account and records stay.`
          : `${name} will be able to change everything on this node, including who else is an admin. They enter their password to do it.`}
      </p>
      {change.isError && (
        <p role="alert" className="text-destructive">
          {change.error.message}
        </p>
      )}
      <div className="flex gap-2">
        <button
          type="button"
          autoFocus
          disabled={change.isPending}
          onClick={() => change.mutate()}
          className={BUTTON}
        >
          {change.isPending ? "Saving…" : verb}
        </button>
        <button
          type="button"
          onClick={() => setConfirming(false)}
          className={BUTTON}
        >
          Cancel
        </button>
      </div>
    </div>
  );
}

export function MembersPanel() {
  const { isAdmin, adminLocked } = useAuth();
  const members = useQuery({
    queryKey: ["identity", "members"],
    queryFn: listMembers,
    staleTime: 0, // Not the hour other lists get: someone is waiting to join
  });
  // A coordinator sees the members, and not which of them are admins.
  const accounts = useQuery({
    queryKey: ["identity", "accounts"],
    queryFn: listAccounts,
    enabled: isAdmin && !adminLocked,
    staleTime: 0,
  });

  if (members.isPending) {
    return (
      <div className="flex justify-center py-16">
        <LoadingSpinner />
      </div>
    );
  }

  const seen = isAdmin ? (accounts.data ?? []) : [];
  const byUsername = new Map(seen.map((a) => [a.username, a]));
  const lostAdmin = seen.filter((a) => a.lost_admin_did);

  return (
    <section className={PANEL}>
      <h2 className={SECTION_TITLE}>Members</h2>
      <PanelGuide
        intro="People on this node and the facilities they authored. Names and processes are listed; street addresses are not."
        docsHref="/docs/guides/manage-people/#coordinator-reach"
        docsLabel="Coordinator reach"
      />
      {adminLocked && !accounts.data && (
        <button
          type="button"
          onClick={() => void askForAdminPassword()}
          className={`${BUTTON} mt-3`}
        >
          Manage admins
        </button>
      )}
      {accounts.isError && (
        <p role="alert" className="mt-3 text-sm text-destructive">
          Could not load who is an admin. {accounts.error.message}
        </p>
      )}
      {lostAdmin.length > 0 && (
        <section
          aria-labelledby="lost-admin-heading"
          className="mt-3 space-y-3 rounded-lg border border-border p-3 text-sm"
        >
          <h3 id="lost-admin-heading" className={CARD_TITLE}>
            No longer admins
          </h3>
          <p>
            These people had admin access through a grant. Grants no longer give
            it. Choose Make admin for anyone who should still have it. To take a
            name off this list, revoke their grant under Settings → Grants with
            the identifier shown.
          </p>
          <ul className="space-y-3">
            {lostAdmin.map((account) => (
              <li
                key={account.id}
                className="flex flex-wrap items-center justify-between gap-2"
              >
                <div className="min-w-0">
                  <p>
                    {account.display_name}
                    {account.username ? ` (${account.username})` : ""}
                  </p>
                  <p className="break-all font-mono text-xs text-muted-foreground">
                    {account.lost_admin_did}
                  </p>
                </div>
                <AdminRole account={account} name={account.display_name} />
              </li>
            ))}
          </ul>
        </section>
      )}
      <ul className="mt-3 space-y-3 text-sm">
        {(members.data ?? []).map((row) => {
          const account = row.username
            ? byUsername.get(row.username)
            : undefined;
          return (
            <li key={row.username ?? row.display_name}>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p>
                  {row.display_name}
                  {row.username ? ` (${row.username})` : ""}{" "}
                  {account?.admin && <Badge variant="indigo">Admin</Badge>}
                </p>
                {account && (
                  <AdminRole account={account} name={row.display_name} />
                )}
              </div>
              <ul className="mt-1 space-y-1 text-muted-foreground">
                {row.facilities.map((facility) => (
                  <li key={facility.name}>
                    {facility.name}
                    {facility.processes.length
                      ? ` — ${facility.processes.map(humanizeProcessId).join(", ")}`
                      : ""}{" "}
                    <span>{facility.visibility}</span>
                  </li>
                ))}
              </ul>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
