import { useState } from "react";
import { FIELD, FIELD_MONO, FIELD_SM, LABEL } from "../../components/ui/field";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  deleteLLMCredential,
  listLLMCredentials,
  setActiveLLMProvider,
  testLLMCredential,
  updateLLMCredentialModel,
  upsertLLMCredential,
  LLM_PROVIDERS,
} from "../../api/ohm/llm";
import { LLMAccessPanel } from "./LLMAccessPanel";
import { LLMRuntimePanel } from "./LLMRuntimePanel";
import { LoadingSpinner } from "../../components/ui/LoadingSpinner";
import { Badge } from "../../components/ui/Badge";
import { useAuth } from "../../context/AuthContext";
import { PanelGuide } from "../../components/ui/PanelGuide";
import { PANEL, PANEL_INSET } from "../../components/ui/surface";
import { cn } from "@/lib/utils";
import { SECTION_TITLE } from "../../components/ui/typography";

export function LLMCredentialsPanel() {
  const queryClient = useQueryClient();
  const { reportAuthFailure } = useAuth();
  const [provider, setProvider] = useState<string>("anthropic");
  const [apiKey, setApiKey] = useState("");
  // null = untouched, so the field shows the stored model. Held as an edit and
  // not copied into state, so it follows the credential when the provider
  // changes or a save refreshes the list.
  const [modelEdit, setModelEdit] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  const credentials = useQuery({
    queryKey: ["llm", "credentials"],
    queryFn: listLLMCredentials,
    retry: false,
  });

  // The whole `llm` prefix, not just the credentials list: the Runtime panel
  // above the form reports the live service, which a save, activation or
  // delete has just changed (#670).
  const invalidate = () => {
    void queryClient.invalidateQueries({ queryKey: ["llm"] });
  };

  const stored = credentials.data?.find((c) => c.provider === provider);
  const storedModel = stored?.model ?? "";
  const model = modelEdit ?? storedModel;
  const hasKey = apiKey.trim() !== "";
  // Changing only the model needs a key that is stored and can be read: there
  // is nothing to keep otherwise.
  const modelOnly =
    !hasKey &&
    !!stored?.readable &&
    model.trim() !== "" &&
    model.trim() !== storedModel;

  const upsert = useMutation({
    mutationFn: () =>
      upsertLLMCredential(provider, {
        api_key: apiKey.trim(),
        model: model.trim() || null,
        activate: true,
      }),
    onSuccess: (status) => {
      setApiKey("");
      setModelEdit(null);
      setMessage(
        `Saved ${status.provider} (${status.masked_key}) and activated.`,
      );
      invalidate();
    },
    onError: (err) => {
      reportAuthFailure(err);
      setMessage(
        err instanceof Error ? err.message : "Failed to save credential",
      );
    },
  });

  const changeModel = useMutation({
    mutationFn: () => updateLLMCredentialModel(provider, model.trim()),
    onSuccess: (status) => {
      setModelEdit(null);
      setMessage(`Model for ${status.provider} set to ${status.model}.`);
      invalidate();
    },
    onError: (err) => {
      reportAuthFailure(err);
      setMessage(
        err instanceof Error ? err.message : "Failed to change the model",
      );
    },
  });

  const remove = useMutation({
    mutationFn: (name: string) => deleteLLMCredential(name),
    onSuccess: () => {
      setMessage("Credential deleted.");
      invalidate();
    },
    onError: reportAuthFailure,
  });

  const activate = useMutation({
    mutationFn: (name: string) => setActiveLLMProvider(name),
    onSuccess: (status) => {
      setMessage(`${status.provider} is now the active provider.`);
      invalidate();
    },
    onError: (err) => {
      reportAuthFailure(err);
      setMessage(
        err instanceof Error
          ? err.message
          : "Failed to set the active provider",
      );
    },
  });

  const test = useMutation({
    mutationFn: (name: string) => testLLMCredential(name),
    onSuccess: () => setMessage("Health check passed."),
    onError: (err) => {
      reportAuthFailure(err);
      setMessage(err instanceof Error ? err.message : "Health check failed");
    },
  });

  return (
    <div className="space-y-6">
      <LLMAccessPanel />

      <p className="text-sm text-muted-foreground">
        Store an encrypted provider API key on this node and hot-swap it into
        the running LLM service. Keys are never shown in full after save — only
        a masked suffix. Requires{" "}
        <code className="text-xs">LLM_ENCRYPTION_KEY</code> or non-default{" "}
        <code className="text-xs">LLM_ENCRYPTION_SALT</code> /{" "}
        <code className="text-xs">LLM_ENCRYPTION_PASSWORD</code>.
      </p>

      {message && (
        <p className={cn(PANEL_INSET, "text-sm")} role="status">
          {message}
        </p>
      )}

      <LLMRuntimePanel />

      <section aria-labelledby="llm-credentials-form-heading" className={PANEL}>
        <h2 id="llm-credentials-form-heading" className={SECTION_TITLE}>
          Set provider key
        </h2>
        <PanelGuide
          intro="Encrypted keys for Generate and other LLM work. Stored on this node; never shown again after you save."
          docsHref="/docs/guides/configure-an-llm/"
          docsLabel="Configure an LLM"
        />
        <div className="mt-4 grid gap-3 sm:grid-cols-2">
          <label className={LABEL}>
            <span className="font-medium text-foreground">Provider</span>
            <select
              value={provider}
              onChange={(e) => {
                setProvider(e.target.value);
                setModelEdit(null);
              }}
              className={`${FIELD} mt-1 w-full`}
            >
              {LLM_PROVIDERS.map((p) => (
                <option key={p} value={p}>
                  {p}
                </option>
              ))}
            </select>
          </label>
          <label className={LABEL}>
            <span className="font-medium text-foreground">
              Model (optional)
            </span>
            <input
              value={model}
              onChange={(e) => setModelEdit(e.target.value)}
              placeholder="claude-sonnet-4-5-20250929"
              className={`${FIELD} mt-1 w-full`}
            />
          </label>
          <label className="block text-sm sm:col-span-2">
            <span className="font-medium text-foreground">API key</span>
            <input
              type="password"
              autoComplete="off"
              value={apiKey}
              onChange={(e) => setApiKey(e.target.value)}
              className={`${FIELD_MONO} mt-1 w-full`}
            />
          </label>
        </div>
        {stored?.readable && (
          <p className="mt-2 text-xs text-muted-foreground">
            A key is stored for {provider}. Leave the API key blank to keep it
            and change only the model.
          </p>
        )}
        <button
          type="button"
          disabled={
            (!hasKey && !modelOnly) || upsert.isPending || changeModel.isPending
          }
          onClick={() => (hasKey ? upsert.mutate() : changeModel.mutate())}
          className="mt-4 rounded-md bg-primary px-4 py-2 text-sm font-semibold text-on-accent hover:bg-primary disabled:opacity-60"
        >
          {upsert.isPending || changeModel.isPending
            ? "Saving…"
            : hasKey
              ? "Save and activate"
              : "Save model"}
        </button>
      </section>

      <section aria-labelledby="llm-credentials-list-heading" className={PANEL}>
        <h2 id="llm-credentials-list-heading" className={SECTION_TITLE}>
          Stored credentials
        </h2>
        {credentials.isLoading && (
          <LoadingSpinner message="Loading credentials…" />
        )}
        {credentials.isError && (
          <p className="mt-3 text-sm text-destructive" role="alert">
            {credentials.error.message}
          </p>
        )}
        {credentials.data && credentials.data.length === 0 && (
          <p className="mt-3 text-sm text-muted-foreground">
            No credentials stored yet.
          </p>
        )}
        {credentials.data && credentials.data.length > 0 && (
          <ul className="mt-4 divide-y divide-border">
            {credentials.data.map((c) => (
              <li
                key={c.provider}
                className="flex flex-wrap items-center justify-between gap-3 py-3 text-sm"
              >
                <div>
                  <p className="font-medium text-foreground">
                    {c.provider}
                    {/* Unreadable outranks active. A key stored under
                        encryption material this node no longer has is still
                        recorded as the active provider, and showing only that
                        badge is what told an operator the LLM was configured
                        while the runtime had no provider at all. */}
                    {!c.readable ? (
                      <Badge variant="red" className="ml-2">
                        unreadable
                      </Badge>
                    ) : (
                      c.is_active && (
                        <Badge variant="green" className="ml-2">
                          active
                        </Badge>
                      )
                    )}
                  </p>
                  <p className="font-mono text-xs text-muted-foreground">
                    {c.masked_key}
                    {c.model ? ` · ${c.model}` : ""}
                  </p>
                  {!c.readable && (
                    <p className="mt-1 max-w-prose text-xs text-destructive-ink">
                      This key cannot be decrypted with the node&apos;s current
                      encryption settings, so it cannot be used. Save the key
                      again to store it under the current keys.
                    </p>
                  )}
                </div>
                <div className="flex gap-2">
                  {/* Which provider a node uses is now a recorded choice, so
                      it can be changed without re-entering a key. */}
                  {!c.is_active && c.readable && (
                    <button
                      type="button"
                      onClick={() => activate.mutate(c.provider)}
                      disabled={activate.isPending}
                      className={FIELD_SM}
                    >
                      Make active
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={() => test.mutate(c.provider)}
                    disabled={test.isPending}
                    className={FIELD_SM}
                  >
                    Test
                  </button>
                  <button
                    type="button"
                    onClick={() => remove.mutate(c.provider)}
                    disabled={remove.isPending}
                    className={`${FIELD_SM} border-destructive text-destructive`}
                  >
                    Delete
                  </button>
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
