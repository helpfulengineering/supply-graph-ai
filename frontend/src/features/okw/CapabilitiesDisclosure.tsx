"use client";

import { useState } from "react";
import type { OkwFacility } from "@/types/okw";
import { Button } from "@/components/ui/button";
import { PANEL, PANEL_BODY } from "@/components/ui/surface";
import { BODY_MUTED, CARD_TITLE } from "@/components/ui/typography";
import { cn } from "@/lib/utils";
import { useProcesses } from "./useProcesses";

/**
 * What matching sees this facility as able to do.
 *
 * The mirror of the design page's Requirements panel, and the other half of
 * explaining a match: between them they say what was asked for and what was
 * offered, which is the pair a reader needs when the answer surprised them.
 *
 * The node works this out from the whole record. Reading it off the record in
 * the page would miss the machines the viewer may not see.
 */
export function CapabilitiesDisclosure({
  facility,
}: {
  facility: OkwFacility;
}) {
  const [open, setOpen] = useState(false);
  const { label } = useProcesses();
  const processes = facility.effective_processes ?? [];

  return (
    <section aria-labelledby="capabilities" className={cn(PANEL, PANEL_BODY)}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id="capabilities" className={CARD_TITLE}>
          Capabilities
        </h2>
        <Button variant="outline" size="sm" onClick={() => setOpen((v) => !v)}>
          {open ? "Hide" : "What does matching see?"}
        </Button>
      </div>

      {open &&
        (processes.length === 0 ? (
          <p className={cn(BODY_MUTED, "mt-3")}>
            Matching finds no known process here, so this facility is unlikely
            to match any design. Usually no process is listed, or no machine is
            operational.
          </p>
        ) : (
          <ul className="mt-3 space-y-1">
            {processes.map((process) => (
              <li key={process} className="text-sm text-foreground">
                {label(process)}
              </li>
            ))}
          </ul>
        ))}
    </section>
  );
}
