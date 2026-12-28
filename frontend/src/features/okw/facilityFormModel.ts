/** Pure form state ↔ OKW payload mapping for facility create/edit. */

export type FacilityStatus = "Active" | "Planned" | "Temporary Closure" | "Closed";
export type AccessType =
  | "Restricted"
  | "Restricted with public hours"
  | "Shared space"
  | "Public"
  | "Membership";

export const FACILITY_STATUSES: FacilityStatus[] = [
  "Active",
  "Planned",
  "Temporary Closure",
  "Closed",
];

export const ACCESS_TYPES: AccessType[] = [
  "Restricted",
  "Restricted with public hours",
  "Shared space",
  "Public",
  "Membership",
];

export interface TaxonomyProcess {
  canonical_id: string;
  display_name: string;
  parent: string | null;
  children: string[];
}

export interface EquipmentRow {
  processId: string;
  make: string;
  model: string;
  /** The machine as loaded, whose other details the form does not show. */
  stored?: LooseEquipment;
}

export interface FacilityFormState {
  name: string;
  facilityStatus: FacilityStatus;
  accessType: AccessType;
  description: string;
  city: string;
  region: string;
  country: string;
  street: string;
  selectedParents: string[];
  selectedSubtypes: string[];
  openingHours: string;
  contactEmail: string;
  contactPhone: string;
  contactUrl: string;
  /** The contact as loaded, whose other details the form does not show. */
  storedContact?: LooseContact;
  equipment: EquipmentRow[];
  author: string;
  onBehalfOf: string;
}

export function emptyFacilityForm(): FacilityFormState {
  return {
    name: "",
    facilityStatus: "Active",
    accessType: "Restricted",
    description: "",
    city: "",
    region: "",
    country: "",
    street: "",
    selectedParents: [],
    selectedSubtypes: [],
    openingHours: "",
    contactEmail: "",
    contactPhone: "",
    contactUrl: "",
    equipment: [],
    author: "",
    onBehalfOf: "",
  };
}

/** Parents with no selected children → parent id; else selected children only. */
export function resolveManufacturingProcesses(
  selectedParents: string[],
  selectedSubtypes: string[],
  taxonomy: TaxonomyProcess[],
): string[] {
  const byId = new Map(taxonomy.map((p) => [p.canonical_id, p]));
  const out = new Set<string>();

  for (const parentId of selectedParents) {
    const parent = byId.get(parentId);
    const childIds = parent?.children ?? [];
    const chosenKids = childIds.filter((c) => selectedSubtypes.includes(c));
    if (chosenKids.length > 0) {
      for (const c of chosenKids) out.add(c);
    } else {
      out.add(parentId);
    }
  }

  // Subtypes selected without their parent still count
  for (const sub of selectedSubtypes) {
    const node = byId.get(sub);
    if (!node?.parent || !selectedParents.includes(node.parent)) {
      out.add(sub);
    }
  }

  return Array.from(out).sort();
}

function asStatus(raw: unknown): FacilityStatus {
  return FACILITY_STATUSES.includes(raw as FacilityStatus)
    ? (raw as FacilityStatus)
    : "Active";
}

function asAccess(raw: unknown): AccessType {
  return ACCESS_TYPES.includes(raw as AccessType) ? (raw as AccessType) : "Restricted";
}

export function formClientErrors(state: FacilityFormState): string[] {
  const errs: string[] = [];
  if (!state.name.trim()) errs.push("Name is required");
  if (!state.city.trim()) errs.push("City is required");
  if (!state.country.trim()) errs.push("Country is required");
  return errs;
}

function rowToEquipment(row: EquipmentRow) {
  const process = row.processId || "equipment";
  return {
    ...(row.stored && row.processId === processOf(row.stored)
      ? row.stored
      : { ...row.stored, equipment_type: process, manufacturing_process: process }),
    make: row.make.trim() || undefined,
    model: row.model.trim() || undefined,
  };
}

/** OKW nests the channels: a contact is an agent, and `contact.contact` how to reach them. */
function formToContact(state: FacilityFormState): LooseContact | undefined {
  const email = state.contactEmail.trim() || undefined;
  const phone = state.contactPhone.trim() || undefined;
  const website = state.contactUrl.trim() || undefined;
  if (!state.storedContact && !email && !phone && !website) return undefined;
  const channels = state.storedContact?.contact;
  return {
    ...state.storedContact,
    website,
    contact: { ...channels, email, [phoneField(channels)]: phone },
  };
}

