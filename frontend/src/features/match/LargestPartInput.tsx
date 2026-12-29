"use client";

import { FIELD, HINT, LABEL } from "../../components/ui/field";
import { SegmentedControl } from "../../components/ui/SegmentedControl";
import { cn } from "@/lib/utils";
import type { LargestPartForm } from "./matchRequest";

const SIDES = [
  ["length", "Length"],
  ["width", "Width"],
  ["height", "Height"],
] as const;

/** The size to assume for this run where the design states none. */
export function LargestPartInput({
  value,
  error,
  onChange,
}: {
  value: LargestPartForm;
  error: string | null;
  onChange: (value: LargestPartForm) => void;
}) {
  return (
    <fieldset className="min-w-0 max-w-xl space-y-2">
      <legend className={LABEL}>Largest part (optional)</legend>
      <SegmentedControl
        label="Unit"
        value={value.unit}
        options={[
          { value: "mm", label: "mm" },
          { value: "in", label: "inches" },
        ]}
        onChange={(unit) => onChange({ ...value, unit })}
      />
      <div className="grid gap-3 sm:grid-cols-3">
        {SIDES.map(([side, label]) => (
          <label key={side} className={LABEL}>
            {label} ({value.unit})
            <input
              type="number"
              min="0"
              step="any"
              value={value[side]}
              onChange={(e) => onChange({ ...value, [side]: e.target.value })}
              aria-describedby="largest-part-help"
              className={cn(FIELD, "mt-1 w-full")}
            />
          </label>
        ))}
      </div>
      <p id="largest-part-help" className={HINT}>
        Used where the design does not give a part size. Machines known to be
        too small for it do not match. Without all three sides, a result may
        say “Size not verified”.
      </p>
      {error && <p className="text-xs text-warning">{error}</p>}
    </fieldset>
  );
}
