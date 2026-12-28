import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { machinesFixture } from "../../test/fixtures";
import { server } from "../../test/msw/server";
import { MachinesView } from "./MachinesView";

vi.mock("../../context/AuthContext", () => ({
  useAuth: () => ({ hasWrite: true, reportAuthFailure: vi.fn() }),
}));

const MACHINES = "*/v1/api/okw/okw-1/machines";

/** The node's answer to a change. */
const change = (extra: object = {}) => ({
  machines: [],
  summary: "",
  revision: "facility-r2",
  narrowed_processes: [],
  leftover_declarations: [],
  ...extra,
});

/** Answers `method path` with `answer`, and records the bodies it was sent. */
function answers(
  method: "post" | "put" | "patch" | "delete",
  path: string,
  answer: object,
  status = 200,
) {
  const sent: unknown[] = [];
  server.use(
    http[method](path, async ({ request }) => {
      const text = await request.text();
      sent.push(text ? JSON.parse(text) : new URL(request.url).search);
      return HttpResponse.json(answer as never, { status });
    }),
  );
  return sent;
}

const listed = (list: object) =>
  server.use(http.get(MACHINES, () => HttpResponse.json(list)));

function renderPage() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  render(
    <QueryClientProvider client={client}>
      <MachinesView id="okw-1" />
    </QueryClientProvider>,
  );
  return userEvent.setup();
}

const button = (name: string | RegExp) => screen.findByRole("button", { name });
const click = async (
  user: ReturnType<typeof userEvent.setup>,
  name: string | RegExp,
) => user.click(await button(name));

const draft = (extra: object = {}) => ({
  machine: {},
  errors: [],
  warnings: [],
  missing: [],
  summary: "Will match: Laser Cutting.",
  narrowed_processes: [],
  ...extra,
});

async function fillIn(user: ReturnType<typeof userEvent.setup>) {
  await click(user, "Register a machine");
  await screen.findByRole("option", { name: /Laser Cutting/ });
  await user.selectOptions(
    screen.getByLabelText(/What it does/),
    "laser_cutting",
  );
  await user.type(screen.getByLabelText("Name"), "Big laser");
}

describe("the list", () => {
  it("shows retired machines only when asked", async () => {
    const user = renderPage();
    await screen.findByRole("heading", { name: "Trotec LS-1630" });
    expect(screen.queryByText("Old laser")).not.toBeInTheDocument();
    await user.click(screen.getByLabelText("Show retired machines (1)"));
    expect(screen.getByText("Old laser")).toBeInTheDocument();
    expect(screen.getByText("Replaced by Trotec LS-1630")).toBeInTheDocument();
  });

  it("groups identical machines, and still reaches each one", async () => {
    const [first] = machinesFixture.machines;
    listed({
      ...machinesFixture,
      machines: ["a", "b"].map((id) => ({
        machine: { ...first.machine, id, serial_number: `SN-${id}` },
        revision: id,
      })),
    });
    renderPage();
    await screen.findByRole("heading", { name: "Trotec LS-1630 × 2" });
    expect(screen.getByText("Serial number SN-a")).toBeInTheDocument();
    expect(screen.getAllByText("Edit")).toHaveLength(2);
  });

  it("gives a reader no controls", async () => {
    listed({ ...machinesFixture, revision: null });
    renderPage();
    await screen.findByRole("heading", { name: "Trotec LS-1630" });
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
  });

  it("says when the facility hides its machines", async () => {
    listed({ machines: [], inventory_hidden: true, revision: null });
    renderPage();
    expect(
      await screen.findByText("This facility does not show you its machines"),
    ).toBeInTheDocument();
    expect(
      screen.queryByText("No machines registered"),
    ).not.toBeInTheDocument();
  });
});

describe("registering", () => {
  beforeEach(() => {
    answers("post", `${MACHINES}/draft`, draft());
  });

  it("asks for the sizes the process compares, and sends inches as mm", async () => {
    const drafts = answers("post", `${MACHINES}/draft`, draft());
    const sent = answers("post", MACHINES, change(), 201);
    const user = renderPage();
    await fillIn(user);
    expect(screen.queryByLabelText(/Height/)).not.toBeInTheDocument();
    await user.click(screen.getByText("inches"));
    await user.type(screen.getByLabelText("Length (in)"), "12");
    await click(user, "Review");

    expect(
      await screen.findByText("Will match: Laser Cutting."),
    ).toBeInTheDocument();
    expect(sent).toHaveLength(0);
    await click(user, "Register");

    await waitFor(() => expect(sent).toHaveLength(1));
    expect(sent[0]).toEqual({
      machines: [
        {
          manufacturing_process: "laser_cutting",
          name: "Big laser",
          x_travel: 304.8,
          source: { kind: "manual" },
          status: "operational",
          count: 1,
        },
      ],
      expected_revision: "facility-r1",
    });
    expect(drafts).toEqual([(sent[0] as { machines: unknown[] }).machines[0]]);
    expect(
      await screen.findByRole("heading", { name: "Registered." }),
    ).toHaveFocus();
  });

  it("keeps the form, with the reasons, when the draft has errors", async () => {
    answers(
      "post",
      `${MACHINES}/draft`,
      draft({ errors: [{ field: "x_travel", message: "must be more than 0" }] }),
    );
    const user = renderPage();
    await fillIn(user);
    await click(user, "Review");
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Length: must be more than 0",
    );
    expect(screen.getByLabelText("Name")).toHaveValue("Big laser");
  });

  it("goes back to the form with everything still filled in", async () => {
    const user = renderPage();
    await fillIn(user);
    await click(user, "Review");
    await click(user, "Back");
    expect(await screen.findByLabelText("Name")).toHaveValue("Big laser");
  });

  it("explains which declared processes the machines now answer for", async () => {
    answers(
      "post",
      MACHINES,
      change({ narrowed_processes: ["laser_cutting"] }),
      201,
    );
    const user = renderPage();
    await fillIn(user);
    await click(user, "Review");
    await click(user, "Register");
    expect(
      await screen.findByText(/also lists Laser Cutting as something it does/),
    ).toBeInTheDocument();
  });
});

