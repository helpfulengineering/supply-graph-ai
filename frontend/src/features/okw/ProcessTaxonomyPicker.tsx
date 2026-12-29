import { withAncestors, type TaxonomyProcess } from "./facilityFormModel";
import { CHECKBOX } from "../../components/ui/field";
import { cn } from "@/lib/utils";

interface Props {
  taxonomy: TaxonomyProcess[];
  /** Ticked processes, each with every level above it. */
  selected: string[];
  onChange: (selected: string[]) => void;
  disabled?: boolean;
}

export function ProcessTaxonomyPicker(props: Props) {
  if (!props.taxonomy.length) {
    return (
      <p className="text-sm text-muted-foreground">No processes in taxonomy.</p>
    );
  }
  return (
    <ul className="space-y-3 text-sm" aria-label="Manufacturing processes">
      <ProcessLevel {...props} parent={null} />
    </ul>
  );
}

/** One level of the tree. A ticked process shows the level below it. */
function ProcessLevel({
  parent,
  ...props
}: Props & { parent: string | null }) {
  const { taxonomy, selected, onChange, disabled } = props;

  const toggle = (id: string) =>
    onChange(
      selected.includes(id)
        ? selected.filter((s) => !withAncestors(s, taxonomy).includes(id))
        : [...new Set([...selected, ...withAncestors(id, taxonomy)])],
    );

  return taxonomy
    .filter((p) => p.parent === parent)
    .sort((a, b) => a.display_name.localeCompare(b.display_name))
    .map(({ canonical_id: id, display_name, children }) => (
      <li key={id}>
        <label className="flex items-start gap-2 text-foreground">
          <input
            type="checkbox"
            className={cn(CHECKBOX, "mt-0.5")}
            checked={selected.includes(id)}
            disabled={disabled}
            onChange={() => toggle(id)}
          />
          <span className={cn(!parent && "font-medium")}>{display_name}</span>
        </label>
        {selected.includes(id) && children.length > 0 && (
          <ul className="mt-2 ml-6 space-y-1.5 border-l border-border pl-3">
            <ProcessLevel {...props} parent={id} />
          </ul>
        )}
      </li>
    ));
}
