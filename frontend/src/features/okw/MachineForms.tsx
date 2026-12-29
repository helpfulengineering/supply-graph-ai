"use client";

import {
  useEffect,
  useRef,
  useState,
  type FormEvent,
  type ReactNode,
} from "react";
import { useMutation } from "@tanstack/react-query";
import {
  draftMachine,
  MachineRefused,
  registerMachine,
  replaceMachine,
  setMachineStatus,
  updateMachine,
  type MachineChange,
  type MachineStatus,
  type MachineView,
  type RetiredReason,
} from "../../api/ohm/machines";
import { ApiError } from "../../api/ohm/client";
import { Button } from "../../components/ui/button";
import { FIELD, HINT, LABEL } from "../../components/ui/field";
import { SegmentedControl } from "../../components/ui/SegmentedControl";
import { PANEL_INSET, PANEL_WARNING } from "../../components/ui/surface";
import { CARD_TITLE } from "../../components/ui/typography";
import { cn } from "@/lib/utils";
import {
  fieldLabel,
  formToChanges,
  formToMachine,
  machineName,
  machineToForm,
  processTree,
  SIZE_FIELDS,
  STATUS_LABELS,
  statusOf,
  switchUnit,
  type MachineFormState,
} from "./machineModel";
import { useProcesses } from "./useProcesses";

/** A heading that takes the focus when it appears. */
export function StepHeading({ children }: { children: ReactNode }) {
  const ref = useRef<HTMLHeadingElement>(null);
  useEffect(() => ref.current?.focus(), []);
  return (
    <h2
      ref={ref}
      tabIndex={-1}
      className={cn(CARD_TITLE, "scroll-mt-24 focus:outline-none")}
    >
      {children}
    </h2>
  );
}

export function MachineError({ error }: { error: Error | null }) {
  if (!error) return null;
  if (error instanceof MachineRefused) {
    return (
      <ul role="alert" className="space-y-1 text-sm text-destructive">
        {error.issues.map((issue) => (
          <li key={`${issue.field} ${issue.message}`}>
            {fieldLabel(issue.field)}: {issue.message}
          </li>
        ))}
      </ul>
    );
  }
  return (
    <p role="alert" className="text-sm text-destructive">
      {error instanceof ApiError && error.status === 412
        ? "Someone changed this since you opened it, so nothing was saved. The list now shows the current details. Cancel, check them, and try again."
        : error.message}
    </p>
  );
}

function Text({
  label,
  hint,
  className,
  ...input
}: { label: string; hint?: string } & React.ComponentProps<"input">) {
  return (
    <label className={cn(LABEL, className)}>
      {label}
      <input {...input} className={cn(FIELD, "mt-1")} />
      {hint && <span className={cn(HINT, "block font-normal")}>{hint}</span>}
    </label>
  );
}

