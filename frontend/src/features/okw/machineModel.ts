/** Pure machine logic: how one is shown, and form state ↔ what the node is sent. */
import type {
  Machine,
  MachineChanges,
  MachineInput,
  MachineStatus,
  MachineView,
} from "../../api/ohm/machines";
import type { SizeCheck, TaxonomyProcess } from "./facilityFormModel";
import { humanizeProcess } from "./processDisplay";

type SizeField =
  | "x_travel"
  | "y_travel"
  | "z_travel"
  | "turning_capacity"
  | "distance_between_centres";

/** The sizes a match compares, by the process's size check. */
export const SIZE_FIELDS: Record<SizeCheck, SizeField[]> = {
  box: ["x_travel", "y_travel", "z_travel"],
  sheet: ["x_travel", "y_travel"],
  turning: ["turning_capacity", "distance_between_centres"],
  none: [],
};

const FIELD_LABELS: Record<string, string> = {
  manufacturing_process: "Process",
  name: "Name",
  make: "Make",
  model: "Model",
  size: "Size",
  x_travel: "Length",
  y_travel: "Width",
  z_travel: "Height",
  turning_capacity: "Largest diameter",
  distance_between_centres: "Longest part",
  materials_worked: "Materials",
  serial_number: "Serial number",
  expected_return: "Expected back",
  count: "Number of machines",
};

/** A field as people know it. The node names it as "machines[0].x_travel". */
export function fieldLabel(field: string): string {
  const name = field.split(".").pop() ?? field;
  return FIELD_LABELS[name] ?? name.replace(/_/g, " ");
}

export const STATUS_LABELS: Record<MachineStatus, string> = {
  operational: "Operational",
  down: "Down",
  broken: "Broken",
  retired: "Retired",
};

/** A machine without a status is operational. */
export const statusOf = (machine: Machine): MachineStatus =>
  machine.status ?? "operational";

export function machineName(machine: Machine): string {
  return (
    machine.name ||
    [machine.make, machine.model].filter(Boolean).join(" ") ||
    humanizeProcess(machine.equipment_type || "Machine").replace(/_/g, " ")
  );
}

/** The largest part it takes. Null when no size is stored. */
export function sizeText(machine: Machine, check: SizeCheck): string | null {
  const box = [machine.x_travel, machine.y_travel];
  // A sheet process compares no height, so an unknown one is not a gap.
  if (check !== "sheet" || machine.z_travel) box.push(machine.z_travel);
  if (box.some(Boolean)) {
    return `${box.map((side) => side ?? "?").join(" × ")} mm`;
  }
  const { turning_capacity: across, distance_between_centres: long } = machine;
  if (across || long) return `${across ?? "?"} mm across, ${long ?? "?"} mm long`;
  return null;
}

/** What may differ between two machines that are listed as one line. */
const PER_MACHINE = new Set([
  "id",
  "serial_number",
  "notes",
  "location",
  "owner",
  "source",
  "status_changed_at",
]);

/** Identical machines together, in the order given. */
export function groupIdentical(views: MachineView[]): MachineView[][] {
  const groups = new Map<string, MachineView[]>();
  for (const view of views) {
    const key = JSON.stringify(
      Object.entries(view.machine)
        .filter(([field]) => !PER_MACHINE.has(field))
        .sort(([a], [b]) => a.localeCompare(b)),
    );
    groups.set(key, [...(groups.get(key) ?? []), view]);
  }
  return [...groups.values()];
}

/** Processes in tree order, with how deep each one is. */
export function processTree(
  taxonomy: TaxonomyProcess[],
  parent: string | null = null,
  depth = 0,
): (TaxonomyProcess & { depth: number })[] {
  return taxonomy
    .filter((p) => p.parent === parent)
    .sort((a, b) => a.display_name.localeCompare(b.display_name))
    .flatMap((p) => [
      { ...p, depth },
      ...processTree(taxonomy, p.canonical_id, depth + 1),
    ]);
}

// --- Form --------------------------------------------------------------------

export type Unit = "mm" | "in";
const MM_PER_UNIT: Record<Unit, number> = { mm: 1, in: 25.4 };
/** Smaller differences come from showing a size in inches, not from an edit. */
const SAME_SIZE_MM = 0.01;

