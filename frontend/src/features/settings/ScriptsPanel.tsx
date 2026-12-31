import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  addScript,
  disableScript,
  fetchSecurityPolicy,
  listScripts,
  replaceScriptKey,
  type Script,
  type ScriptWithKey,
} from "../../api/ohm/identity";
import { Badge } from "../../components/ui/Badge";
import { FIELD, FIELD_SM, LABEL } from "../../components/ui/field";
import { LoadingSpinner } from "../../components/ui/LoadingSpinner";
import { PanelGuide } from "../../components/ui/PanelGuide";
import { PANEL } from "../../components/ui/surface";
import { SECTION_TITLE } from "../../components/ui/typography";
import { useAuth } from "../../context/AuthContext";
import { utcTime } from "../../lib/site/format";
import { keyExpiry } from "../auth/keyExpiry";
import { TokenOnce } from "../auth/TokenOnce";
import { reloadList } from "./reloadList";

const BUTTON = `${FIELD_SM} font-medium hover:bg-muted`;
const WARN_DAYS = 14;

/** What is wrong with a script's key, or about to be. */
function keyProblem(script: Script): string | null {
  if (!script.key_expires_at) return "It has no working key. Replace the key.";
  const note = keyExpiry(script.key_expires_at, WARN_DAYS);
  if (!note) return null;
  return note === "expired"
    ? "Its key has expired, so it has stopped. Replace the key."
    : `Its key ${note}, and then it stops. Replace the key before that.`;
}

/** Give a script its own account and key, and keep that key working. */
export function ScriptsPanel() {
  const queryClient = useQueryClient();
  const { reportAuthFailure } = useAuth();
  const [name, setName] = useState("");
  const [access, setAccess] = useState<Script["access"]>("read");
  const [days, setDays] = useState("");
  const [made, setMade] = useState<ScriptWithKey>();

  const scripts = useQuery({
    queryKey: ["identity", "scripts"],
    queryFn: listScripts,
    staleTime: 0, // Not the hour other lists get: a key may be about to expire
  });
  const policy = useQuery({
    queryKey: ["identity", "security-policy"],
    queryFn: fetchSecurityPolicy,
    staleTime: 5 * 60_000,
  });
  const longest = policy.data?.key_ttl_days;

  const after = {
    onSettled: () => void reloadList(queryClient, "scripts"),
    onError: reportAuthFailure,
  };
  const add = useMutation({
    ...after,
    mutationFn: () =>
      addScript({ name: name.trim(), access, days: Number(days) || null }),
    onSuccess: (script) => {
      setMade(script);
      setName("");
    },
  });
  const replace = useMutation({
    ...after,
    mutationFn: replaceScriptKey,
    onSuccess: setMade,
  });
  const disable = useMutation({
    ...after,
    mutationFn: disableScript,
    onSuccess: () => setMade(undefined),
  });
  const problem = add.error ?? replace.error ?? disable.error ?? scripts.error;

  function row(script: Script) {
    const warning = script.disabled ? null : keyProblem(script);
    return (
      <li
        key={script.id}
        className="flex flex-wrap items-center justify-between gap-2 py-3"
      >
        <div className="min-w-0">
          <p className="break-words font-medium text-foreground">
            {script.name}
          </p>
          <p className="break-all text-xs text-muted-foreground">{script.id}</p>
          <div className="mt-1 flex flex-wrap gap-1">
            <Badge variant="blue">
              {script.access === "write" ? "read and write" : "read"}
            </Badge>
            {script.disabled && <Badge variant="red">disabled</Badge>}
          </div>
          {warning && <p className="mt-1 text-sm text-warning">{warning}</p>}
          {!script.disabled && script.key_expires_at && (
            <p className="mt-1 text-xs text-muted-foreground">
              Key expires {utcTime(script.key_expires_at)} ·{" "}
              {script.key_last_used_at
                ? `last used ${utcTime(script.key_last_used_at)}`
                : "not used yet"}
            </p>
          )}
        </div>
        {!script.disabled && (
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              className={BUTTON}
              disabled={replace.isPending}
              aria-label={`Replace key: ${script.name}`}
              onClick={() => {
                if (
                  window.confirm(
                    `Replace the key of “${script.name}”? The one it uses now stops at once. Its records stay its own.`,
                  )
                ) {
                  replace.mutate(script.id);
                }
              }}
            >
              Replace key
            </button>
            <button
              type="button"
              className={BUTTON}
              aria-label={`Disable script: ${script.name}`}
              onClick={() => {
                if (
                  window.confirm(
                    `Disable “${script.name}” for good? Its key stops at once, and it cannot be enabled again. Its records stay.`,
                  )
                ) {
                  disable.mutate(script.id);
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
    <section aria-labelledby="scripts-heading" className={PANEL}>
      <h2 id="scripts-heading" className={SECTION_TITLE}>
        Scripts
      </h2>
      <PanelGuide
        intro="Give each script or program that uses this node its own key. It can read what a signed-in member can, change only the records it made, and never use admin access."
        docsHref="/docs/guides/get-a-write-key/#add-a-script"
        docsLabel="Adding and looking after scripts"
      />
      <form
        className="mt-4 space-y-3 border-b border-border pb-4"
        onSubmit={(e) => {
          e.preventDefault();
          if (name.trim()) add.mutate();
        }}
      >
        <label className={LABEL}>
          Script name
          <input
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="nightly-import"
            className={`${FIELD} mt-1 block w-full max-w-md`}
            maxLength={200}
            required
          />
        </label>
        <div className="flex flex-wrap gap-3">
          <label className={LABEL}>
            It can
            <select
              value={access}
              onChange={(e) => setAccess(e.target.value as Script["access"])}
              className={`${FIELD} mt-1 block`}
            >
              <option value="read">Read</option>
              <option value="write">Read and write</option>
            </select>
          </label>
          <label className={LABEL}>
            Its key lasts
            <select
              value={days}
              onChange={(e) => setDays(e.target.value)}
              className={`${FIELD} mt-1 block`}
            >
              <option value="">
                {longest
                  ? `${longest} days (the longest)`
                  : "As long as this node allows"}
              </option>
              {[90, 30]
                .filter((option) => longest && option < longest)
                .map((option) => (
                  <option key={option} value={option}>
                    {option} days
                  </option>
                ))}
            </select>
          </label>
        </div>
        <button
          type="submit"
          disabled={add.isPending || !name.trim()}
          className="rounded-md bg-primary px-3 py-1.5 text-sm font-medium text-on-accent disabled:opacity-50"
        >
          Add a script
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
            token={made.token}
            heading={`Copy the key for ${made.name}`}
            description={`Give it to the script now: it is not shown again. It works until ${utcTime(made.key_expires_at!)}.`}
            onDismiss={() => setMade(undefined)}
          />
        </div>
      )}
      {scripts.isLoading && <LoadingSpinner message="Loading scripts…" />}
      {scripts.data && (
        <ul className="mt-4 divide-y divide-border">
          {scripts.data.map(row)}
          {scripts.data.length === 0 && (
            <li className="py-3 text-sm text-muted-foreground">
              No scripts yet.
            </li>
          )}
        </ul>
      )}
    </section>
  );
}
