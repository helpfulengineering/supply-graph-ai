import { useState, type FormEvent } from "react";
import { FIELD_MONO, FIELD_SM, LABEL } from "../../components/ui/field";
import { Badge } from "../../components/ui/Badge";
import { ApiError } from "../../api/ohm/client";
import { useAuth } from "../../context/AuthContext";
import { PANEL } from "../../components/ui/surface";
import {
  SECTION_LABEL_SM,
  SECTION_TITLE,
} from "../../components/ui/typography";
import { cn } from "@/lib/utils";

export function SessionPanel() {
  const { token, user, isLoading, authError, refusal, setToken, clear } =
    useAuth();
  const [draft, setDraft] = useState("");
  const [saving, setSaving] = useState(false);
  // A 401 is explained by `refusal`. The raw error is only for the rest (a 500,
  // an unreachable node), and showing a 401's too would flash it for the one
  // render before the context has recorded the refusal.
  const transientError =
    authError && !(authError instanceof ApiError && authError.status === 401)
      ? authError
      : null;

  async function onSave(e: FormEvent) {
    e.preventDefault();
    if (!draft.trim()) return;
    setSaving(true);
    try {
      await setToken(draft.trim());
      setDraft("");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="space-y-6">
      <section aria-labelledby="session-key-heading" className={PANEL}>
        <h2 id="session-key-heading" className={SECTION_TITLE}>
          API key
        </h2>
        <p className="mt-1 text-sm text-muted-foreground">
          Paste a Bearer token for this browser tab. A key you paste is kept for
          this tab only and is gone when you close it — a session the app issued
          you at registration persists instead.
        </p>

        <form onSubmit={onSave} className="mt-4 space-y-3">
          <label className={LABEL}>
            Token
            <input
              type="password"
              autoComplete="off"
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              placeholder={token ? "•••••••• (replace current)" : "ohm_…"}
              className={`${FIELD_MONO} mt-1 w-full`}
            />
          </label>
          <div className="flex flex-wrap gap-2">
            <button
              type="submit"
              disabled={saving || !draft.trim()}
              className="rounded-md bg-primary px-3 py-1.5 text-sm font-medium text-on-accent hover:bg-primary disabled:opacity-50"
            >
              {saving ? "Saving…" : "Save"}
            </button>
            <button
              type="button"
              onClick={() => clear()}
              disabled={!token && !user && !refusal}
              className={`${FIELD_SM} font-medium hover:bg-background dark:hover:bg-muted`}
            >
              Clear session
            </button>
          </div>
        </form>
      </section>

      <section aria-labelledby="session-identity-heading" className={PANEL}>
        <h2 id="session-identity-heading" className={SECTION_TITLE}>
          Current identity
        </h2>
        {!user && !token && !isLoading && !refusal && (
          <p className="mt-2 text-sm text-muted-foreground">
            No API key in this session.
          </p>
        )}
        {user && !token && (
          <p className="mt-2 text-sm text-muted-foreground">
            Signed in with a password. This tab has no API key. Paste one above
            to act as someone else.
          </p>
        )}
        {!user && isLoading && (
          <p className="mt-2 text-sm text-muted-foreground">Loading whoami…</p>
        )}
        {refusal && (
          // Not "No API key in this session": a key was pasted, and the node
          // said no. That stays on the page until the operator clears it.
          <p className="mt-2 text-sm text-destructive" role="alert">
            {refusal}
          </p>
        )}
        {transientError && !refusal && (
          <p className="mt-2 text-sm text-destructive" role="alert">
            {transientError.message}
          </p>
        )}
        {user && (
          <dl className="mt-3 space-y-2 text-sm">
            <div>
              <dt className={SECTION_LABEL_SM}>Name</dt>
              <dd className="text-foreground">{user.name}</dd>
            </div>
            <div>
              <dt className={SECTION_LABEL_SM}>Account</dt>
              <dd className="font-mono text-xs text-foreground">
                {user.account_id}
              </dd>
            </div>
            {user.subject_did && (
              <div>
                <dt className={SECTION_LABEL_SM}>DID</dt>
                <dd className="break-all font-mono text-xs text-foreground">
                  {user.subject_did}
                </dd>
              </div>
            )}
            <div>
              <dt className={cn(SECTION_LABEL_SM, "mb-1.5")}>Permissions</dt>
              <dd className="flex flex-wrap gap-1.5">
                {user.permissions.map((p) => (
                  <Badge key={p} variant={p === "admin" ? "indigo" : "blue"}>
                    {p}
                  </Badge>
                ))}
              </dd>
            </div>
          </dl>
        )}
      </section>
    </div>
  );
}
