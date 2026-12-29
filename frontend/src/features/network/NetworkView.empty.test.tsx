import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { server } from "../../test/msw/server";
import { NetworkView } from "./NetworkView";

const authState = { hasWrite: true };

vi.mock("../../context/AuthContext", () => ({
  useAuth: () => ({ hasWrite: authState.hasWrite }),
}));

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

describe("NetworkView empty state", () => {
  beforeEach(() => {
    authState.hasWrite = true;
    server.use(
      http.get("*/v1/api/okw/spaces", () =>
        HttpResponse.json({
          success: true,
          spaces: [],
          total: 0,
          local_count: 0,
          mom_count: 0,
          dropped_no_coords: 0,
          mom_available: true,
        }),
      ),
    );
  });

  it("offers New facility when the user can write", async () => {
    renderNetwork();
    expect(await screen.findByText(/No spaces yet/i)).toBeInTheDocument();
    expect(
      screen.getAllByRole("button", { name: /^New facility$/i }).length,
    ).toBeGreaterThan(0);
    expect(
      screen.getByText(/Create your first local facility/i),
    ).toBeInTheDocument();
  });

  it("offers New facility to a signed-out visitor too; the form says what it needs", async () => {
    authState.hasWrite = false;
    renderNetwork();
    expect(await screen.findByText(/No spaces yet/i)).toBeInTheDocument();
    expect(
      screen.getAllByRole("button", { name: /^New facility$/i }).length,
    ).toBeGreaterThan(0);
  });
});
