import { describe, expect, it } from "vitest";
import {
  emptyFacilityForm,
  facilityToForm,
  formClientErrors,
  formToOkwContent,
  formToUpdateBody,
  importJsonToForm,
  resolveManufacturingProcesses,
  type TaxonomyProcess,
} from "./facilityFormModel";

const TAXONOMY: TaxonomyProcess[] = [
  { canonical_id: "3d_printing", display_name: "3D Printing", parent: null, children: ["3d_printing_fdm", "3d_printing_resin"] },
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
  { canonical_id: "cnc_machining", display_name: "CNC Machining", parent: null, children: ["cnc_milling"] },
  { canonical_id: "cnc_milling", display_name: "CNC Milling", parent: "cnc_machining", children: [] },
];

describe("resolveManufacturingProcesses", () => {
  it("stores parent ids when no subtypes selected", () => {
    expect(
      resolveManufacturingProcesses(["3d_printing", "cnc_machining"], TAXONOMY),
    ).toEqual(["3d_printing", "cnc_machining"]);
  });

  it("prefers subtypes over parent when subtypes are selected", () => {
    expect(
      resolveManufacturingProcesses(["3d_printing", "3d_printing_fdm"], TAXONOMY),
    ).toEqual(["3d_printing_fdm"]);
  });

  it("stores only the most specific of three levels", () => {
    expect(
      resolveManufacturingProcesses(
        ["3d_printing", "3d_printing_resin", "3d_printing_sla"],
        TAXONOMY,
      ),
    ).toEqual(["3d_printing_sla"]);
  });

  it("reopens a third-level process with its whole branch, and saves it unchanged", () => {
    const form = facilityToForm(
      { name: "Lab", manufacturing_processes: ["3d_printing_sla"] },
      TAXONOMY,
    );
    expect(new Set(form.selectedProcesses)).toEqual(
      new Set(["3d_printing", "3d_printing_resin", "3d_printing_sla"]),
    );
    expect(formToOkwContent(form, TAXONOMY).manufacturing_processes).toEqual([
      "3d_printing_sla",
    ]);
  });
});

describe("formToOkwContent", () => {
  it("maps useful fields and omits empty equipment stubs", () => {
    const state = emptyFacilityForm();
    state.name = "Test Lab";
    state.city = "Boston";
    state.country = "US";
    state.facilityStatus = "Active";
    state.accessType = "Restricted";
    state.selectedProcesses = ["3d_printing"];
    state.equipment = [
      { processId: "3d_printing", make: "", model: "" },
      { processId: "3d_printing", make: "Prusa", model: "MK4" },
    ];

    const content = formToOkwContent(state, TAXONOMY);
    expect(content.name).toBe("Test Lab");
    expect(content.facility_status).toBe("Active");
    expect(content.access_type).toBe("Restricted");
    expect(content.manufacturing_processes).toEqual(["3d_printing"]);
    expect(content.location).toMatchObject({
      city: "Boston",
      country: "US",
      address: { city: "Boston", country: "US" },
    });
    expect(content.equipment).toEqual([
      {
        equipment_type: "3d_printing",
        manufacturing_process: "3d_printing",
        make: "Prusa",
        model: "MK4",
      },
    ]);
  });

  it("includes hours and contact when set", () => {
    const state = emptyFacilityForm();
    state.name = "Lab";
    state.city = "X";
    state.country = "US";
    state.openingHours = "9-5";
    state.contactEmail = "a@b.c";
    state.contactPhone = "555";
    state.contactUrl = "https://lab.example";
    const content = formToOkwContent(state, TAXONOMY);
    expect(content.opening_hours).toBe("9-5");
    expect(content.contact).toEqual({
      website: "https://lab.example",
      contact: { email: "a@b.c", landline: "555" },
    });
  });
});

describe("formClientErrors", () => {
  it("requires name, city, and country", () => {
    const errs = formClientErrors(emptyFacilityForm());
    expect(errs).toEqual(
      expect.arrayContaining(["Name is required", "City is required", "Country is required"]),
    );
  });
});

describe("facilityToForm / importJsonToForm", () => {
  it("round-trips core fields from a facility payload", () => {
    const form = facilityToForm(
      {
        id: "okw-1",
        name: "Laser Fab Lab",
        facility_status: "Active",
        access_type: "Membership",
        description: "A lab",
        location: { city: "Austin", country: "US", address: { city: "Austin", country: "US" } },
        manufacturing_processes: ["3d_printing_fdm", "cnc_machining"],
        equipment: [{ manufacturing_process: "cnc_machining", make: "Haas", model: "VF-2" }],
        opening_hours: "10-6",
      },
      TAXONOMY,
    );
    expect(form.name).toBe("Laser Fab Lab");
    expect(form.selectedProcesses).toContain("3d_printing_fdm");
    expect(form.selectedProcesses).toContain("3d_printing");
    expect(form.selectedProcesses).toContain("cnc_machining");
    expect(form.equipment).toMatchObject([
      { processId: "cnc_machining", make: "Haas", model: "VF-2" },
    ]);
  });

  it("imports JSON object into form state", () => {
    const { form, error } = importJsonToForm(
      JSON.stringify({
        name: "Imported",
        facility_status: "Planned",
        access_type: "Public",
        location: { address: { city: "Berlin", country: "DE" } },
        manufacturing_processes: ["cnc_milling"],
      }),
      TAXONOMY,
    );
    expect(error).toBeNull();
    expect(form?.name).toBe("Imported");
    expect(form?.selectedProcesses).toContain("cnc_milling");
    expect(form?.selectedProcesses).toContain("cnc_machining");
  });
});

describe("editing a facility keeps what the form does not show", () => {
  const FACILITY = {
    name: "Lab",
    facility_status: "Active",
    access_type: "Public",
    location: { city: "Austin", country: "US", region: "TX", address: { street: "1 Main St" } },
    manufacturing_processes: ["cnc_machining"],
    equipment: [
      { equipment_type: "CNC mill", manufacturing_process: "cnc_machining", serial_number: "S-1" },
      { equipment_type: "Printer", manufacturing_process: "3d_printing", make: "Prusa", bed_size: 250 },
    ],
    contact: {
      name: "Ana",
      website: "https://lab.example",
      contact: { email: "ana@lab.example", mobile: "555", whatsapp: "556" },
    },
  };

  it("sends machines and contact back unchanged when nothing was edited", () => {
    const body = formToUpdateBody(facilityToForm(FACILITY, TAXONOMY), TAXONOMY);

    expect(body.equipment).toEqual(FACILITY.equipment);
    expect(body.contact).toEqual(FACILITY.contact);
  });

  it("changes only the edited parts of a machine and a contact", () => {
    const form = facilityToForm(FACILITY, TAXONOMY);
    form.equipment[1].model = "MK4";
    form.contactEmail = "";
    form.contactPhone = "999";

    const body = formToUpdateBody(form, TAXONOMY);

    expect(body.equipment).toEqual([
      FACILITY.equipment[0],
      { ...FACILITY.equipment[1], model: "MK4" },
    ]);
    expect(body.contact).toEqual({
      name: "Ana",
      website: "https://lab.example",
      contact: { mobile: "999", whatsapp: "556" },
    });
  });

  it("clears an emptied region and street, which the server would otherwise keep", () => {
    const form = facilityToForm(FACILITY, TAXONOMY);
    form.region = "";
    form.street = "";

    expect(formToUpdateBody(form, TAXONOMY).location).toEqual({
      city: "Austin",
      country: "US",
      region: null,
      address: { city: "Austin", country: "US", region: null, street: null },
    });
  });
});
