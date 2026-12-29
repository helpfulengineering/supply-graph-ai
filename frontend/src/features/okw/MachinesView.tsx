"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { fetchOkwDetail } from "../../api/ohm/okw";
import {
  deregisterMachine,
  fetchMachines,
  removeDeclaredProcess,
  splitMachine,
  type MachineChange,
  type MachineList,
  type MachineStatus,
  type MachineView,
} from "../../api/ohm/machines";
import { useAuth } from "../../context/AuthContext";
import { PageHero } from "../../components/layout/PageHero";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/button";
import { CHECKBOX, CHOICE_ROW } from "../../components/ui/field";
import { EmptyState, ErrorState, LoadingState } from "../../components/ui/states";
import { PANEL, PANEL_ACCENT } from "../../components/ui/surface";
import { CARD_TITLE } from "../../components/ui/typography";
import { cn } from "@/lib/utils";
import {
  ChangeStatus,
  EditMachine,
  FormPanel,
  MachineError,
  Narrowed,
  RegisterMachine,
  StepHeading,
} from "./MachineForms";
import {
  groupIdentical,
  machineName,
  sizeText,
  STATUS_LABELS,
  statusOf,
} from "./machineModel";
import { useProcesses } from "./useProcesses";

type Action = "edit" | "status" | "replace";

const STATUS_BADGE: Record<
  MachineStatus,
  React.ComponentProps<typeof Badge>["variant"]
> = {
  operational: "green",
  down: "yellow",
  broken: "red",
  retired: "default",
};

/** Everything a row needs to change its machine. Absent for a reader. */
interface Controls {
  facilityId: string;
  revision: string;
  /** The one open form, as `register` or `<action>-<machine id>`. */
  open: string | null;
  onOpen: (form: string) => void;
  onCancel: () => void;
  onDone: (change: MachineChange, message: string) => void;
  onFailed: (error: Error) => void;
}

function MachineFacts({ view, all }: { view: MachineView; all: MachineView[] }) {
  const { label, sizeCheck } = useProcesses();
  const { machine } = view;
  const check = sizeCheck(machine.manufacturing_process);
  const size = sizeText(machine, check);
  const next = all.find((v) => v.machine.id === machine.replaced_by);
  const url = machine.source?.url;
  const facts = [
    size ? `Parts up to ${size}` : check !== "none" && "Size not given",
    machine.materials_worked?.length &&
      `Works ${machine.materials_worked.map((m) => m.material_type).join(", ")}`,
    machine.status === "down" &&
      machine.expected_return &&
      `Expected back ${machine.expected_return}`,
    machine.retired_reason && `Reason: ${machine.retired_reason}`,
    next && `Replaced by ${machineName(next.machine)}`,
    machine.serial_number && `Serial number ${machine.serial_number}`,
    machine.notes && `Notes: ${machine.notes}`,
  ].filter(Boolean);
  return (
    <div className="min-w-0 text-sm text-muted-foreground">
      <p>
        {machine.manufacturing_process
          ? label(machine.manufacturing_process)
          : "No process given, so it does not match"}
      </p>
      {facts.map((fact) => (
        <p key={fact as string} className="break-words">
          {fact}
        </p>
      ))}
      {url && (
        <p>
          <a href={url} target="_blank" rel="noreferrer" className="underline">
            Specifications
          </a>{" "}
          (link)
        </p>
      )}
    </div>
  );
}

