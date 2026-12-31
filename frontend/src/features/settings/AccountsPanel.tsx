import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  createSetupLink,
  disableAccount,
  listAccounts,
  listSetupLinks,
  revokeSetupLink,
  type AccountSummary,
} from "../../api/ohm/identity";
import { Badge } from "../../components/ui/Badge";
import { FIELD, FIELD_SM, LABEL } from "../../components/ui/field";
import { LoadingSpinner } from "../../components/ui/LoadingSpinner";
import { PanelGuide } from "../../components/ui/PanelGuide";
import { PANEL } from "../../components/ui/surface";
import { SECTION_TITLE } from "../../components/ui/typography";
import { useAuth } from "../../context/AuthContext";
import { utcTime } from "../../lib/site/format";
import { TokenOnce } from "../auth/TokenOnce";
import { reloadList } from "./reloadList";

const BUTTON = `${FIELD_SM} font-medium hover:bg-muted`;

/** Add a person, and send a link to someone who cannot sign in. */
export function AccountsPanel() {
  const queryClient = useQueryClient();
  const { reportAuthFailure } = useAuth();
  const [name, setName] = useState("");
  const [made, setMade] = useState<{
    name: string;
    url: string;
    expires: string;
  }>();
  const accounts = useQuery({
    queryKey: ["identity", "accounts"],
    queryFn: listAccounts,
  });
  const links = useQuery({
    queryKey: ["identity", "setup-links"],
    queryFn: listSetupLinks,
    staleTime: 0, // Not the hour other lists get: someone may just have used one
  });
  const after = {
    onSuccess: () =>
      void Promise.all(
        ["accounts", "setup-links"].map((list) =>
          reloadList(queryClient, list),
        ),
      ),
    onError: reportAuthFailure,
  };

  const link = useMutation({
    ...after,
    mutationFn: async (person: { name: string; id?: string }) => {
      setMade(undefined);
      const answer = await createSetupLink(
        person.id ? { account_id: person.id } : { display_name: person.name },
      );
      setMade({
        name: person.name,
        url: `${window.location.origin}/setup#${answer.token}`,
        expires: utcTime(answer.expires_at),
      });
      if (!person.id) setName("");
    },
  });
  const cancel = useMutation({
    ...after,
    mutationFn: async (accountId: string) => {
      await revokeSetupLink(accountId);
      setMade(undefined);
    },
  });
  const disable = useMutation({ ...after, mutationFn: disableAccount });
  const problem = link.error ?? cancel.error ?? disable.error ?? links.error;
  const waiting = new Map(
    (links.data ?? [])
      .filter((l) => l.status === "waiting")
      .map((l) => [l.account_id, l]),
  );

  function row(account: AccountSummary) {
    const sent = waiting.get(account.id!);
    const called = account.display_name;
    return (
      <li
        key={account.id}
        className="flex flex-wrap items-center justify-between gap-2 py-3"
      >
        <div className="min-w-0">
          <p className="font-medium text-foreground">
            {called}
            {account.username ? ` (${account.username})` : ""}
          </p>
          <p className="break-all text-xs text-muted-foreground">
            {account.kind} · {account.id}
          </p>
          <div className="mt-1 flex flex-wrap gap-1">
            {account.disabled && <Badge variant="red">disabled</Badge>}
            {account.link_kind === "setup" && (
              <Badge variant="yellow">Cannot sign in yet</Badge>
            )}
          </div>
          {sent && (
            <p className="mt-1 text-xs text-muted-foreground">
              Has a link that works until {utcTime(sent.expires_at)}
              {sent.admin && " and makes them an admin"}
            </p>
          )}
        </div>
        {!account.disabled && (
          <div className="flex flex-wrap gap-2">
            {account.link_kind && (
              <button
                type="button"
                className={BUTTON}
                disabled={link.isPending}
                aria-label={`Create ${account.link_kind} link: ${called}`}
                onClick={() => link.mutate({ name: called, id: account.id })}
              >
                Create {account.link_kind} link
              </button>
            )}
            {sent && (
              <button
                type="button"
                className={BUTTON}
                aria-label={`Cancel link: ${called}`}
                onClick={() => cancel.mutate(account.id!)}
              >
                Cancel link
              </button>
            )}
            <button
              type="button"
              className={BUTTON}
              aria-label={`Disable: ${called}`}
              onClick={() => {
                if (window.confirm(`Disable account “${called}”?`)) {
                  disable.mutate(account.id!);
                }
              }}
            >
              Disable
            </button>
          </div>
        )}
      </li>
    );
  }

  return (
    <section aria-labelledby="accounts-heading" className={PANEL}>
      <h2 id="accounts-heading" className={SECTION_TITLE}>
        Accounts
      </h2>
      <PanelGuide
        intro="Add a person and send them the link you get. They choose their own username and password with it, also while sign-ups are closed. For someone who has lost both their password and their recovery code, create a reset link: they keep their account and records."
        docsHref="/docs/guides/manage-people/#add-a-person"
        docsLabel="Adding people and reset links"
      />
      <form
        className="mt-4 space-y-3 border-b border-border pb-4"
        onSubmit={(e) => {
          e.preventDefault();
          if (name.trim()) link.mutate({ name: name.trim() });
        }}
      >
        <label className={LABEL}>
          Display name
          <input
            value={name}
            onChange={(e) => setName(e.target.value)}
            className={`${FIELD} mt-1 block w-full max-w-md`}
            maxLength={200}
            required
          />
        </label>
        <button
          type="submit"
          disabled={link.isPending || !name.trim()}
          className="rounded-md bg-primary px-3 py-1.5 text-sm font-medium text-on-accent disabled:opacity-50"
        >
          Add a person
        </button>
      </form>
      {problem && (
        <p role="alert" className="mt-3 text-sm text-destructive">
          {(problem as Error).message}
        </p>
      )}
      {made && (
        <div className="mt-4">
          <TokenOnce
            token={made.url}
            heading={`Send this link to ${made.name}`}
            description={`Send it only to them: whoever uses it first gets the account. It works once, until ${made.expires}, and is not shown again.`}
            onDismiss={() => setMade(undefined)}
          />
        </div>
      )}
      {accounts.isLoading && <LoadingSpinner message="Loading accounts…" />}
      {accounts.data && (
        <ul className="mt-4 divide-y divide-border">
          {accounts.data.filter((a) => a.kind !== "service").map(row)}
        </ul>
      )}
    </section>
  );
}