function MachineFields({
  form,
  onChange,
  stored,
}: {
  form: MachineFormState;
  onChange: (form: MachineFormState) => void;
  /** The machine being edited. A new one also has a status and a count. */
  stored?: MachineView["machine"];
}) {
  const { taxonomy, label, sizeCheck } = useProcesses();
  const processes = processTree(taxonomy);
  const sizeFields = SIZE_FIELDS[sizeCheck(form.process)];
  const set =
    (field: keyof MachineFormState) =>
    (e: { target: { value: string } }) =>
      onChange({ ...form, [field]: e.target.value });

  return (
    <div className="space-y-4">
      <label className={LABEL}>
        What it does *
        <select
          required
          value={form.process}
          onChange={set("process")}
          className={cn(FIELD, "mt-1")}
        >
          <option value="">Choose a process…</option>
          {form.process &&
            !processes.some((p) => p.canonical_id === form.process) && (
              <option value={form.process}>{label(form.process)}</option>
            )}
          {processes.map((p) => (
            <option key={p.canonical_id} value={p.canonical_id}>
              {"\u2003".repeat(p.depth) + p.display_name}
            </option>
          ))}
        </select>
        <span className={cn(HINT, "block font-normal")}>
          Pick the most specific one that is true. The machine also counts for
          the broader ones above it.
        </span>
      </label>

      <div className="grid gap-3 sm:grid-cols-3">
        <Text label="Name" value={form.name} onChange={set("name")} />
        <Text label="Make" value={form.make} onChange={set("make")} />
        <Text label="Model" value={form.model} onChange={set("model")} />
      </div>
      <p className={HINT}>
        Give a name people will recognise, or both a make and a model.
      </p>

      {sizeFields.length > 0 && (
        <fieldset className="min-w-0 space-y-2">
          <legend className={LABEL}>Largest part it takes</legend>
          <SegmentedControl
            label="Unit"
            value={form.unit}
            options={[
              { value: "mm", label: "mm" },
              { value: "in", label: "inches" },
            ]}
            onChange={(unit) => onChange(switchUnit(form, unit, stored))}
          />
          <div className="grid gap-3 sm:grid-cols-3">
            {sizeFields.map((field) => (
              <Text
                key={field}
                label={`${fieldLabel(field)} (${form.unit})`}
                type="number"
                min="0"
                step="any"
                value={form.sizes[field]}
                onChange={(e) =>
                  onChange({
                    ...form,
                    sizes: { ...form.sizes, [field]: e.target.value },
                  })
                }
              />
            ))}
          </div>
          <p className={HINT}>
            Leave out what you do not know. The machine still matches, marked
            “size not verified”.
          </p>
        </fieldset>
      )}

      {!stored && (
        <div className="grid gap-3 sm:grid-cols-3">
          <label className={LABEL}>
            Status
            <select
              value={form.status}
              onChange={set("status")}
              className={cn(FIELD, "mt-1")}
            >
              {(["operational", "down", "broken"] as const).map((status) => (
                <option key={status} value={status}>
                  {STATUS_LABELS[status]}
                </option>
              ))}
            </select>
          </label>
          {form.status === "down" && (
            <Text
              label="Expected back"
              type="date"
              value={form.expectedReturn}
              onChange={set("expectedReturn")}
            />
          )}
        </div>
      )}

      <details>
        <summary className="min-h-6 cursor-pointer text-sm font-medium text-primary-ink">
          More details
        </summary>
        <div className="mt-3 grid gap-3 sm:grid-cols-2">
          <Text
            label="Materials"
            hint="Separate them with commas."
            value={form.materials}
            onChange={set("materials")}
          />
          <Text
            label="Link to its specifications"
            type="url"
            value={form.sourceUrl}
            onChange={set("sourceUrl")}
          />
          <Text
            label="Serial number"
            hint="Only you see this."
            value={form.serialNumber}
            onChange={set("serialNumber")}
          />
          <Text
            label="Notes"
            hint="Only you see these."
            value={form.notes}
            onChange={set("notes")}
          />
        </div>
      </details>
    </div>
  );
}

interface FormProps {
  facilityId: string;
  onDone: (change: MachineChange, message: string) => void;
  onFailed: (error: Error) => void;
  onCancel: () => void;
}

