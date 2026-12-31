import { useState } from "react";
import {
  CHECKBOX,
  CHOICE_ROW,
  FIELD,
  FIELD_MONO,
  LABEL,
} from "../../components/ui/field";
import { cn } from "@/lib/utils";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  bootstrapEdgeGrant,
  issueCoordinate,
  issueGrant,
  listGrants,
  revokeGrant,
} from "../../api/ohm/identity";
import { Badge } from "../../components/ui/Badge";
import { LoadingSpinner } from "../../components/ui/LoadingSpinner";
import { useAuth } from "../../context/AuthContext";
import { PanelGuide } from "../../components/ui/PanelGuide";
import { PANEL } from "../../components/ui/surface";
import { Tooltip } from "../../components/ui/Tooltip";
import { SECTION_TITLE } from "../../components/ui/typography";

const PERMISSION_OPTIONS = ["read", "write"] as const;

export function GrantsPanel() {
  const queryClient = useQueryClient();
  const { reportAuthFailure } = useAuth();
  const [subjectDid, setSubjectDid] = useState("");
  const [listSubject, setListSubject] = useState("");
  const [permissions, setPermissions] = useState<string[]>(["read"]);
  const [scopeKind, setScopeKind] = useState("space");
  const [scopeTarget, setScopeTarget] = useState("");
  const [ttlDays, setTtlDays] = useState("");
  const [coordinatorExpiry, setCoordinatorExpiry] = useState<string | null>(
    null,
  );

  const grants = useQuery({
    queryKey: ["identity", "grants", listSubject],
    queryFn: () => listGrants(listSubject),
    enabled: Boolean(listSubject),
  });

  const coordinate = useMutation({
    mutationFn: () => issueCoordinate(subjectDid.trim()),
    onSuccess: (grant) => {
      setCoordinatorExpiry(grant.expires_at);
      setListSubject(subjectDid.trim());
      void queryClient.invalidateQueries({
        queryKey: ["identity", "grants", subjectDid.trim()],
      });
    },
    onError: reportAuthFailure,
  });

  const issue = useMutation({
    mutationFn: () =>
      issueGrant({
        subject_did: subjectDid.trim(),
        permissions,
        scope: { kind: scopeKind, target: scopeTarget.trim(), v: 1 },
        ttl_days: ttlDays.trim() ? Number(ttlDays) : null,
      }),
    onSuccess: () => {
      const did = subjectDid.trim();
      setListSubject(did);
      void queryClient.invalidateQueries({
        queryKey: ["identity", "grants", did],
      });
      setScopeTarget("");
    },
    onError: reportAuthFailure,
  });

  const revoke = useMutation({
    mutationFn: (grantId: string) => revokeGrant(grantId),
    onSuccess: () =>
      void queryClient.invalidateQueries({
        queryKey: ["identity", "grants", listSubject],
      }),
    onError: reportAuthFailure,
  });

  const bootstrap = useMutation({
    mutationFn: () => bootstrapEdgeGrant(subjectDid.trim()),
    onSuccess: () => {
      const did = subjectDid.trim();
      setListSubject(did);
      void queryClient.invalidateQueries({
        queryKey: ["identity", "grants", did],
      });
    },
    onError: reportAuthFailure,
  });

  function togglePermission(p: string) {
    setPermissions((prev) =>
      prev.includes(p) ? prev.filter((x) => x !== p) : [...prev, p],
    );
  }

  return (
    <div className="space-y-6">
      <section aria-labelledby="list-grants-heading" className={PANEL}>
        <h2 id="list-grants-heading" className={SECTION_TITLE}>
          List grants
        </h2>
        <form
          className="mt-4 flex flex-wrap items-end gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            if (subjectDid.trim()) setListSubject(subjectDid.trim());
          }}
        >
          <label className="block min-w-[16rem] flex-1 text-sm font-medium">
            Subject DID
            <input
              value={subjectDid}
              onChange={(e) => setSubjectDid(e.target.value)}
              placeholder="did:key:…"
              className={`${FIELD_MONO} mt-1 w-full`}
            />
          </label>
          <button
            type="submit"
            disabled={!subjectDid.trim()}
            className="rounded-md bg-primary px-3 py-1.5 text-sm font-medium text-on-accent disabled:opacity-50"
          >
            Load
          </button>
        </form>

        {grants.isLoading && <LoadingSpinner message="Loading grants…" />}
        {grants.isError && (
          <p className="mt-3 text-sm text-destructive" role="alert">
            {grants.error.message}
          </p>
        )}
        {grants.data && (
          <ul className="mt-4 divide-y divide-border">
            {grants.data.map((g) => (
              <li
                key={g.grant_id ?? `${g.subject_did}-${g.issued_at}`}
                className="flex flex-wrap items-start justify-between gap-2 py-3"
              >
                <div className="min-w-0">
                  <p className="font-mono text-xs text-muted-foreground">
                    {g.grant_id}
                  </p>
                  <p className="mt-1 text-sm text-foreground">
                    {g.scope.kind}:{g.scope.target}
                  </p>
                  <div className="mt-1 flex flex-wrap gap-1">
                    {(g.permissions ?? []).map((p) => (
                      <Badge key={p} variant="blue">
                        {p === "admin" ? "admin (no longer works)" : p}
                      </Badge>
                    ))}
                  </div>
                  {g.expires_at && (
                    <p className="mt-1 text-xs text-muted-foreground">
                      expires {g.expires_at}
                    </p>
                  )}
                </div>
                {g.grant_id && (
                  <button
                    type="button"
                    className={`${FIELD} border-destructive text-destructive hover:bg-destructive/10`}
                    onClick={() => {
                      if (window.confirm("Revoke this grant?")) {
                        revoke.mutate(g.grant_id!);
                      }
                    }}
                  >
                    Revoke
                  </button>
                )}
              </li>
            ))}
            {grants.data.length === 0 && (
              <li className="py-3 text-sm text-muted-foreground">
                No grants for this subject.
              </li>
            )}
          </ul>
        )}
      </section>

      <section aria-labelledby="coordinate-heading" className={PANEL}>
        <h2 id="coordinate-heading" className={SECTION_TITLE}>
          Make a coordinator
        </h2>
        <PanelGuide
          intro="A coordinator can mint invites and see members' facilities, and cannot reconfigure storage, LLM keys, or accounts."
          docsHref="/docs/guides/manage-people/#coordinator-reach"
          docsLabel="Coordinator reach"
        />
        <p className="mt-2 text-sm text-muted-foreground">
          On this node, for 180 days. Uses the Subject DID above.
        </p>
        <Tooltip content="Coordinate is a node-scoped grant: Invites and Members only, not admin.">
          <button
            type="button"
            disabled={!subjectDid.trim() || coordinate.isPending}
            className="mt-3 rounded-md bg-primary px-3 py-1.5 text-sm font-medium text-on-accent disabled:opacity-50"
            onClick={() => coordinate.mutate()}
          >
            Grant coordinate
          </button>
        </Tooltip>
        {coordinatorExpiry && (
          <p className="mt-2 text-sm">expires {coordinatorExpiry}</p>
        )}
      </section>

      <section aria-labelledby="issue-grant-heading" className={PANEL}>
        <h2 id="issue-grant-heading" className={SECTION_TITLE}>
          Issue grant
        </h2>
        <form
          className="mt-4 space-y-3"
          onSubmit={(e) => {
            e.preventDefault();
            if (subjectDid.trim() && scopeTarget.trim() && permissions.length) {
              issue.mutate();
            }
          }}
        >
          <p className="text-sm text-muted-foreground">
            Uses the Subject DID field above. Issuer defaults to the local node
            identity. A grant cannot make someone an admin: use Make admin under
            People → Members.
          </p>
          <fieldset className="min-w-0">
            <legend className="text-sm font-medium">Permissions</legend>
            <div className="mt-2 flex flex-wrap gap-3">
              {PERMISSION_OPTIONS.map((p) => (
                <label key={p} className={cn(CHOICE_ROW, "w-auto")}>
                  <input
                    type="checkbox"
                    className={CHECKBOX}
                    checked={permissions.includes(p)}
                    onChange={() => togglePermission(p)}
                  />
                  {p}
                </label>
              ))}
            </div>
          </fieldset>
          <label className={LABEL}>
            Scope kind
            <select
              value={scopeKind}
              onChange={(e) => setScopeKind(e.target.value)}
              className={`${FIELD} mt-1 block`}
            >
              <option value="node">node</option>
              <option value="space">space</option>
              <option value="pool">pool</option>
              <option value="record">record</option>
            </select>
          </label>
          <label className={LABEL}>
            Scope target
            <input
              value={scopeTarget}
              onChange={(e) => setScopeTarget(e.target.value)}
              placeholder="DID, pool id, or content hash"
              className={`${FIELD_MONO} mt-1 w-full max-w-md`}
              required
            />
          </label>
          <label className={LABEL}>
            TTL (days, optional)
            <input
              type="number"
              min={1}
              value={ttlDays}
              onChange={(e) => setTtlDays(e.target.value)}
              className={`${FIELD} mt-1 w-32`}
            />
          </label>
          <button
            type="submit"
            disabled={
              issue.isPending ||
              !subjectDid.trim() ||
              !scopeTarget.trim() ||
              !permissions.length
            }
            className="rounded-md bg-primary px-3 py-1.5 text-sm font-medium text-on-accent disabled:opacity-50"
          >
            Issue
          </button>
          {issue.isError && (
            <p className="text-sm text-destructive" role="alert">
              {issue.error instanceof Error
                ? issue.error.message
                : "Issue failed"}
            </p>
          )}
          {issue.isSuccess && (
            <p className="text-sm text-success" role="status">
              Issued grant {issue.data.grant_id}
            </p>
          )}
        </form>
      </section>

      <section aria-labelledby="bootstrap-heading" className={PANEL}>
        <h2 id="bootstrap-heading" className={SECTION_TITLE}>
          Bootstrap edge grant
        </h2>
        <p className="mt-1 text-sm text-muted-foreground">
          Subject DID above self-issues write on the local node scope
          (isolated-edge genesis).
        </p>
        <button
          type="button"
          disabled={bootstrap.isPending || !subjectDid.trim()}
          className="mt-4 rounded-md bg-primary px-3 py-1.5 text-sm font-medium text-on-accent disabled:opacity-50"
          onClick={() => bootstrap.mutate()}
        >
          Bootstrap
        </button>
        {bootstrap.isError && (
          <p className="mt-2 text-sm text-destructive" role="alert">
            {bootstrap.error instanceof Error
              ? bootstrap.error.message
              : "Bootstrap failed"}
          </p>
        )}
        {bootstrap.isSuccess && (
          <p className="mt-2 text-sm text-success" role="status">
            Bootstrapped {bootstrap.data.grant_id}
          </p>
        )}
      </section>
    </div>
  );
}
