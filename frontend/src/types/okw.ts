/** OKW facility view types (subset of the facility payload the catalog renders). */
import type { Machine } from "../api/ohm/machines";

export interface OkwAddress {
  city?: string | null;
  region?: string | null;
  country?: string | null;
}

export interface OkwLocation {
  address?: OkwAddress | null;
  city?: string | null;
  country?: string | null;
}

export interface OkwFacility {
  id: string;
  name: string;
  location: OkwLocation | null;
  manufacturing_processes: string[];
  access_type: string | null;
  facility_status: string | null;
  description: string | null;
  equipment?: Machine[];
  /** True when the facility does not show the viewer its machines. */
  inventory_hidden?: boolean;
  /** What it can do now, by its machines and what it declares. */
  effective_processes?: string[];
  /** Only for the account that created the facility. */
  revision?: string | null;
  certifications?: string[];
}
