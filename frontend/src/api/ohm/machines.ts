/** Registering and managing the machines of a facility. */
import { apiClient, ApiError, errorMessage } from "./client";
import type { components } from "../generated/schema";

type Schemas = components["schemas"];

export type MachineInput = Schemas["MachineInput"];
type MachineIssue = Schemas["MachineIssue"];
type MachineDraft = Schemas["MachineDraftResponse"];
export type MachineChanges = Omit<
  Schemas["UpdateMachineBody"],
  "expected_revision"
>;
export type MachineStatus = Schemas["MachineStatus"];
type MachineStatusChange = Omit<
  Schemas["MachineStatusBody"],
  "expected_revision"
>;
export type RetiredReason = Schemas["RetiredReason"];
type InventoryVisibility = Schemas["InventoryVisibilityResponse"];

/** A machine as stored. Sizes are in mm, and empty fields are left out. */
export interface Machine {
  id: string;
  equipment_type?: string;
  manufacturing_process?: string;
  name?: string;
  make?: string;
  model?: string;
  serial_number?: string;
  notes?: string;
  quantity?: number;
  status?: MachineStatus;
  expected_return?: string;
  retired_reason?: RetiredReason;
  replaced_by?: string;
  x_travel?: number;
  y_travel?: number;
  z_travel?: number;
  turning_capacity?: number;
  distance_between_centres?: number;
  materials_worked?: { material_type: string }[];
  source?: { kind: string; url?: string };
}

export interface MachineView {
  machine: Machine;
  /** Only for the facility's creator. */
  revision?: string | null;
}

export type MachineList = Omit<Schemas["MachineListResponse"], "machines"> & {
  machines: MachineView[];
};
export type MachineChange = Omit<
  Schemas["MachineChangeResponse"],
  "machines"
> & { machines: MachineView[] };

/** The node refused the machine, and says which fields are wrong. */
export class MachineRefused extends ApiError {
  constructor(public readonly issues: MachineIssue[]) {
    super(422, issues.map((i) => `${i.field}: ${i.message}`).join("; "));
    this.name = "MachineRefused";
  }
}

function unwrap<T>(
  result: { data?: unknown; error?: unknown; response: Response },
  failed: string,
): T {
  const { data, error, response } = result;
  if (response.ok && data) return data as T;
  const issues = (error as { detail?: { errors?: MachineIssue[] } } | undefined)
    ?.detail?.errors;
  if (issues) throw new MachineRefused(issues);
  throw new ApiError(
    response.status,
    errorMessage(error, `${failed} (HTTP ${response.status})`),
  );
}

/** Every machine the caller may see, retired ones included. */
export async function fetchMachines(id: string): Promise<MachineList> {
  return unwrap(
    await apiClient.GET("/api/okw/{id}/machines", {
      params: { path: { id }, query: { include_retired: true } },
    }),
    "Failed to load machines",
  );
}

/** What registering this machine would do. Stores nothing. */
export async function draftMachine(
  id: string,
  machine: MachineInput,
): Promise<MachineDraft> {
  return unwrap(
    await apiClient.POST("/api/okw/{id}/machines/draft", {
      params: { path: { id } },
      body: machine,
    }),
    "Failed to check the machine",
  );
}

export async function registerMachine(
  id: string,
  machine: MachineInput,
  expected_revision?: string | null,
): Promise<MachineChange> {
  return unwrap(
    await apiClient.POST("/api/okw/{id}/machines", {
      params: { path: { id } },
      body: { machines: [machine], expected_revision },
    }),
    "Failed to register the machine",
  );
}

const pathTo = (id: string, view: MachineView) => ({
  path: { id, machine_id: view.machine.id },
});

export async function updateMachine(
  id: string,
  view: MachineView,
  changes: MachineChanges,
): Promise<MachineChange> {
  return unwrap(
    await apiClient.PATCH("/api/okw/{id}/machines/{machine_id}", {
      params: pathTo(id, view),
      body: { ...changes, expected_revision: view.revision },
    }),
    "Failed to save the machine",
  );
}

export async function setMachineStatus(
  id: string,
  view: MachineView,
  change: MachineStatusChange,
): Promise<MachineChange> {
  return unwrap(
    await apiClient.PUT("/api/okw/{id}/machines/{machine_id}/status", {
      params: pathTo(id, view),
      body: { ...change, expected_revision: view.revision },
    }),
    "Failed to change the status",
  );
}

/** Registers the new machine and retires the old one, or does neither. */
export async function replaceMachine(
  id: string,
  view: MachineView,
  machine: MachineInput,
): Promise<MachineChange> {
  return unwrap(
    await apiClient.POST("/api/okw/{id}/machines/{machine_id}/replace", {
      params: pathTo(id, view),
      body: { machine, expected_revision: view.revision },
    }),
    "Failed to replace the machine",
  );
}

export async function splitMachine(
  id: string,
  view: MachineView,
): Promise<MachineChange> {
  return unwrap(
    await apiClient.POST("/api/okw/{id}/machines/{machine_id}/split", {
      params: pathTo(id, view),
      body: { expected_revision: view.revision },
    }),
    "Failed to split the entry",
  );
}

export async function deregisterMachine(
  id: string,
  view: MachineView,
): Promise<MachineChange> {
  return unwrap(
    await apiClient.DELETE("/api/okw/{id}/machines/{machine_id}", {
      params: {
        ...pathTo(id, view),
        query: { expected_revision: view.revision },
      },
    }),
    "Failed to de-register the machine",
  );
}

export async function removeDeclaredProcess(
  id: string,
  process: string,
  expected_revision: string,
): Promise<MachineChange> {
  return unwrap(
    await apiClient.POST("/api/okw/{id}/declared-processes/remove", {
      params: { path: { id } },
      body: { processes: [process], expected_revision },
    }),
    "Failed to remove the process",
  );
}

export async function getInventoryVisibility(
  id: string,
): Promise<InventoryVisibility> {
  return unwrap(
    await apiClient.GET("/api/okw/{id}/inventory-visibility", {
      params: { path: { id } },
    }),
    "Failed to load who sees the machines",
  );
}

export async function setInventoryVisibility(
  id: string,
  inventory_visibility: Schemas["VisibilityLevel"],
): Promise<InventoryVisibility> {
  return unwrap(
    await apiClient.PUT("/api/okw/{id}/inventory-visibility", {
      params: { path: { id } },
      body: { inventory_visibility },
    }),
    "Failed to set who sees the machines",
  );
}
