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

/** What of a part's size a machine for this process limits. */
export type SizeCheck = "box" | "sheet" | "turning" | "none";

export interface TaxonomyProcess {
  canonical_id: string;
  display_name: string;
  parent: string | null;
  children: string[];
  size_check?: SizeCheck;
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
  /** Ticked processes, each with every level above it. */
  selectedProcesses: string[];
  openingHours: string;
  contactEmail: string;
  contactPhone: string;
  contactUrl: string;
  /** The contact as loaded, whose other details the form does not show. */
  storedContact?: LooseContact;
  /** Machines from imported JSON. Once created, they have their own page. */
  equipment: unknown[];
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
    selectedProcesses: [],
    openingHours: "",
    contactEmail: "",
    contactPhone: "",
    contactUrl: "",
    equipment: [],
    author: "",
    onBehalfOf: "",
  };
}

/** A process id, then every process above it, nearest first. */
export function withAncestors(
  id: string,
  taxonomy: TaxonomyProcess[],
): string[] {
  const parent = taxonomy.find((p) => p.canonical_id === id)?.parent;
  return parent ? [id, ...withAncestors(parent, taxonomy)] : [id];
}

/** The most specific of the ticked processes: those with nothing ticked below. */
export function resolveManufacturingProcesses(
  selected: string[],
  taxonomy: TaxonomyProcess[],
): string[] {
  const above = new Set(
    selected.flatMap((id) => withAncestors(id, taxonomy).slice(1)),
  );
  return selected.filter((id) => !above.has(id)).sort();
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
    state.selectedProcesses,
    taxonomy,
  );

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

  if (state.equipment.length) content.equipment = state.equipment;

  return content;
}

/**
 * Body for PUT /api/okw/{id}. The server keeps what is left out, so a value
 * the user emptied has to be sent as null. Machines are never sent: they have
 * their own page.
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
  };
}

type LooseContact = {
  website?: string | null;
  contact?: {
    email?: string | null;
    landline?: string | null;
    mobile?: string | null;
  } | null;
};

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
  equipment?: unknown[];
  contact?: LooseContact | null;
};

export function facilityToForm(
  facility: LooseFacility,
  taxonomy: TaxonomyProcess[],
): FacilityFormState {
  const selectedProcesses = new Set(
    (facility.manufacturing_processes ?? []).flatMap((id) =>
      withAncestors(id, taxonomy),
    ),
  );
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
    selectedProcesses: Array.from(selectedProcesses),
    openingHours: facility.opening_hours ?? "",
    contactEmail: channels?.email ?? "",
    contactPhone: channels?.[phoneField(channels)] ?? "",
    contactUrl: facility.contact?.website ?? "",
    storedContact: facility.contact ?? undefined,
    equipment: facility.equipment ?? [],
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
