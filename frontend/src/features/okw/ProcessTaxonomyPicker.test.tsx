import { useState } from "react";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { ProcessTaxonomyPicker } from "./ProcessTaxonomyPicker";
import type { TaxonomyProcess } from "./facilityFormModel";

const TAXONOMY: TaxonomyProcess[] = [
  {
    canonical_id: "3d_printing",
    display_name: "3D Printing",
    parent: null,
    children: ["3d_printing_fdm", "3d_printing_resin"],
  },
  {
    canonical_id: "3d_printing_fdm",
    display_name: "FDM 3D Printing",
    parent: "3d_printing",
    children: [],
  },
  {
    canonical_id: "3d_printing_resin",
    display_name: "Resin 3D Printing",
    parent: "3d_printing",
    children: ["3d_printing_sla"],
  },
  {
    canonical_id: "3d_printing_sla",
    display_name: "SLA 3D Printing",
    parent: "3d_printing_resin",
    children: [],
  },
  {
    canonical_id: "cnc_machining",
    display_name: "CNC Machining",
    parent: null,
    children: [],
  },
];

function Picker({ initial = [] }: { initial?: string[] }) {
  const [selected, setSelected] = useState(initial);
  return (
    <ProcessTaxonomyPicker
      taxonomy={TAXONOMY}
      selected={selected}
      onChange={setSelected}
    />
  );
}

const box = (name: string) => screen.queryByRole("checkbox", { name });

describe("ProcessTaxonomyPicker", () => {
  it("opens one level at a time, down to the third", async () => {
    const user = userEvent.setup();
    render(<Picker />);
    expect(box("Resin 3D Printing")).not.toBeInTheDocument();

    await user.click(box("3D Printing")!);
    expect(box("Resin 3D Printing")).not.toBeChecked();
    expect(box("SLA 3D Printing")).not.toBeInTheDocument();

    await user.click(box("Resin 3D Printing")!);
    await user.click(box("SLA 3D Printing")!);
    for (const name of ["3D Printing", "Resin 3D Printing", "SLA 3D Printing"]) {
      expect(box(name)).toBeChecked();
    }
  });

  it("clears everything below a process when it is unticked", async () => {
    const user = userEvent.setup();
    render(
      <Picker
        initial={[
          "3d_printing",
          "3d_printing_resin",
          "3d_printing_sla",
          "cnc_machining",
        ]}
      />,
    );
    await user.click(box("3D Printing")!);
    expect(box("CNC Machining")).toBeChecked();

    await user.click(box("3D Printing")!);
    expect(box("Resin 3D Printing")).not.toBeChecked();
    expect(box("SLA 3D Printing")).not.toBeInTheDocument();
  });

  it("keeps the levels above when a third-level process is unticked", async () => {
    const user = userEvent.setup();
    render(
      <Picker
        initial={["3d_printing", "3d_printing_resin", "3d_printing_sla"]}
      />,
    );
    await user.click(box("SLA 3D Printing")!);
    expect(box("SLA 3D Printing")).not.toBeChecked();
    expect(box("Resin 3D Printing")).toBeChecked();
  });
});