function MachineControls({
  view,
  controls,
}: {
  view: MachineView;
  controls: Controls;
}) {
  const { facilityId, open, onOpen, onCancel, onDone, onFailed } = controls;
  const { machine } = view;
  const name = machineName(machine);
  const retired = machine.status === "retired";
  const quantity = machine.quantity ?? 1;

  const split = useMutation({
    mutationFn: () => splitMachine(facilityId, view),
    onSuccess: (change) =>
      onDone(change, `${name} is now ${quantity} separate machines.`),
    onError: onFailed,
  });
  const remove = useMutation({
    mutationFn: () => deregisterMachine(facilityId, view),
    onSuccess: (change) => onDone(change, `${name} was de-registered.`),
    onError: onFailed,
  });
  const busy = split.isPending || remove.isPending;

  const actions: [Action, string][] = [
    ["status", "Change status"],
    ["edit", "Edit"],
  ];
  if (!retired && quantity === 1) actions.push(["replace", "Replace"]);

  const form = { facilityId, onDone, onFailed, onCancel };
  return (
    <>
      <div className="mt-2 flex flex-wrap gap-2">
        {actions.map(([action, text]) => (
          <Button
            key={action}
            id={`${action}-${machine.id}`}
            size="sm"
            variant="outline"
            disabled={busy}
            aria-label={`${text}: ${name}`}
            aria-expanded={open === `${action}-${machine.id}`}
            onClick={() => onOpen(`${action}-${machine.id}`)}
          >
            {text}
          </Button>
        ))}
        {quantity > 1 && (
          <Button
            size="sm"
            variant="outline"
            disabled={busy}
            aria-label={`Split into ${quantity}: ${name}`}
            onClick={() => split.mutate()}
          >
            Split into {quantity}
          </Button>
        )}
        <Button
          size="sm"
          variant="destructive"
          disabled={busy}
          aria-label={`De-register: ${name}`}
          onClick={() => {
            const sure = window.confirm(
              `De-register “${name}”? This removes the entry for good.` +
                (retired
                  ? ""
                  : "\n\nIf the machine is sold or scrapped, change its status to Retired instead, to keep a record of it."),
            );
            if (sure) remove.mutate();
          }}
        >
          De-register
        </Button>
      </div>
      <MachineError error={split.error ?? remove.error} />
      {open === `status-${machine.id}` && (
        <FormPanel>
          <ChangeStatus {...form} view={view} />
        </FormPanel>
      )}
      {open === `edit-${machine.id}` && (
        <FormPanel>
          <EditMachine {...form} view={view} />
        </FormPanel>
      )}
      {open === `replace-${machine.id}` && (
        <FormPanel>
          <RegisterMachine
            {...form}
            revision={controls.revision}
            replacing={view}
          />
        </FormPanel>
      )}
    </>
  );
}

/** One line for identical machines, each of them one click away. */
function MachineGroup({
  group,
  all,
  controls,
}: {
  group: MachineView[];
  all: MachineView[];
  controls?: Controls;
}) {
  const [{ machine }] = group;
  const count = group.length * (machine.quantity ?? 1);
  const status = statusOf(machine);
  const body = (view: MachineView) => (
    <>
      <MachineFacts view={view} all={all} />
      {controls && <MachineControls view={view} controls={controls} />}
    </>
  );
  return (
    <li className={PANEL}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className={cn(CARD_TITLE, "min-w-0 break-words")}>
          {machineName(machine)}
          {count > 1 && ` × ${count}`}
        </h2>
        <Badge variant={STATUS_BADGE[status]}>{STATUS_LABELS[status]}</Badge>
      </div>
      {group.length === 1 ? (
        body(group[0])
      ) : (
        <>
          <MachineFacts
            view={{
              machine: { ...machine, serial_number: undefined, notes: undefined },
            }}
            all={all}
          />
          <details className="mt-2">
            <summary className="min-h-6 cursor-pointer text-sm font-medium text-primary-ink">
              Show each machine
            </summary>
            <ol className="mt-2 space-y-3">
              {group.map((view) => (
                <li
                  key={view.machine.id}
                  className="border-l-2 border-border pl-3"
                >
                  {body(view)}
                </li>
              ))}
            </ol>
          </details>
        </>
      )}
    </li>
  );
}

/** What the last change did, and the question it leaves. */
function LastChange({
  facilityId,
  change,
  message,
  onRemoved,
  onKept,
  onFailed,
}: {
  facilityId: string;
  change: MachineChange;
  message: string;
  onRemoved: (change: MachineChange, process: string) => void;
  onKept: (process: string) => void;
  onFailed: (error: Error) => void;
}) {
  const { label } = useProcesses();
  const remove = useMutation({
    mutationFn: (process: string) =>
      removeDeclaredProcess(facilityId, process, change.revision),
    onSuccess: onRemoved,
    onError: onFailed,
  });
  return (
    <div role="status" className={cn(PANEL_ACCENT, "space-y-2")}>
      <StepHeading>{message}</StepHeading>
      <Narrowed processes={change.narrowed_processes.map(label)} />
      {change.leftover_declarations.map((process) => (
        <div key={process} className="space-y-2">
          <p className="text-sm text-foreground">
            No machine here does {label(process)} any more, but the facility
            still lists it. Can you still do this without the machine?
          </p>
          <div className="flex flex-wrap gap-2">
            <Button
              size="sm"
              variant="outline"
              disabled={remove.isPending}
              onClick={() => onKept(process)}
            >
              Yes, keep {label(process)}
            </Button>
            <Button
              size="sm"
              variant="outline"
              disabled={remove.isPending}
              onClick={() => remove.mutate(process)}
            >
              No, remove {label(process)}
            </Button>
          </div>
        </div>
      ))}
      <MachineError error={remove.error} />
    </div>
  );
}

