import { describe, expect, it } from "vitest";
import type { Machine } from "../../api/ohm/machines";
import {
  fieldLabel,
  formToChanges,
  formToMachine,
  groupIdentical,
  machineName,
  machineToForm,
  processTree,
  sizeText,
  switchUnit,
} from "./machineModel";

const LASER: Machine = {
  id: "m1",
  name: "Laser",
  manufacturing_process: "laser_cutting",
  x_travel: 304.8,
  y_travel: 1000,
  z_travel: 5,
  materials_worked: [
    { material_type: "acrylic", max_thickness: 10 } as { material_type: string },
  ],
};

describe("showing machines", () => {
  it("names a machine by name, then make and model, then type", () => {
    expect(machineName(LASER)).toBe("Laser");
    expect(machineName({ id: "a", make: "Haas", model: "VF-2" })).toBe(
      "Haas VF-2",
    );
    expect(machineName({ id: "a", equipment_type: "laser_cutter" })).toBe(
      "laser cutter",
    );
  });

  it("writes the size it knows, and marks a side it does not", () => {
    expect(sizeText({ id: "a", x_travel: 10, y_travel: 20 }, "box")).toBe(
      "10 × 20 × ? mm",
    );
    expect(sizeText({ id: "a", turning_capacity: 250 }, "turning")).toBe(
      "250 mm across, ? mm long",
    );
    expect(sizeText({ id: "a", x_travel: 10 }, "sheet")).toBe("10 × ? mm");
    expect(sizeText({ id: "a" }, "box")).toBeNull();
  });

  it("groups machines that differ only in what is theirs alone", () => {
    const views = [
      { ...LASER, serial_number: "1" },
      { ...LASER, id: "m2", serial_number: "2" },
      { ...LASER, id: "m3", status: "down" as const },
    ].map((machine) => ({ machine }));
    expect(
      groupIdentical(views).map((g) => g.map((v) => v.machine.id)),
    ).toEqual([["m1", "m2"], ["m3"]]);
  });

  it("lists processes under their parents", () => {
    const process = (canonical_id: string, parent: string | null) => ({
      canonical_id,
      parent,
      display_name: canonical_id,
      children: [],
      aliases: [],
    });
    expect(
      processTree([
        process("fdm", "printing"),
        process("printing", null),
        process("cutting", null),
      ]).map((p) => [p.canonical_id, p.depth]),
    ).toEqual([
      ["cutting", 0],
      ["printing", 0],
      ["fdm", 1],
    ]);
  });

  it("reads the field name out of the node's path", () => {
    expect(fieldLabel("machines[0].x_travel")).toBe("Length");
    expect(fieldLabel("some_field")).toBe("some field");
  });
});

describe("the form", () => {
  it("sends inches as mm, and only the sizes the process compares", () => {
    const form = {
      ...machineToForm(),
      process: "laser_cutting",
      name: " Laser ",
      unit: "in" as const,
      sizes: { ...machineToForm().sizes, x_travel: "12", z_travel: "3" },
    };
    expect(formToMachine(form, "sheet")).toEqual({
      manufacturing_process: "laser_cutting",
      name: "Laser",
      x_travel: 304.8,
      source: { kind: "manual" },
      status: "operational",
      count: 1,
    });
  });

  it("sends the return date only while the machine is down", () => {
    const form = { ...machineToForm(), expectedReturn: "2027-02-01" };
    expect(formToMachine(form, "none")).not.toHaveProperty("expected_return");
    expect(formToMachine({ ...form, status: "down" }, "none")).toMatchObject({
      status: "down",
      expected_return: "2027-02-01",
    });
  });

  it("converts a stored size, and keeps a number just typed", () => {
    const form = machineToForm(LASER);
    form.sizes.y_travel = "24";
    expect(switchUnit(form, "in", LASER).sizes).toMatchObject({
      x_travel: "12",
      y_travel: "24",
    });
  });

  it("sends nothing when nothing was changed, in either unit", () => {
    const form = machineToForm(LASER);
    expect(formToChanges(form, LASER, "sheet")).toEqual({});
    expect(
      formToChanges(switchUnit(form, "in", LASER), LASER, "sheet"),
    ).toEqual({});
  });

  it("sends only what was changed, and null for what was emptied", () => {
    const form = { ...machineToForm(LASER), name: "", make: "Trotec" };
    form.sizes.x_travel = "400";
    form.materials = "acrylic, plywood";
    expect(formToChanges(form, LASER, "sheet")).toEqual({
      name: null,
      make: "Trotec",
      x_travel: 400,
      materials_worked: [
        { material_type: "acrylic", max_thickness: 10 },
        { material_type: "plywood" },
      ],
    });
  });
});
