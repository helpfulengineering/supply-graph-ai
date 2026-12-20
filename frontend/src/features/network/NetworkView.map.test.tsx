import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { server } from "../../test/msw/server";
import { mockRouter, setMockNavigation } from "../../test/nextNavigation";
import type { NetworkSpace } from "../../api/ohm/network";
import { type Area, areaToParam, makeArea } from "./area";
import { NetworkView } from "./NetworkView";

vi.mock("../../context/AuthContext", () => ({
  useAuth: () => ({ hasWrite: true }),
}));

/**
 * The real map needs Leaflet and a laid-out container, neither of which jsdom
 * has. What the list under the map depends on is one contract — the map hands
 * back the spaces it currently frames — so the double is a button that reports
 * a region, which is what panning does. The same goes for drawing: the map
 * reports the box it drew, and is told which box to show.
 */
vi.mock("./NetworkMapLazy", () => ({
  NetworkMap: ({
    spaces,
    area,
    onVisibleChange,
    onAreaChange,
  }: {
    spaces: NetworkSpace[];
    area?: Area | null;
    onVisibleChange?: (visible: NetworkSpace[]) => void;
    onAreaChange?: (area: Area | null) => void;
  }) => (
    <>
      <output data-testid="map-area">{area ? areaToParam(area) : ""}</output>
      <button
        type="button"
        onClick={() => onAreaChange?.(makeArea(52.4, 13.2, 52.6, 13.6))}
      >
        draw around Berlin
      </button>
      <button
        type="button"
        onClick={() => onAreaChange?.(makeArea(0, -30, 2, -28))}
      >
        draw around the ocean
      </button>
      <button
        type="button"
        onClick={() =>
          onVisibleChange?.(spaces.filter((s) => s.city === "Berlin"))
        }
      >
        pan to Berlin
      </button>
      <button type="button" onClick={() => onVisibleChange?.([])}>
        pan to the ocean
      </button>
    </>
  ),
}));

function space(overrides: Partial<NetworkSpace>): NetworkSpace {
  return {
    id: "s1",
    name: "A space",
    source: "mom",
    lat: 0,
    lon: 0,
    city: null,
    region: null,
    country: null,
    status: null,
    access_type: null,
    url: null,
    visibility: null,
    ambiguous: false,
    processes: [],
    ...overrides,
  };
}

const SPACES = [
  space({
    id: "1",
    name: "Berlin Offene Werkstatt",
    city: "Berlin",
    lat: 52.52,
    lon: 13.4,
  }),
  space({
    id: "2",
    name: "schokowerkstatt",
    city: "Berlin",
    lat: 52.5,
    lon: 13.35,
  }),
  space({
    id: "3",
    name: "Lisbon Makers",
    city: "Lisbon",
    lat: 38.72,
    lon: -9.14,
  }),
];

function renderNetwork() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <NetworkView />
    </QueryClientProvider>,
  );
}

describe("NetworkView map view", () => {
  beforeEach(() => {
    server.use(
      http.get("*/v1/api/okw/spaces", () =>
        HttpResponse.json({
          success: true,
          spaces: SPACES,
          total: SPACES.length,
          local_count: 0,
          mom_count: SPACES.length,
          dropped_no_coords: 0,
          mom_available: true,
        }),
      ),
    );
  });

  it("lists the spaces the map frames, under the map", async () => {
    const user = userEvent.setup();
    renderNetwork();

    await user.click(await screen.findByRole("radio", { name: "Map" }));
    // Before the map reports, the list is everything the filters returned.
    expect(await screen.findByText("Lisbon Makers")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "pan to Berlin" }));

    await waitFor(() =>
      expect(screen.queryByText("Lisbon Makers")).not.toBeInTheDocument(),
    );
    expect(screen.getByText("Berlin Offene Werkstatt")).toBeInTheDocument();
    expect(screen.getByText("schokowerkstatt")).toBeInTheDocument();
    expect(screen.getByText(/2 spaces in view/)).toBeInTheDocument();
  });

  it("says so when the region holds nothing, and keeps the full list in list view", async () => {
    const user = userEvent.setup();
    renderNetwork();

    await user.click(await screen.findByRole("radio", { name: "Map" }));
    await screen.findByText("Lisbon Makers");
    await user.click(screen.getByRole("button", { name: "pan to the ocean" }));

    expect(await screen.findByText(/No spaces in view/)).toBeInTheDocument();
    expect(
      screen.queryByText("Berlin Offene Werkstatt"),
    ).not.toBeInTheDocument();

    // Leaving the map is leaving the region: the list is the filters again.
    await user.click(screen.getByRole("radio", { name: "List" }));
    expect(screen.getByText("Lisbon Makers")).toBeInTheDocument();
    expect(screen.queryByText(/in view/)).not.toBeInTheDocument();
  });
});

