import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { inventoryVisibilityFixture } from "../../test/fixtures";
import { server } from "../../test/msw/server";
import { InventoryVisibilityControl } from "./InventoryVisibilityControl";

vi.mock("../../context/AuthContext", () => ({
  useAuth: () => ({ reportAuthFailure: vi.fn() }),
}));

const PATH = "*/v1/api/okw/okw-1/inventory-visibility";
const LABEL = "Machine inventory visible to";

function renderControl(owned = true) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <InventoryVisibilityControl id="okw-1" owned={owned} />
    </QueryClientProvider>,
  );
}

describe("InventoryVisibilityControl", () => {
  beforeEach(() => localStorage.clear());

  it("says who will see the machines, and applies only on Apply", async () => {
    const sent: unknown[] = [];
    server.use(
      http.put(PATH, async ({ request }) => {
        sent.push(await request.json());
        return HttpResponse.json({
          ...inventoryVisibilityFixture,
          inventory_visibility: "private",
          effective: "private",
        });
      }),
    );
    const user = userEvent.setup();
    renderControl();
    await user.selectOptions(await screen.findByLabelText(LABEL), "private");
    expect(screen.getByText("Only you.")).toBeInTheDocument();
    expect(sent).toHaveLength(0);
    await user.click(screen.getByRole("button", { name: "Apply private" }));
    await waitFor(() =>
      expect(sent).toEqual([{ inventory_visibility: "private" }]),
    );
  });

  it("tells the creator about the new default once", async () => {
    const user = userEvent.setup();
    const { unmount } = renderControl();
    expect(await screen.findByRole("note")).toHaveTextContent(
      /Who sees yours today: Everyone signed in to this node/,
    );
    await user.click(screen.getByRole("button", { name: "Got it" }));
    expect(screen.queryByRole("note")).not.toBeInTheDocument();
    unmount();
    renderControl();
    await screen.findByLabelText(LABEL);
    expect(screen.queryByRole("note")).not.toBeInTheDocument();
  });

  it("gives someone else neither the note nor the control", async () => {
    renderControl(false);
    expect(await screen.findByLabelText(LABEL)).toBeDisabled();
    expect(screen.queryByRole("note")).not.toBeInTheDocument();
  });

  it("explains when the facility holds the choice back", async () => {
    server.use(
      http.get(PATH, () =>
        HttpResponse.json({
          ...inventoryVisibilityFixture,
          inventory_visibility: "public",
          effective: "members",
        }),
      ),
    );
    renderControl();
    expect(await screen.findByText(/You chose public/)).toHaveTextContent(
      /facility itself, which is members/,
    );
  });
});