describe("changing a machine", () => {
  it("changes the status, with the revision that was read", async () => {
    const sent = answers("put", `${MACHINES}/machine-1/status`, change());
    const user = renderPage();
    await click(user, "Change status: Trotec LS-1630");
    await user.selectOptions(screen.getByLabelText("Status"), "down");
    await user.type(screen.getByLabelText(/Expected back/), "2027-02-01");
    await click(user, "Save status");
    await waitFor(() =>
      expect(sent).toEqual([
        {
          status: "down",
          expected_return: "2027-02-01",
          expected_revision: "machine-1-r1",
        },
      ]),
    );
    expect(
      await screen.findByText("Trotec LS-1630 is now down."),
    ).toBeInTheDocument();
  });

  it("keeps the revision it was opened with, and explains a conflict", async () => {
    const sent = answers(
      "patch",
      `${MACHINES}/machine-1`,
      { detail: "changed" },
      412,
    );
    const user = renderPage();
    await click(user, "Edit: Trotec LS-1630");
    await user.type(screen.getByLabelText("Name"), "Laser");
    // The refusal loads the list again, now with a newer revision.
    listed({
      ...machinesFixture,
      machines: machinesFixture.machines.map((v) => ({ ...v, revision: "r2" })),
    });
    await click(user, "Save");
    expect(await screen.findByRole("alert")).toHaveTextContent(
      /Someone changed this/,
    );
    await click(user, "Save");
    await waitFor(() => expect(sent).toHaveLength(2));
    const edit = { name: "Laser", expected_revision: "machine-1-r1" };
    expect(sent).toEqual([edit, edit]);
  });

  it("replaces a machine through the same review", async () => {
    answers("post", `${MACHINES}/draft`, draft());
    const sent = answers(
      "post",
      `${MACHINES}/machine-1/replace`,
      change(),
      201,
    );
    const user = renderPage();
    await click(user, "Replace: Trotec LS-1630");
    await user.type(screen.getByLabelText("Name"), "New laser");
    await click(user, "Review");
    expect(
      await screen.findByText("Trotec LS-1630 will be retired."),
    ).toBeInTheDocument();
    await click(user, "Register");
    await waitFor(() => expect(sent).toHaveLength(1));
    expect(sent[0]).toMatchObject({
      machine: { name: "New laser", manufacturing_process: "laser_cutting" },
      expected_revision: "machine-1-r1",
    });
  });

  it("splits an entry that stands for several", async () => {
    const [first] = machinesFixture.machines;
    listed({
      ...machinesFixture,
      machines: [{ ...first, machine: { ...first.machine, quantity: 3 } }],
    });
    const sent = answers("post", `${MACHINES}/machine-1/split`, change());
    const user = renderPage();
    expect(
      await screen.findByRole("heading", { name: "Trotec LS-1630 × 3" }),
    ).toBeInTheDocument();
    expect(screen.queryByText("Replace")).not.toBeInTheDocument();
    await click(user, "Split into 3: Trotec LS-1630");
    await waitFor(() =>
      expect(sent).toEqual([{ expected_revision: "machine-1-r1" }]),
    );
  });

  it("de-registers only after a yes, then asks about what is left", async () => {
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
    const sent = answers(
      "delete",
      `${MACHINES}/machine-1`,
      change({ leftover_declarations: ["laser_cutting", "3d_printing"] }),
    );
    const removed = answers(
      "post",
      "*/v1/api/okw/okw-1/declared-processes/remove",
      change({ revision: "facility-r3" }),
    );
    const user = renderPage();
    await click(user, "De-register: Trotec LS-1630");
    expect(sent).toHaveLength(0);
    confirm.mockReturnValue(true);
    await click(user, "De-register: Trotec LS-1630");
    await waitFor(() =>
      expect(sent).toEqual(["?expected_revision=machine-1-r1"]),
    );

    const notice = await screen.findByRole("status");
    expect(notice).toHaveTextContent(
      /Can you still do this without the machine/,
    );
    await user.click(
      within(notice).getByRole("button", { name: "No, remove Laser Cutting" }),
    );
    await waitFor(() =>
      expect(removed).toEqual([
        { processes: ["laser_cutting"], expected_revision: "facility-r2" },
      ]),
    );
    // The first answer changed the facility, so the second needs its revision.
    await user.click(
      await within(notice).findByRole("button", {
        name: "No, remove 3D Printing",
      }),
    );
    await waitFor(() =>
      expect(removed[1]).toEqual({
        processes: ["3d_printing"],
        expected_revision: "facility-r3",
      }),
    );
    await waitFor(() =>
      expect(notice).not.toHaveTextContent(/Can you still do this/),
    );
  });

  it("leaves the declaration alone when the answer is yes", async () => {
    vi.spyOn(window, "confirm").mockReturnValue(true);
    answers(
      "delete",
      `${MACHINES}/machine-1`,
      change({ leftover_declarations: ["laser_cutting"] }),
    );
    const removed = answers(
      "post",
      "*/v1/api/okw/okw-1/declared-processes/remove",
      change(),
    );
    const user = renderPage();
    await click(user, "De-register: Trotec LS-1630");
    await click(user, "Yes, keep Laser Cutting");
    expect(screen.queryByText(/Can you still do this/)).not.toBeInTheDocument();
    expect(removed).toHaveLength(0);
  });
});
