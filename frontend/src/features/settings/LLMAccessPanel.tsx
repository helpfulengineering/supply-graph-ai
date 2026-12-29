"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  fetchLLMAccess,
  setLLMAccess,
  type LLMAccess,
} from "../../api/ohm/llm";
import { ErrorMessage } from "../../components/ui/ErrorMessage";
import { FIELD } from "../../components/ui/field";
import { Fieldset } from "../../components/ui/Fieldset";
import { LoadingSpinner } from "../../components/ui/LoadingSpinner";
import { PanelGuide } from "../../components/ui/PanelGuide";
import { PANEL, PANEL_WARNING } from "../../components/ui/surface";
import { SECTION_TITLE } from "../../components/ui/typography";
import { useAuth } from "../../context/AuthContext";
import { cn } from "@/lib/utils";

type Choice = LLMAccess["access"];

const CHOICES: { value: Choice; label: string; detail: string }[] = [
  {
    value: "off",
    label: "Off",
    detail: "Nobody. Designs are still generated, without the language model.",
  },
  {
    value: "members",
    label: "Signed-in members",
    detail: "Anyone with an account on this node.",
  },
  {
    value: "everyone",
    label: "Everyone",
    detail: "Also visitors who are not signed in, up to a daily limit.",
  },
];

/** Who may spend the operator's language model budget. */
export function LLMAccessPanel() {
  const access = useQuery({
    queryKey: ["llm", "access"],
    queryFn: fetchLLMAccess,
    retry: false,
  });

  return (
    <section aria-labelledby="llm-access-heading" className={PANEL}>
      <h2 id="llm-access-heading" className={SECTION_TITLE}>
        Who can use the language model
      </h2>
      <PanelGuide
        intro="Every run uses the provider account connected below, and its owner pays for it."
        docsHref="/docs/guides/configure-an-llm/"
        docsLabel="Configure an LLM"
      />
      {access.isPending && <LoadingSpinner message="Loading…" />}
      {access.isError && <ErrorMessage error={access.error} />}
      {access.data && <AccessForm current={access.data} />}
    </section>
  );
}

function AccessForm({ current }: { current: LLMAccess }) {
  const queryClient = useQueryClient();
  const { reportAuthFailure } = useAuth();
  // null = untouched, so the form follows the node until someone edits it.
  const [choiceEdit, setChoiceEdit] = useState<Choice | null>(null);
  const [limitEdit, setLimitEdit] = useState<string | null>(null);
  const [accepted, setAccepted] = useState(false);

  const choice = choiceEdit ?? current.access;
  const limit = limitEdit ?? String(current.signed_out_runs_per_day);
  const everyone = choice === "everyone";
  const opening = everyone && current.access !== "everyone";
  const limitValid = /^\d+$/.test(limit) && +limit >= 1 && +limit <= 10000;
  const changed =
    choice !== current.access ||
    (everyone && +limit !== current.signed_out_runs_per_day);

  const save = useMutation({
    mutationFn: () =>
      setLLMAccess({
        access: choice,
        signed_out_runs_per_day: everyone ? +limit : undefined,
      }),
    onSuccess: (saved) => {
      queryClient.setQueryData(["llm", "access"], saved);
      void queryClient.invalidateQueries({ queryKey: ["llm"] });
      setChoiceEdit(null);
      setLimitEdit(null);
      setAccepted(false);
    },
    onError: reportAuthFailure,
  });

  return (
    <form
      className="mt-4 space-y-4"
      onSubmit={(e) => {
        e.preventDefault();
        save.mutate();
      }}
    >
      {current.locked_by && (
        <p className={cn(PANEL_WARNING, "text-sm")}>
          Switched off by <code>{current.locked_by}=false</code> on the server.
          Remove it and restart the node to choose here.
        </p>
      )}
      {!current.provider_connected && (
        <p className={cn(PANEL_WARNING, "text-sm")}>
          No provider is connected, so the language model does not run for
          anyone yet. Set a provider key below.
        </p>
      )}
      <Fieldset legend="Who can use the language model" legendHidden>
        {CHOICES.map(({ value, label, detail }) => {
          const ruledOut = value === "everyone" && !current.everyone_allowed;
          return (
            <label key={value} className="flex min-h-11 gap-3 py-1.5 text-sm">
              <input
                type="radio"
                name="llm-access"
                value={value}
                checked={choice === value}
                disabled={!!current.locked_by || ruledOut || save.isPending}
                onChange={() => {
                  setChoiceEdit(value);
                  setAccepted(false);
                  save.reset();
                }}
                className="mt-0.5 h-4 w-4 shrink-0"
              />
              <span className="min-w-0">
                <span className="font-medium text-foreground">{label}</span>
                <span className="block text-muted-foreground">{detail}</span>
                {ruledOut && (
                  <span className="block break-words text-muted-foreground">
                    Ruled out by{" "}
                    <code className="break-all">
                      GENERATE_FROM_URL_REQUIRE_AUTH_FOR_LLM=true
                    </code>{" "}
                    on the server.
                  </span>
                )}
              </span>
            </label>
          );
        })}
      </Fieldset>

      {everyone && (
        <label className="block text-sm">
          <span className="font-medium text-foreground">
            Runs a day for visitors who are not signed in
          </span>
          <input
            type="number"
            min={1}
            max={10000}
            required
            value={limit}
            onChange={(e) => {
              setLimitEdit(e.target.value);
              save.reset();
            }}
            className={`${FIELD} mt-1 block w-32`}
          />
          <span className="mt-1 block text-muted-foreground">
            Shared by all of them, counted from midnight UTC.
            {!opening && ` Used today: ${current.signed_out_runs_today}.`}
          </span>
        </label>
      )}

      {opening && (
        <label
          className={cn(
            PANEL_WARNING,
            "flex min-h-11 items-start gap-3 text-sm",
          )}
        >
          <input
            type="checkbox"
            checked={accepted}
            onChange={(e) => setAccepted(e.target.checked)}
            className="mt-0.5 h-4 w-4 shrink-0"
          />
          <span>
            I understand that strangers can spend my provider&apos;s money, up
            to this many runs a day.
          </span>
        </label>
      )}

      {save.isError && <ErrorMessage error={save.error} />}
      <div className="flex flex-wrap items-center gap-3">
        <button
          type="submit"
          disabled={
            !changed ||
            (everyone && !limitValid) ||
            (opening && !accepted) ||
            save.isPending
          }
          className="rounded-md bg-primary px-4 py-2 text-sm font-semibold text-on-accent hover:bg-primary disabled:opacity-60"
        >
          {save.isPending ? "Saving…" : "Save"}
        </button>
        {save.isSuccess && !changed && (
          <p role="status" className="text-sm text-muted-foreground">
            Saved. It applies from the next run.
          </p>
        )}
      </div>
    </form>
  );
}
