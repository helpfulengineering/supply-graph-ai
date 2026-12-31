import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { accountsFixture, whoamiAdminFixture } from "../../test/fixtures";
import { server } from "../../test/msw/server";
import { AuthProvider } from "../../context/AuthContext";
import { MembersPanel } from "./MembersPanel";

function renderPanel() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <AuthProvider>
        <MembersPanel />
      </AuthProvider>
    </QueryClientProvider>,
  );
}

describe("MembersPanel", () => {
  it("names a member and their facility", async () => {
    server.use(
      http.get("*/v1/api/identity/members", () =>
        HttpResponse.json([
          {
            username: "ada",
            display_name: "Ada Lovelace",
            facilities: [
              {
                name: "Ada's printer",
                processes: ["laser_cutting", "3d_printing_fdm"],
                visibility: "members",
              },
            ],
          },
        ]),
      ),
    );

    renderPanel();

    expect(await screen.findByText(/Ada Lovelace/)).toBeInTheDocument();
    expect(
      screen.getByText(/Ada's printer — Laser Cutting, 3d Printing Fdm/i),
    ).toBeInTheDocument();
    expect(screen.getByText("members")).toBeInTheDocument();
  });

  describe("for an admin", () => {
    const change = vi.fn();
    let admin = false;

    beforeEach(() => {
      sessionStorage.setItem("ohm_api_key", "an-admin-key");
      change.mockClear();
      admin = false;
      const answer = (method: string, next: boolean) => () => {
        change(method);
        admin = next;
        return HttpResponse.json(accountsFixture[1]);
      };
      const path = `*/v1/api/identity/accounts/${accountsFixture[1].id}/admin`;
      server.use(
        http.get("*/v1/api/identity/members", () =>
          HttpResponse.json([
            { username: "ada", display_name: "Ada Lovelace", facilities: [] },
          ]),
        ),
        http.get("*/v1/api/identity/accounts", () =>
          HttpResponse.json([{ ...accountsFixture[1], admin }]),
        ),
        http.put(path, answer("PUT", true)),
        http.delete(path, answer("DELETE", false)),
      );
    });

    afterEach(() => sessionStorage.clear());

    it("makes a member an admin, and stops them being one, after asking", async () => {
      renderPanel();
      const user = userEvent.setup();
      const make = { name: "Make admin: Ada Lovelace" };
      await user.click(await screen.findByRole("button", make));
      expect(change).not.toHaveBeenCalled();
      expect(screen.getByRole("group", make)).toHaveTextContent(
        "change everything on this node",
      );
      await user.click(screen.getByRole("button", { name: "Make admin" }));
      expect(await screen.findByText("Admin")).toBeInTheDocument();

      const remove = { name: "Remove admin: Ada Lovelace" };
      await user.click(await screen.findByRole("button", remove));
      await user.click(screen.getByRole("button", { name: "Remove admin" }));
      expect(await screen.findByRole("button", make)).toBeInTheDocument();
      expect(change.mock.calls).toEqual([["PUT"], ["DELETE"]]);
    });

    it("lists who lost admin access with their grant, until they are an admin", async () => {
      server.use(
        http.get("*/v1/api/identity/accounts", () =>
          HttpResponse.json([
            {
              ...accountsFixture[1],
              admin,
              lost_admin_did: admin ? null : "did:key:zAda",
            },
          ]),
        ),
      );
      renderPanel();
      const user = userEvent.setup();
      const list = await screen.findByRole("region", {
        name: "No longer admins",
      });
      expect(list).toHaveTextContent("Ada Lovelace (ada)");
      expect(list).toHaveTextContent("did:key:zAda");
      await user.click(
        within(list).getByRole("button", { name: "Make admin: Ada Lovelace" }),
      );
      await user.click(
        within(list).getByRole("button", { name: "Make admin" }),
      );
      await waitFor(() => expect(list).not.toBeInTheDocument());
      expect(change.mock.calls).toEqual([["PUT"]]);
    });

    it("says why the last admin stays one", async () => {
      admin = true;
      server.use(
        http.delete("*/v1/api/identity/accounts/:id/admin", () =>
          HttpResponse.json(
            { detail: "This is the only account with admin access." },
            { status: 409 },
          ),
        ),
      );
      renderPanel();
      const user = userEvent.setup();
      await user.click(
        await screen.findByRole("button", { name: /^Remove admin/ }),
      );
      await user.click(screen.getByRole("button", { name: "Remove admin" }));
      expect(await screen.findByRole("alert")).toHaveTextContent(
        "only account with admin access",
      );
    });
  });

  it("does not offer a coordinator either", async () => {
    server.use(
      http.get("*/v1/api/identity/whoami", () =>
        HttpResponse.json({
          ...whoamiAdminFixture,
          permissions: ["read", "write"],
          capabilities: ["coordinate"],
        }),
      ),
    );
    sessionStorage.setItem("ohm_api_key", "a-coordinator-key");
    renderPanel();
    expect(await screen.findByText("Members")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /admin/ })).toBeNull();
    sessionStorage.clear();
  });
});