/** Fill in, review what the node makes of it, then register. */
export function RegisterMachine({
  facilityId,
  revision,
  replacing,
  onDone,
  onFailed,
  onCancel,
}: FormProps & {
  /** The facility's. */
  revision: string;
  /** The machine this one takes the place of. */
  replacing?: MachineView;
}) {
  const { label, sizeCheck } = useProcesses();
  // As it was when this form opened, so a change by someone else is noticed.
  const [old] = useState(replacing);
  const [form, setForm] = useState(() =>
    machineToForm({
      manufacturing_process: old?.machine.manufacturing_process,
    }),
  );
  const machine = formToMachine(form, sizeCheck(form.process));

  const draft = useMutation({
    mutationFn: async () => {
      const checked = await draftMachine(facilityId, machine);
      if (checked.errors.length) throw new MachineRefused(checked.errors);
      return checked;
    },
    onError: onFailed,
  });
  const register = useMutation({
    mutationFn: () =>
      old
        ? replaceMachine(facilityId, old, machine)
        : registerMachine(facilityId, machine, revision),
    onSuccess: (change) =>
      onDone(change, old ? "Machine replaced." : "Registered."),
    onError: onFailed,
  });

  const checked = draft.data;
  if (checked) {
    const count = machine.count ?? 1;
    return (
      <div className="space-y-3">
        <StepHeading>Check before you register</StepHeading>
        <p className="text-sm text-foreground">
          {[machine.name, machine.make, machine.model]
            .filter(Boolean)
            .join(" · ")}
          {count > 1 && ` × ${count}`}
        </p>
        <p className="text-sm text-foreground">{checked.summary}</p>
        {old && (
          <p className="text-sm text-foreground">
            {machineName(old.machine)} will be retired.
          </p>
        )}
        {checked.warnings.length > 0 && (
          <p className={cn(PANEL_WARNING, "text-sm text-foreground")}>
            Some sizes are missing. Matches will say “size not verified”.
          </p>
        )}
        {checked.missing.length > 0 && (
          <p className="text-sm text-muted-foreground">
            Not given: {checked.missing.map(fieldLabel).join(", ")}
          </p>
        )}
        <Narrowed processes={checked.narrowed_processes.map(label)} />
        <MachineError error={register.error} />
        <div className="flex flex-wrap gap-2">
          <Button
            disabled={register.isPending}
            onClick={() => register.mutate()}
          >
            {register.isPending
              ? "Registering…"
              : count > 1
                ? `Register ${count} machines`
                : "Register"}
          </Button>
          <Button
            variant="outline"
            disabled={register.isPending}
            onClick={() => {
              register.reset();
              draft.reset();
            }}
          >
            Back
          </Button>
          <Button
            variant="ghost"
            disabled={register.isPending}
            onClick={onCancel}
          >
            Cancel
          </Button>
        </div>
      </div>
    );
  }

  return (
    <form
      className="space-y-4"
      onSubmit={(e: FormEvent) => {
        e.preventDefault();
        draft.mutate();
      }}
    >
      <StepHeading>
        {old ? `Replace ${machineName(old.machine)}` : "Register a machine"}
      </StepHeading>
      <MachineFields form={form} onChange={setForm} />
      {!old && (
        <Text
          label="How many identical ones"
          type="number"
          min="1"
          max="50"
          required
          className="max-w-xs"
          value={form.count}
          onChange={(e) => setForm({ ...form, count: e.target.value })}
        />
      )}
      <MachineError error={draft.error} />
      <div className="flex flex-wrap gap-2">
        <Button type="submit" disabled={draft.isPending}>
          {draft.isPending ? "Checking…" : "Review"}
        </Button>
        <Button type="button" variant="outline" onClick={onCancel}>
          Cancel
        </Button>
      </div>
    </form>
  );
}

/** What a machine takes over from the processes the facility declares. */
export function Narrowed({ processes }: { processes: string[] }) {
  if (!processes.length) return null;
  return (
    <p className="text-sm text-foreground">
      This facility also lists {processes.join(", ")} as something it does. From
      now on its machines answer for that: when they are down, or too small for
      a part, the facility does not match.
    </p>
  );
}

export function EditMachine({
  facilityId,
  view,
  onDone,
  onFailed,
  onCancel,
}: FormProps & { view: MachineView }) {
  const { sizeCheck } = useProcesses();
  const [opened] = useState(view);
  const [form, setForm] = useState(() => machineToForm(opened.machine));
  const save = useMutation({
    mutationFn: () =>
      updateMachine(
        facilityId,
        opened,
        formToChanges(form, opened.machine, sizeCheck(form.process)),
      ),
    onSuccess: (change) => onDone(change, "Saved."),
    onError: onFailed,
  });
  return (
    <form
      className="space-y-4"
      onSubmit={(e: FormEvent) => {
        e.preventDefault();
        save.mutate();
      }}
    >
      <StepHeading>Edit {machineName(opened.machine)}</StepHeading>
      <MachineFields form={form} onChange={setForm} stored={opened.machine} />
      <MachineError error={save.error} />
      <div className="flex flex-wrap gap-2">
        <Button type="submit" disabled={save.isPending}>
          {save.isPending ? "Saving…" : "Save"}
        </Button>
        <Button type="button" variant="outline" onClick={onCancel}>
          Cancel
        </Button>
      </div>
    </form>
  );
}

