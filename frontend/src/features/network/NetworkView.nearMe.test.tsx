import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { server } from "../../test/msw/server";
import { mockRouter, setMockNavigation } from "../../test/nextNavigation";
import type { NetworkSpace } from "../../api/ohm/network";
import { type Area, areaToParam, makeArea } from "./area";
import { NetworkView } from "./NetworkView";

vi.mock("../../context/AuthContext", () => ({
  useAuth: () => ({ hasWrite: true }),
}));

/** The real map needs Leaflet; the page's side of the contract is what it is told to show. */
vi.mock("./NetworkMapLazy", () => ({
  NetworkMap: ({
    area,
    nearMe,
    onAreaChange,
  }: {
    area?: Area | null;
    nearMe?: { lat: number; lon: number; radiusKm: number } | null;
    onAreaChange?: (area: Area | null) => void;
  }) => (
    <>
      <output data-testid="map-area">{area ? areaToParam(area) : ""}</output>
      <output data-testid="map-near">
        {nearMe ? `${nearMe.lat},${nearMe.lon},${nearMe.radiusKm}` : ""}
      </output>
      <button
        type="button"
        onClick={() => onAreaChange?.(makeArea(52.4, 13.2, 52.6, 13.6))}
      >
        draw around Berlin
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

// From the reader in Berlin (52.52, 13.405): Offene Werkstatt ~0.3 km,
// schokowerkstatt ~4.3 km, Potsdam ~27 km, Lisbon ~2,300 km.
const HERE = { lat: 52.52, lon: 13.405 };
const SPACES = [
  space({ id: "3", name: "Lisbon Makers", lat: 38.72, lon: -9.14 }),
  space({ id: "4", name: "Potsdam Lab", lat: 52.39, lon: 13.06 }),
  space({ id: "2", name: "schokowerkstatt", lat: 52.5, lon: 13.35 }),
  space({ id: "1", name: "Berlin Offene Werkstatt", lat: 52.52, lon: 13.4 }),
];

function installGeolocation(accuracyM = 40, at = HERE) {
  const getCurrentPosition = vi.fn((ok: PositionCallback) =>
    ok({
      coords: { latitude: at.lat, longitude: at.lon, accuracy: accuracyM },
    } as GeolocationPosition),
  );
  Object.defineProperty(navigator, "geolocation", {
    value: { getCurrentPosition },
    configurable: true,
  });
  return getCurrentPosition;
}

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

const names = () =>
  screen.getAllByRole("heading", { level: 3 }).map((h) => h.textContent);

const nearMeButton = () => screen.findByRole("button", { name: "Near me" });

async function openNearMe() {
  const user = userEvent.setup();
  renderNetwork();
  await user.click(await nearMeButton());
  return user;
}

describe("NetworkView near me", () => {
  let requested: string[];
  const onRequest = ({ request }: { request: Request }) => {
    requested.push(request.url);
  };

  beforeEach(() => {
    requested = [];
    server.events.on("request:start", onRequest);
    vi.spyOn(navigator, "language", "get").mockReturnValue("de-DE");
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

  afterEach(() => {
    server.events.removeListener("request:start", onRequest);
    Reflect.deleteProperty(navigator, "geolocation");
    vi.restoreAllMocks();
  });

  it("offers nothing where the browser has no geolocation", async () => {
    renderNetwork();
    await screen.findByText("Lisbon Makers");
    expect(
      screen.queryByRole("button", { name: "Near me" }),
    ).not.toBeInTheDocument();
  });

  it("lists what is within 25 km, nearest first, with the distance on each card", async () => {
    installGeolocation();
    await openNearMe();

    expect(await screen.findByText(/Within 25 km of you/)).toBeInTheDocument();
    expect(names()).toEqual(["Berlin Offene Werkstatt", "schokowerkstatt"]);
    expect(screen.getByText("0.3 km away")).toBeInTheDocument();
    expect(screen.getByText("4.3 km away")).toBeInTheDocument();
  });

  it("says in plain words that the location stays in the tab", async () => {
    installGeolocation();
    renderNetwork();
    await nearMeButton();
    expect(
      screen.getByText(
        "Your location stays in this tab. It is never sent to the node or saved.",
      ),
    ).toBeInTheDocument();
  });

  it("changes the list live as the radius changes, without asking again", async () => {
    const ask = installGeolocation();
    const user = await openNearMe();
    await screen.findByText(/Within 25 km of you/);

    await user.selectOptions(screen.getByLabelText("Distance"), "50");

    expect(names()).toEqual([
      "Berlin Offene Werkstatt",
      "schokowerkstatt",
      "Potsdam Lab",
    ]);
    expect(screen.getByText(/Within 50 km of you/)).toBeInTheDocument();
    expect(ask).toHaveBeenCalledTimes(1);
  });

  it("measures in miles on request, and in kilometres where the locale says", async () => {
    installGeolocation();
    const user = await openNearMe();
    await screen.findByText(/Within 25 km of you/);

    await user.selectOptions(screen.getByLabelText("Unit"), "mi");

    expect(screen.getByText(/Within 25 mi of you/)).toBeInTheDocument();
    // 25 mi is ~40 km, which now takes in Potsdam.
    expect(names()).toContain("Potsdam Lab");
    expect(screen.getByText("0.2 mi away")).toBeInTheDocument();
  });

  it("applies on top of the filters the page already has", async () => {
    installGeolocation();
    const user = userEvent.setup();
    renderNetwork();
    await user.type(await screen.findByLabelText("Search by name"), "schoko");
    await user.click(await nearMeButton());

    expect(names()).toEqual(["schokowerkstatt"]);
  });

  it("says when nothing is that close, and still offers Clear", async () => {
    installGeolocation(40, { lat: 0, lon: -30 });
    await openNearMe();

    expect(
      await screen.findByText("No spaces within 25 km of you."),
    ).toBeInTheDocument();
    expect(screen.queryAllByRole("heading", { level: 3 })).toHaveLength(0);
    expect(
      screen.getByRole("button", { name: "Clear location" }),
    ).toBeInTheDocument();
  });

  it("forgets on Clear and offers Near me again", async () => {
    installGeolocation();
    const user = await openNearMe();
    await screen.findByText(/Within 25 km of you/);

    await user.click(screen.getByRole("button", { name: "Clear location" }));

    expect(screen.queryByText(/of you/)).not.toBeInTheDocument();
    expect(names()).toHaveLength(SPACES.length);
    expect(
      screen.getByRole("button", { name: "Near me" }),
    ).toBeInTheDocument();
  });

  it("warns when the fix is coarser than the radius", async () => {
    installGeolocation(40_000);
    await openNearMe();
    expect(
      await screen.findByText(/could only place you within about 40 km/i),
    ).toBeInTheDocument();
  });

  it("does not warn when the fix is finer than the radius", async () => {
    installGeolocation(40);
    await openNearMe();
    await screen.findByText(/Within 25 km of you/);
    expect(screen.queryByText(/could only place you/i)).not.toBeInTheDocument();
  });

  describe("on the map", () => {
    it("draws you and the radius, and lists the same spaces", async () => {
      installGeolocation();
      const user = await openNearMe();
      await screen.findByText(/Within 25 km of you/);
      await user.click(screen.getByRole("radio", { name: "Map" }));

      expect(screen.getByTestId("map-near")).toHaveTextContent(
        `${HERE.lat},${HERE.lon},25`,
      );
      expect(
        screen.getByText("Within 25 km of you: 2 spaces"),
      ).toBeInTheDocument();
      expect(names()).toEqual(["Berlin Offene Werkstatt", "schokowerkstatt"]);
    });

    it("tells the map when the radius changes, and when it ends", async () => {
      installGeolocation();
      const user = await openNearMe();
      await user.click(await screen.findByRole("radio", { name: "Map" }));

      await user.selectOptions(screen.getByLabelText("Distance"), "10");
      expect(screen.getByTestId("map-near")).toHaveTextContent(
        `${HERE.lat},${HERE.lon},10`,
      );

      await user.click(screen.getByRole("button", { name: "Clear location" }));
      expect(screen.getByTestId("map-near")).toBeEmptyDOMElement();
    });
  });

  describe("one spatial selection at a time", () => {
    it("replaces a drawn box when you press Near me", async () => {
      installGeolocation();
      const user = userEvent.setup();
      renderNetwork();
      await user.click(await screen.findByRole("radio", { name: "Map" }));
      await user.click(
        screen.getByRole("button", { name: "draw around Berlin" }),
      );
      expect(screen.getByTestId("map-area")).toHaveTextContent("52.4,13.2");

      await user.click(screen.getByRole("button", { name: "Near me" }));

      expect(screen.getByTestId("map-area")).toBeEmptyDOMElement();
      expect(
        new URL(
          mockRouter.replace.mock.lastCall![0],
          "http://x",
        ).searchParams.has("area"),
      ).toBe(false);
      expect(screen.getByText(/Within 25 km of you/)).toBeInTheDocument();
    });

    it("keeps a drawn box when location is refused", async () => {
      Object.defineProperty(navigator, "geolocation", {
        value: {
          getCurrentPosition: (_ok: PositionCallback, fail: PositionErrorCallback) =>
            fail({ code: 1 } as GeolocationPositionError),
        },
        configurable: true,
      });
      const user = userEvent.setup();
      renderNetwork();
      await user.click(await screen.findByRole("radio", { name: "Map" }));
      await user.click(
        screen.getByRole("button", { name: "draw around Berlin" }),
      );

      await user.click(screen.getByRole("button", { name: "Near me" }));

      expect(screen.getByTestId("map-area")).toHaveTextContent("52.4,13.2");
    });

    it("replaces Near me when you draw a box", async () => {
      installGeolocation();
      const user = await openNearMe();
      await user.click(await screen.findByRole("radio", { name: "Map" }));
      expect(screen.getByTestId("map-near")).not.toBeEmptyDOMElement();

      await user.click(
        screen.getByRole("button", { name: "draw around Berlin" }),
      );

      expect(screen.getByTestId("map-near")).toBeEmptyDOMElement();
      expect(screen.getByTestId("map-area")).toHaveTextContent("52.4,13.2");
      expect(screen.queryByText(/of you/)).not.toBeInTheDocument();
      expect(
        screen.getByRole("button", { name: "Near me" }),
      ).toBeInTheDocument();
    });
  });

  describe("when it cannot locate you", () => {
    const refuse = (code: number) =>
      Object.defineProperty(navigator, "geolocation", {
        value: {
          getCurrentPosition: (_ok: PositionCallback, fail: PositionErrorCallback) =>
            fail({ code } as GeolocationPositionError),
        },
        configurable: true,
      });

    it.each([
      [1, /blocked for this site/i],
      [2, /couldn.t work out where you are/i],
      [3, /took too long/i],
    ])("explains code %i and leaves the page usable", async (code, say) => {
      refuse(code);
      await openNearMe();

      expect(await screen.findByText(say)).toBeInTheDocument();
      expect(names()).toHaveLength(SPACES.length);
      expect(
        screen.getByRole("button", { name: "Near me" }),
      ).toBeEnabled();
    });

    it("explains an http page without asking the browser", async () => {
      const ask = installGeolocation();
      Object.defineProperty(window, "isSecureContext", {
        value: false,
        configurable: true,
      });
      try {
        await openNearMe();
        expect(await screen.findByText(/served over http/i)).toBeInTheDocument();
        expect(ask).not.toHaveBeenCalled();
      } finally {
        Object.defineProperty(window, "isSecureContext", {
          value: undefined,
          configurable: true,
        });
      }
    });
  });

  describe("keeps the position in this tab", () => {
    it("puts it in no address and sends it in no request", async () => {
      installGeolocation();
      setMockNavigation({ pathname: "/facilities", search: "" });
      const user = await openNearMe();
      await screen.findByText(/Within 25 km of you/);
      await user.selectOptions(screen.getByLabelText("Distance"), "50");
      await user.click(screen.getByRole("radio", { name: "Map" }));

      const addresses = [
        ...mockRouter.replace.mock.calls,
        ...mockRouter.push.mock.calls,
      ].map(([url]) => String(url));
      for (const text of [...addresses, ...requested, window.location.href]) {
        expect(text).not.toMatch(/52\.5|13\.4|13\.3/);
      }
      expect(window.localStorage.length).toBe(0);
      expect(window.sessionStorage.length).toBe(0);
    });

    it("is gone when the page is left", async () => {
      installGeolocation();
      const first = renderNetwork();
      await userEvent.click(await nearMeButton());
      await screen.findByText(/Within 25 km of you/);
      first.unmount();

      renderNetwork();
      await screen.findByText("Lisbon Makers");
      expect(screen.queryByText(/of you/)).not.toBeInTheDocument();
      expect(
        screen.getByRole("button", { name: "Near me" }),
      ).toBeInTheDocument();
    });
  });
});
