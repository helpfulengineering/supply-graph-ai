import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { listApiKeys, revokeApiKey } from "../../api/ohm/identity";
import { Badge } from "../../components/ui/Badge";
import { FIELD_SM } from "../../components/ui/field";
import { PanelGuide } from "../../components/ui/PanelGuide";
import { PANEL } from "../../components/ui/surface";
import { SECTION_TITLE } from "../../components/ui/typography";
import { useAuth } from "../../context/AuthContext";
import { keyExpiry } from "../auth/keyExpiry";
import { AccountsPanel } from "./AccountsPanel";
import { ScriptsPanel } from "./ScriptsPanel";

/** Owns keys that were made for no account in particular. */
const ROOT_ACCOUNT_ID = "00000000-0000-0000-0000-000000000001";

/** Working keys that belong to a person, an organisation or the node itself. */
function OlderKeys() {
  const queryClient = useQueryClient();
  const { reportAuthFailure } = useAuth();
  const keys = useQuery({
    queryKey: ["identity", "keys"],
    queryFn: () => listApiKeys(),
  });
  const revoke = useMutation({
    mutationFn: revokeApiKey,
    onSuccess: () =>
      queryClient.invalidateQueries({ queryKey: ["identity", "keys"] }),
    onError: reportAuthFailure,
  });
  const problem = keys.error ?? revoke.error;
  const older = (keys.data ?? []).filter(
    (k) => !k.revoked && k.owner?.kind !== "service",
  );
  if (!problem && older.length === 0) return null;

  return (
    <section aria-labelledby="older-keys-heading" className={PANEL}>
      <h2 id="older-keys-heading" className={SECTION_TITLE}>
        Older keys
      </h2>
      <PanelGuide intro="Keys that act as the account that owns them. They keep working. If a script uses one, add it under Scripts, give it the new key, then revoke this one. Records it already made stay with the old owner. People also make keys for themselves, and those are listed here too." />
      {Boolean(problem) && (
        <p role="alert" className="mt-3 text-sm text-destructive">
          {(problem as Error).message}
        </p>
      )}
      <ul className="mt-4 divide-y divide-border">
        {older.map((k) => {
          const note = keyExpiry(k.expires_at, 14);
          return (
            <li
              key={k.key_id}
              className="flex flex-wrap items-center justify-between gap-2 py-3"
            >
              <div className="min-w-0">
                <p className="break-words font-medium text-foreground">
                  {k.name}
                </p>
                <p className="break-all text-xs text-muted-foreground">
                  Belongs to{" "}
                  {k.owner?.name ??
                    (k.owner?.id === ROOT_ACCOUNT_ID
                      ? "the node itself"
                      : k.owner?.id)}{" "}
                  · {k.key_id}
                </p>
                <div className="mt-1 flex flex-wrap gap-1">
                  {k.permissions.map((p) => (
                    <Badge key={p} variant="blue">
                      {p}
                    </Badge>
                  ))}
                  {note && <Badge variant="yellow">{note}</Badge>}
                </div>
              </div>
              <button
                type="button"
                className={`${FIELD_SM} border-destructive text-destructive hover:bg-destructive/10`}
                aria-label={`Revoke: ${k.name}`}
                onClick={() => {
                  if (window.confirm(`Revoke key “${k.name}”?`)) {
                    revoke.mutate(k.key_id);
                  }
                }}
              >
                Revoke
              </button>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

export function KeysAccountsPanel() {
  return (
    <div className="space-y-6">
      <ScriptsPanel />
      <OlderKeys />
      <AccountsPanel />
    </div>
  );
}