function Machines({
  facilityId,
  list,
}: {
  facilityId: string;
  list: MachineList;
}) {
  const queryClient = useQueryClient();
  const { reportAuthFailure } = useAuth();
  const [open, setOpen] = useState<string | null>(null);
  const [last, setLast] = useState<{
    change: MachineChange;
    message: string;
    /** Makes each notice a new one, so it takes the focus. */
    key: number;
  } | null>(null);
  const [showRetired, setShowRetired] = useState(false);

  const refresh = () => {
    for (const key of ["okw-machines", "okw-detail"]) {
      void queryClient.invalidateQueries({ queryKey: [key, facilityId] });
    }
  };
  const onDone = (change: MachineChange, message: string) => {
    setOpen(null);
    setLast((before) => ({ change, message, key: (before?.key ?? 0) + 1 }));
    refresh();
  };
  const onFailed = (error: Error) => {
    reportAuthFailure(error);
    refresh();
  };
  const answered = (process: string, revision?: string) =>
    setLast(
      (before) =>
        before && {
          ...before,
          change: {
            ...before.change,
            revision: revision ?? before.change.revision,
            narrowed_processes: [],
            leftover_declarations: before.change.leftover_declarations.filter(
              (p) => p !== process,
            ),
          },
        },
    );

  // The node sends a revision only to the account that created the facility.
  const controls: Controls | undefined = list.revision
    ? {
        facilityId,
        revision: list.revision,
        open,
        onOpen: (form) => {
          setLast(null);
          setOpen(form);
        },
        onCancel: () => {
          setOpen(null);
          if (open) document.getElementById(open)?.focus();
        },
        onDone,
        onFailed,
      }
    : undefined;

  const retired = list.machines.filter((v) => statusOf(v.machine) === "retired");
  const shown = list.machines.filter(
    (v) => showRetired || statusOf(v.machine) !== "retired",
  );

  if (list.inventory_hidden) {
    return (
      <EmptyState
        title="This facility does not show you its machines"
        description="Designs can still match what they do."
      />
    );
  }
  return (
    <div className="space-y-4">
      {last && (
        <LastChange
          key={last.key}
          facilityId={facilityId}
          change={last.change}
          message={last.message}
          onKept={answered}
          onRemoved={(change, process) => {
            answered(process, change.revision);
            refresh();
          }}
          onFailed={onFailed}
        />
      )}
      {controls && (
        <>
          <Button
            id="register"
            aria-expanded={open === "register"}
            onClick={() => controls.onOpen("register")}
          >
            Register a machine
          </Button>
          {open === "register" && (
            <FormPanel>
              <RegisterMachine {...controls} />
            </FormPanel>
          )}
        </>
      )}
      {retired.length > 0 && (
        <label className={CHOICE_ROW}>
          <input
            type="checkbox"
            className={CHECKBOX}
            checked={showRetired}
            onChange={(e) => setShowRetired(e.target.checked)}
          />
          Show retired machines ({retired.length})
        </label>
      )}
      {shown.length === 0 ? (
        <EmptyState
          title="No machines registered"
          description={
            controls
              ? "Register your machines, and designs match what they can make."
              : "Matching goes by the processes this facility lists."
          }
        />
      ) : (
        <ul className="space-y-3">
          {groupIdentical(shown).map((group) => (
            <MachineGroup
              key={group[0].machine.id}
              group={group}
              all={list.machines}
              controls={controls}
            />
          ))}
        </ul>
      )}
    </div>
  );
}

export function MachinesView({ id }: { id: string }) {
  const facility = useQuery({
    queryKey: ["okw-detail", id],
    queryFn: () => fetchOkwDetail(id),
  });
  const machines = useQuery({
    queryKey: ["okw-machines", id],
    queryFn: () => fetchMachines(id),
  });
  const name = facility.data?.name || "Facility";
  return (
    <div className="mx-auto max-w-3xl space-y-4">
      <PageHero
        title="Machines"
        breadcrumb={[
          { label: "Facilities", href: "/facilities" },
          { label: name, href: `/facilities/${id}` },
          { label: "Machines" },
        ]}
        description={`What ${facility.data?.name || "this facility"} has, and whether it works today. Only operational machines match designs.`}
      />
      {machines.isError ? (
        <ErrorState
          description={machines.error.message}
          onRetry={() => void machines.refetch()}
        />
      ) : machines.data ? (
        <Machines facilityId={id} list={machines.data} />
      ) : (
        <LoadingState message="Loading machines…" />
      )}
    </div>
  );
}
