import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { server } from "../../test/msw/server";
import { FacilityForm } from "./FacilityForm";

const authState = { hasWrite: true };
const reportAuthFailure = vi.fn();

vi.mock("../../context/AuthContext", () => ({
  useAuth: () => ({
    hasWrite: authState.hasWrite,
    reportAuthFailure,
  }),
}));

import { mockRouter } from "../../test/nextNavigation";

function renderForm(mode: "create" | "edit" = "create") {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <FacilityForm
        mode={mode}
        facilityId={mode === "edit" ? "okw-1" : undefined}
        initialFacility={
          mode === "edit"
            ? {
                id: "okw-1",
                name: "Laser Fab Lab",
                facility_status: "Active",
                access_type: "Membership",
                location: {
                  city: "Austin",
                  country: "US",
                  address: { city: "Austin", country: "US", region: "TX" },
                },
                manufacturing_processes: ["laser_cutting"],
              }
            : undefined
        }
      />
    </QueryClientProvider>,
  );
}

describe("FacilityForm", () => {
  beforeEach(() => {
    authState.hasWrite = true;
    reportAuthFailure.mockClear();
    mockRouter.push.mockClear();
  });

  it("disables save and shows write-gate when user lacks write", async () => {
    authState.hasWrite = false;
    renderForm("create");
    expect(
      await screen.findByText(/need an account to save a facility/i),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: /Create facility/i }),
    ).toBeDisabled();
  });

  it("validates then creates and navigates to detail", async () => {
    const user = userEvent.setup();
    let validateBody: unknown;
    let createBody: unknown;
    server.use(
      http.post("*/v1/api/okw/validate", async ({ request }) => {
        validateBody = await request.json();
        return HttpResponse.json({
          is_valid: true,
          score: 1,
          errors: [],
          warnings: [],
          suggestions: [],
        });
      }),
      http.post("*/v1/api/okw/create", async ({ request }) => {
        createBody = await request.json();
        return HttpResponse.json(
          {
            success: true,
            message: "created",
            okw: { id: "okw-created", name: "Test Lab" },
          },
          { status: 201 },
        );
      }),
    );

    renderForm("create");
    await screen.findByLabelText(/3D Printing/i);

    await user.type(screen.getByLabelText(/^Name/i), "Test Lab");
    await user.type(screen.getByLabelText(/^City/i), "Austin");
    await user.type(screen.getByLabelText(/^Country/i), "US");
    await user.click(screen.getByLabelText(/3D Printing/i));
    await user.click(screen.getByRole("button", { name: /Create facility/i }));

    await waitFor(() => {
      expect(validateBody).toBeTruthy();
      expect(createBody).toBeTruthy();
      expect(mockRouter.push).toHaveBeenCalledWith(
        "/facilities/okw-created?created=1",
      );
    });

    const content = (validateBody as { content: Record<string, unknown> })
      .content;
    expect(content.name).toBe("Test Lab");
    expect(content.manufacturing_processes).toContain("3d_printing");
  });

  it("blocks save when validation fails", async () => {
    const user = userEvent.setup();
    const createSpy = vi.fn();
    server.use(
      http.post("*/v1/api/okw/validate", () =>
        HttpResponse.json({
          is_valid: false,
          score: 0.2,
          errors: [{ message: "location incomplete" }],
          warnings: [],
          suggestions: [],
        }),
      ),
      http.post("*/v1/api/okw/create", () => {
        createSpy();
        return HttpResponse.json({ okw: { id: "x" } }, { status: 201 });
      }),
    );

    renderForm("create");
    await screen.findByLabelText(/Laser Cutting/i);
    await user.type(screen.getByLabelText(/^Name/i), "Bad Lab");
    await user.type(screen.getByLabelText(/^City/i), "Austin");
    await user.type(screen.getByLabelText(/^Country/i), "US");
    await user.click(screen.getByRole("button", { name: /Create facility/i }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      /Validation failed/i,
    );
    expect(createSpy).not.toHaveBeenCalled();
    expect(mockRouter.push).not.toHaveBeenCalled();
  });

  it("picks an affiliation and can save without it when the grant has lapsed", async () => {
    const user = userEvent.setup();
    const organisations: Array<string | null> = [];
    server.use(
      http.get("*/v1/api/identity/affiliations", () =>
        HttpResponse.json([
          {
            space_did: "did:key:zFab",
            display_name: "FabLab",
            expires_at: "2026-12-01T00:00:00Z",
          },
        ]),
      ),
      http.post("*/v1/api/okw/validate", () =>
        HttpResponse.json({
          is_valid: true,
          score: 1,
          errors: [],
          warnings: [],
          suggestions: [],
        }),
      ),
      http.post("*/v1/api/okw/create", ({ request }) => {
        organisations.push(
          new URL(request.url).searchParams.get("on_behalf_of"),
        );
        if (organisations.length === 1) {
          return HttpResponse.json(
            {
              detail:
                "You are not yet affiliated with that organisation. Attribution can be added later.",
            },
            { status: 403 },
          );
        }
        return HttpResponse.json(
          {
            success: true,
            message: "created",
            okw: { id: "okw-created", name: "Test Lab" },
          },
          { status: 201 },
        );
      }),
    );

    renderForm("create");
    expect(
      await screen.findByRole("option", { name: "FabLab" }),
    ).toBeInTheDocument();
    expect(screen.queryByPlaceholderText("space DID")).not.toBeInTheDocument();

    await user.type(screen.getByLabelText(/^Name/i), "Test Lab");
    await user.type(screen.getByLabelText(/^City/i), "Austin");
    await user.type(screen.getByLabelText(/^Country/i), "US");
    await user.click(screen.getByLabelText(/3D Printing/i));
    await user.selectOptions(
      screen.getByRole("combobox", { name: /on behalf of/i }),
      "did:key:zFab",
    );
    await user.click(screen.getByRole("button", { name: /Create facility/i }));

    await user.click(
      await screen.findByRole("button", { name: /Save without organisation/i }),
    );

    await waitFor(() => {
      expect(mockRouter.push).toHaveBeenCalledWith(
        "/facilities/okw-created?created=1",
      );
    });
    expect(organisations).toEqual(["did:key:zFab", null]);
  });
});
