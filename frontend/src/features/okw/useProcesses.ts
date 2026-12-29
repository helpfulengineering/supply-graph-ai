import { useQuery } from "@tanstack/react-query";
import { fetchProcessTaxonomy } from "../../api/ohm/taxonomy";
import type { SizeCheck, TaxonomyProcess } from "./facilityFormModel";
import { humanizeProcess } from "./processDisplay";

const NONE: TaxonomyProcess[] = [];

/** The process list, and how to show or measure one of its processes. */
export function useProcesses() {
  const { data: taxonomy = NONE } = useQuery({
    queryKey: ["taxonomy", "processes"],
    queryFn: fetchProcessTaxonomy,
    staleTime: 60_000,
  });
  const find = (id: string | undefined) =>
    taxonomy.find((p) => p.canonical_id === id);
  return {
    taxonomy,
    label: (id: string) => find(id)?.display_name ?? humanizeProcess(id),
    sizeCheck: (id: string | undefined): SizeCheck =>
      find(id)?.size_check ?? "none",
  };
}