const STATUS_HINTS: Record<MachineStatus, string> = {
  operational: "Matches designs.",
  down: "Being repaired or serviced. Does not match until you set it back to operational.",
  broken: "No repair planned. Does not match.",
  retired: "Gone for good. Kept in the record, and no longer matches.",
};

const RETIRED_REASONS: Record<RetiredReason, string> = {
  sold: "Sold",
  scrapped: "Scrapped",
  replaced: "Replaced",
  other: "Other",
};

export function ChangeStatus({
  facilityId,
  view,
  onDone,
  onFailed,
  onCancel,
}: FormProps & { view: MachineView }) {
  const [opened] = useState(view);
  const [status, setStatus] = useState(statusOf(opened.machine));
  const [expectedReturn, setExpectedReturn] = useState(
    opened.machine.expected_return ?? "",
  );
  const [reason, setReason] = useState<RetiredReason | "">(
    opened.machine.retired_reason ?? "",
  );
  const save = useMutation({
    mutationFn: () =>
      setMachineStatus(facilityId, opened, {
        status,
        ...(status === "down" &&
          expectedReturn && { expected_return: expectedReturn }),
        ...(status === "retired" && {
          retired_reason: reason || null,
          replaced_by: opened.machine.replaced_by,
        }),
      }),
    onSuccess: (change) =>
      onDone(
        change,
        `${machineName(opened.machine)} is now ${STATUS_LABELS[status].toLowerCase()}.`,
      ),
    onError: onFailed,
  });
  return (
    <form
      className="space-y-3"
      onSubmit={(e: FormEvent) => {
        e.preventDefault();
        save.mutate();
      }}
    >
      <StepHeading>Status of {machineName(opened.machine)}</StepHeading>
      <div className="grid gap-3 sm:grid-cols-2">
        <label className={LABEL}>
          Status
          <select
            value={status}
            onChange={(e) => setStatus(e.target.value as MachineStatus)}
            className={cn(FIELD, "mt-1")}
          >
            {Object.entries(STATUS_LABELS).map(([value, text]) => (
              <option key={value} value={value}>
                {text}
              </option>
            ))}
          </select>
        </label>
        {status === "down" && (
          <Text
            label="Expected back"
            hint="For information. The status does not change by itself."
            type="date"
            value={expectedReturn}
            onChange={(e) => setExpectedReturn(e.target.value)}
          />
        )}
        {status === "retired" && (
          <label className={LABEL}>
            Reason
            <select
              value={reason}
              onChange={(e) => setReason(e.target.value as RetiredReason | "")}
              className={cn(FIELD, "mt-1")}
            >
              <option value="">Not given</option>
              {Object.entries(RETIRED_REASONS).map(([value, text]) => (
                <option key={value} value={value}>
                  {text}
                </option>
              ))}
            </select>
          </label>
        )}
      </div>
      <p className="text-sm text-muted-foreground">{STATUS_HINTS[status]}</p>
      <MachineError error={save.error} />
      <div className="flex flex-wrap gap-2">
        <Button type="submit" disabled={save.isPending}>
          {save.isPending ? "Saving…" : "Save status"}
        </Button>
        <Button type="button" variant="outline" onClick={onCancel}>
          Cancel
        </Button>
      </div>
    </form>
  );
}

/** The space a form opens in. */
export function FormPanel({ children }: { children: ReactNode }) {
  return <div className={cn(PANEL_INSET, "mt-3")}>{children}</div>;
}