export interface MachineFormState {
  process: string;
  name: string;
  make: string;
  model: string;
  serialNumber: string;
  /** Comma-separated. */
  materials: string;
  notes: string;
  sourceUrl: string;
  unit: Unit;
  sizes: Record<SizeField, string>;
  count: string;
  status: "operational" | "down" | "broken";
  expectedReturn: string;
}

const inUnit = (mm: number | undefined, unit: Unit) =>
  mm ? String(Number((mm / MM_PER_UNIT[unit]).toFixed(4))) : "";

export function machineToForm(machine: Partial<Machine> = {}): MachineFormState {
  return {
    process: machine.manufacturing_process ?? "",
    name: machine.name ?? "",
    make: machine.make ?? "",
    model: machine.model ?? "",
    serialNumber: machine.serial_number ?? "",
    materials: (machine.materials_worked ?? [])
      .map((m) => m.material_type)
      .join(", "),
    notes: machine.notes ?? "",
    sourceUrl: machine.source?.url ?? "",
    unit: "mm",
    sizes: {
      x_travel: inUnit(machine.x_travel, "mm"),
      y_travel: inUnit(machine.y_travel, "mm"),
      z_travel: inUnit(machine.z_travel, "mm"),
      turning_capacity: inUnit(machine.turning_capacity, "mm"),
      distance_between_centres: inUnit(machine.distance_between_centres, "mm"),
    },
    count: "1",
    status: "operational",
    expectedReturn: "",
  };
}

/**
 * Change the unit. A stored size is converted. A number someone just typed is
 * kept: they are correcting its unit, not asking for a conversion.
 */
export function switchUnit(
  form: MachineFormState,
  unit: Unit,
  stored: Partial<Machine> = {},
): MachineFormState {
  const sizes = { ...form.sizes };
  for (const field of Object.keys(sizes) as SizeField[]) {
    if (sizes[field] === inUnit(stored[field], form.unit)) {
      sizes[field] = inUnit(stored[field], unit);
    }
  }
  return { ...form, unit, sizes };
}

/** The details as the node takes them, null where the form is empty. */
function details(
  form: MachineFormState,
  check: SizeCheck,
  stored?: Machine,
): MachineChanges {
  const known = new Map(
    stored?.materials_worked?.map((m) => [m.material_type, m]),
  );
  const materials = form.materials
    .split(",")
    .map((type) => type.trim())
    .filter(Boolean)
    .map((type) => known.get(type) ?? { material_type: type });
  const url = form.sourceUrl.trim();
  const sizes = SIZE_FIELDS[check].map((field) => {
    const size = Number(form.sizes[field]) * MM_PER_UNIT[form.unit];
    return [field, size ? Number(size.toFixed(6)) : null];
  });
  return {
    manufacturing_process: form.process || null,
    name: form.name.trim() || null,
    make: form.make.trim() || null,
    model: form.model.trim() || null,
    serial_number: form.serialNumber.trim() || null,
    notes: form.notes.trim() || null,
    materials_worked: materials.length ? materials : null,
    source: { kind: "manual", ...(url && { url }) },
    ...Object.fromEntries(sizes),
  };
}

export function formToMachine(
  form: MachineFormState,
  check: SizeCheck,
): MachineInput {
  const given = Object.entries(details(form, check)).filter(
    ([, value]) => value !== null,
  );
  return {
    ...Object.fromEntries(given),
    status: form.status,
    count: Number(form.count) || 1,
    ...(form.status === "down" &&
      form.expectedReturn && { expected_return: form.expectedReturn }),
  };
}

/** Only what was changed. The rest, shown or not, stays as it is stored. */
export function formToChanges(
  form: MachineFormState,
  stored: Machine,
  check: SizeCheck,
): MachineChanges {
  const before = details(machineToForm(stored), check, stored);
  const changed = Object.entries(details(form, check, stored)).filter(
    ([field, value]) => {
      const old = before[field as keyof MachineChanges];
      if (typeof value === "number" && typeof old === "number") {
        return Math.abs(value - old) > SAME_SIZE_MM;
      }
      return JSON.stringify(value) !== JSON.stringify(old);
    },
  );
  return Object.fromEntries(changed);
}