describe("NetworkView drawn area", () => {
  beforeEach(() => {
    server.use(
      http.get("*/v1/api/okw/spaces", () =>
        HttpResponse.json({
          success: true,
          spaces: SPACES,
          total: SPACES.length,
          local_count: 0,
          mom_count: SPACES.length,
          dropped_no_coords: 0,
          mom_available: true,
        }),
      ),
    );
  });

  const BERLIN = "52.4,13.2,52.6,13.6";

  /** The `area` the page last wrote to the address, if any. */
  const writtenArea = () =>
    new URL(mockRouter.replace.mock.lastCall![0], "http://x").searchParams.get(
      "area",
    );

  async function openMap() {
    const user = userEvent.setup();
    renderNetwork();
    await user.click(await screen.findByRole("radio", { name: "Map" }));
    await screen.findByText("Lisbon Makers");
    return user;
  }

  it("lists exactly what is inside the box, and says how many", async () => {
    const user = await openMap();

    await user.click(
      screen.getByRole("button", { name: "draw around Berlin" }),
    );

    await waitFor(() =>
      expect(screen.queryByText("Lisbon Makers")).not.toBeInTheDocument(),
    );
    expect(screen.getByText("Berlin Offene Werkstatt")).toBeInTheDocument();
    expect(screen.getByText("schokowerkstatt")).toBeInTheDocument();
    expect(screen.getByText(/Area: 2 spaces/)).toBeInTheDocument();
    // The map is told which box to draw.
    expect(screen.getByTestId("map-area")).toHaveTextContent(BERLIN);
  });

  it("keeps that list when the map is panned afterwards", async () => {
    const user = await openMap();
    await user.click(
      screen.getByRole("button", { name: "draw around Berlin" }),
    );
    await screen.findByText(/Area: 2 spaces/);

    // Panning to somewhere else reports a different region. Following the
    // viewport would empty the list; a selection is not the viewport.
    await user.click(screen.getByRole("button", { name: "pan to the ocean" }));

    expect(screen.getByText("Berlin Offene Werkstatt")).toBeInTheDocument();
    expect(screen.getByText(/Area: 2 spaces/)).toBeInTheDocument();
    expect(screen.queryByText(/in view/)).not.toBeInTheDocument();
  });

  it("goes back to following the viewport once it is cleared", async () => {
    const user = await openMap();
    await user.click(
      screen.getByRole("button", { name: "draw around Berlin" }),
    );
    await user.click(screen.getByRole("button", { name: "pan to the ocean" }));

    await user.click(screen.getByRole("button", { name: /clear area/i }));

    expect(await screen.findByText(/No spaces in view/)).toBeInTheDocument();
    expect(screen.queryByText(/Area:/)).not.toBeInTheDocument();
    expect(screen.getByTestId("map-area")).toBeEmptyDOMElement();
  });

  it("says so when the box holds nothing, and keeps the chip to clear it", async () => {
    const user = await openMap();

    await user.click(
      screen.getByRole("button", { name: "draw around the ocean" }),
    );

    expect(
      await screen.findByText(/No spaces in this area/),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /clear area/i })).toBeVisible();
  });

  it("applies on top of the filters already set, not instead of them", async () => {
    const user = await openMap();
    await user.type(screen.getByLabelText(/search by name/i), "schoko");

    await user.click(
      screen.getByRole("button", { name: "draw around Berlin" }),
    );

    expect(await screen.findByText(/Area: 1 space\b/)).toBeInTheDocument();
    expect(
      screen.queryByText("Berlin Offene Werkstatt"),
    ).not.toBeInTheDocument();
  });

  it("writes the box to the address, and takes it out again when cleared", async () => {
    const user = await openMap();

    await user.click(
      screen.getByRole("button", { name: "draw around Berlin" }),
    );
    await waitFor(() => expect(writtenArea()).toBe(BERLIN));

    await user.click(screen.getByRole("button", { name: /clear area/i }));
    await waitFor(() => expect(writtenArea()).toBeNull());
  });

  it("reopens a linked box, on the map, where it can be seen", async () => {
    setMockNavigation({ search: `area=${BERLIN}` });
    renderNetwork();

    expect(await screen.findByText(/Area: 2 spaces/)).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: "Map" })).toBeChecked();
    expect(screen.queryByText("Lisbon Makers")).not.toBeInTheDocument();
  });

  it("ignores an area it cannot read, and stays in list view", async () => {
    setMockNavigation({ search: "area=somewhere-nice" });
    renderNetwork();

    expect(await screen.findByText("Lisbon Makers")).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: "List" })).toBeChecked();
    expect(screen.queryByText(/Area:/)).not.toBeInTheDocument();
  });

  it("leaves the box out of the list view and has it back on return to the map", async () => {
    const user = await openMap();
    await user.click(
      screen.getByRole("button", { name: "draw around Berlin" }),
    );
    await screen.findByText(/Area: 2 spaces/);

    await user.click(screen.getByRole("radio", { name: "List" }));
    expect(screen.getByText("Lisbon Makers")).toBeInTheDocument();
    expect(screen.queryByText(/Area:/)).not.toBeInTheDocument();

    await user.click(screen.getByRole("radio", { name: "Map" }));
    expect(await screen.findByText(/Area: 2 spaces/)).toBeInTheDocument();
    expect(screen.queryByText("Lisbon Makers")).not.toBeInTheDocument();
  });
});
