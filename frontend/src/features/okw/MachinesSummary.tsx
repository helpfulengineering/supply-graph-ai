import Link from "next/link";
import { Badge } from "../../components/ui/Badge";
import { PANEL } from "../../components/ui/surface";
import { SECTION_LABEL } from "../../components/ui/typography";
import type { OkwFacility } from "../../types/okw";
import { groupIdentical, machineName, STATUS_LABELS, statusOf } from "./machineModel";
import { useProcesses } from "./useProcesses";

/** The facility page's short list. Details and changes are on their own page. */
export function MachinesSummary({ facility }: { facility: OkwFacility }) {
  const { label } = useProcesses();
  const machines = (facility.equipment ?? []).filter(
    (m) => statusOf(m) !== "retired",
  );
  const groups = groupIdentical(machines.map((machine) => ({ machine })));
  const count = machines.reduce((sum, m) => sum + (m.quantity ?? 1), 0);
  return (
    <section aria-labelledby="machines" className={PANEL}>
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h2 id="machines" className={SECTION_LABEL}>
          Machines{count > 0 && ` (${count})`}
        </h2>
        {!facility.inventory_hidden && (
          <Link
            href={`/facilities/${facility.id}/machines`}
            className="inline-flex min-h-6 items-center text-sm font-medium text-primary-ink underline"
          >
            {facility.revision ? "Manage machines" : "View machines"}
          </Link>
        )}
      </div>
      {facility.inventory_hidden ? (
        <p className="text-sm text-muted-foreground">
          This facility does not show you its machines. Designs can still match
          what they do.
        </p>
      ) : groups.length === 0 ? (
        <p className="text-sm text-muted-foreground">No machines registered.</p>
      ) : (
        <ul className="space-y-2">
          {groups.map((group) => {
            const { machine } = group[0];
            const total = group.length * (machine.quantity ?? 1);
            const status = statusOf(machine);
            const process =
              machine.manufacturing_process || machine.equipment_type;
            return (
              <li
                key={group.map((v) => v.machine.id).join()}
                className="flex flex-wrap items-center justify-between gap-2"
              >
                <span className="min-w-0 break-words text-sm text-foreground">
                  {machineName(machine)}
                  {total > 1 && ` × ${total}`}
                </span>
                <span className="flex flex-wrap gap-1.5">
                  {status !== "operational" && (
                    <Badge variant="yellow">{STATUS_LABELS[status]}</Badge>
                  )}
                  {process && <Badge variant="indigo">{label(process)}</Badge>}
                </span>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