export function formToOkwContent(
  state: FacilityFormState,
  taxonomy: TaxonomyProcess[],
): Record<string, unknown> {
  const processes = resolveManufacturingProcesses(
    state.selectedParents,
    state.selectedSubtypes,
    taxonomy,
  );
  const equipment = state.equipment
    .filter((e) => e.stored || e.make.trim() || e.model.trim())
    .map(rowToEquipment);

  const city = state.city.trim();
  const country = state.country.trim();
  const region = state.region.trim();
  const street = state.street.trim();
  const address: Record<string, string> = { city, country };
  if (region) address.region = region;
  if (street) address.street = street;

  const content: Record<string, unknown> = {
    name: state.name.trim(),
    facility_status: state.facilityStatus,
    access_type: state.accessType,
    location: {
      city,
      country,
      ...(region ? { region } : {}),
      address,
    },
    manufacturing_processes: processes,
  };

  if (state.description.trim()) content.description = state.description.trim();
  if (state.openingHours.trim()) content.opening_hours = state.openingHours.trim();

  const contact = formToContact(state);
  if (contact) content.contact = contact;

  if (equipment.length) content.equipment = equipment;

  return content;
}

/**
 * Body for PUT /api/okw/{id}. The server keeps what is left out, so a value
 * the user emptied has to be sent as null.
 */
export function formToUpdateBody(
  state: FacilityFormState,
  taxonomy: TaxonomyProcess[],
): Record<string, unknown> {
  const content = formToOkwContent(state, taxonomy);
  const location = content.location as { address: Record<string, string> };
  return {
    name: content.name,
    location: {
      region: null,
      ...location,
      address: { region: null, street: null, ...location.address },
    },
    facility_status: content.facility_status,
    access_type: content.access_type,
    description: content.description ?? null,
    opening_hours: content.opening_hours ?? null,
    contact: content.contact ?? null,
    manufacturing_processes: content.manufacturing_processes ?? [],
    equipment: content.equipment ?? [],
  };
}

type LooseEquipment = {
  manufacturing_process?: string | null;
  equipment_type?: string | null;
  make?: string | null;
  model?: string | null;
};

type LooseContact = {
  website?: string | null;
  contact?: {
    email?: string | null;
    landline?: string | null;
    mobile?: string | null;
  } | null;
};

function processOf(equipment: LooseEquipment): string {
  return equipment.manufacturing_process || equipment.equipment_type || "";
}

/** The form has one phone field, so write back to the number it showed. */
function phoneField(channels: LooseContact["contact"]): "landline" | "mobile" {
  return channels?.mobile && !channels.landline ? "mobile" : "landline";
}

type LooseFacility = {
  id?: string;
  name?: string;
  facility_status?: string | null;
  access_type?: string | null;
  description?: string | null;
  opening_hours?: string | null;
  location?: {
    city?: string | null;
    country?: string | null;
    region?: string | null;
    address?: {
      city?: string | null;
      country?: string | null;
      region?: string | null;
      street?: string | null;
    } | null;
  } | null;
  manufacturing_processes?: string[];
  equipment?: LooseEquipment[];
  contact?: LooseContact | null;
};

export function facilityToForm(
  facility: LooseFacility,
  taxonomy: TaxonomyProcess[],
): FacilityFormState {
  const byId = new Map(taxonomy.map((p) => [p.canonical_id, p]));
  const processes = facility.manufacturing_processes ?? [];
  const selectedParents = new Set<string>();
  const selectedSubtypes = new Set<string>();

  for (const pid of processes) {
    const node = byId.get(pid);
    if (!node) {
      selectedParents.add(pid);
      continue;
    }
    if (node.parent) {
      selectedSubtypes.add(pid);
      selectedParents.add(node.parent);
    } else {
      selectedParents.add(pid);
    }
  }

  const addr = facility.location?.address;
  const channels = facility.contact?.contact;
  return {
    ...emptyFacilityForm(),
    name: facility.name ?? "",
    facilityStatus: asStatus(facility.facility_status),
    accessType: asAccess(facility.access_type),
    description: facility.description ?? "",
    city: addr?.city ?? facility.location?.city ?? "",
    region: addr?.region ?? facility.location?.region ?? "",
    country: addr?.country ?? facility.location?.country ?? "",
    street: addr?.street ?? "",
    selectedParents: Array.from(selectedParents),
    selectedSubtypes: Array.from(selectedSubtypes),
    openingHours: facility.opening_hours ?? "",
    contactEmail: channels?.email ?? "",
    contactPhone: channels?.[phoneField(channels)] ?? "",
    contactUrl: facility.contact?.website ?? "",
    storedContact: facility.contact ?? undefined,
    equipment: (facility.equipment ?? []).map((e) => ({
      processId: processOf(e),
      make: e.make ?? "",
      model: e.model ?? "",
      stored: e,
    })),
  };
}

export function importJsonToForm(
  text: string,
  taxonomy: TaxonomyProcess[],
): { form: FacilityFormState | null; error: string | null } {
  let parsed: unknown;
  try {
    parsed = JSON.parse(text);
  } catch {
    return { form: null, error: "Invalid JSON." };
  }
  if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
    return { form: null, error: "JSON must be an object." };
  }
  return { form: facilityToForm(parsed as LooseFacility, taxonomy), error: null };
}
