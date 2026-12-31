import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { server } from "../../test/msw/server";
import { accountsFixture, createdSetupLinkFixture } from "../../test/fixtures";
import { AuthProvider } from "../../context/AuthContext";
import { ToastProvider } from "../../components/ui/Toast";
import { AccountsPanel } from "./AccountsPanel";

const asked = vi.fn();
const [space, member] = accountsFixture;
const newcomer = {
  ...member,
  id: "00000000-0000-0000-0000-0000000000ae",
  display_name: "Grace Hopper",
  username: null,
  link_kind: "setup",
};

function open(links: object[] = []) {
  server.use(
    http.get("*/v1/api/identity/accounts", () =>
      HttpResponse.json([space, member, newcomer]),
    ),
    http.get("*/v1/api/identity/setup-links", () => HttpResponse.json(links)),
    http.post("*/v1/api/identity/setup-links", async ({ request }) => {
      asked(await request.json());
      return HttpResponse.json(createdSetupLinkFixture, { status: 201 });
    }),
    http.post("*/v1/api/identity/setup-links/:account/revoke", ({ params }) => {
      asked(params.account);
      return HttpResponse.json({ success: true, message: "Cancelled." });
    }),
  );
  render(
    <QueryClientProvider client={new QueryClient()}>
      <ToastProvider>
        <AuthProvider>
          <AccountsPanel />
        </AuthProvider>
      </ToastProvider>
    </QueryClientProvider>,
  );
  return userEvent.setup();
}

beforeEach(() => asked.mockClear());

describe("AccountsPanel", () => {
  it("lists a person added while the list was still loading", async () => {
    const user = open();
    let added = false;
    let answerFirst = () => {};
    const first = new Promise<void>((resolve) => (answerFirst = resolve));
    server.use(
      http.get("*/v1/api/identity/accounts", async () => {
        const accounts = added ? [member, newcomer] : [member];
        if (!added) await first;
        return HttpResponse.json(accounts);
      }),
      http.post("*/v1/api/identity/setup-links", () => {
        added = true;
        return HttpResponse.json(createdSetupLinkFixture, { status: 201 });
      }),
    );
    await user.type(screen.getByLabelText("Display name"), "Grace Hopper");
    await user.click(screen.getByRole("button", { name: "Add a person" }));
    await screen.findByRole("group", {
      name: "Send this link to Grace Hopper",
    });
    answerFirst();
    expect(
      await screen.findByRole("button", {
        name: "Create setup link: Grace Hopper",
      }),
    ).toBeInTheDocument();
  });

  it("adds a person and shows the link to send them, once", async () => {
    const user = open();

    await user.type(screen.getByLabelText("Display name"), "Linus");
    await user.click(screen.getByRole("button", { name: "Add a person" }));

    const box = await screen.findByRole("group", {
      name: "Send this link to Linus",
    });
    expect(
      within(box).getByText(
        `${window.location.origin}/setup#${createdSetupLinkFixture.token}`,
      ),
    ).toBeInTheDocument();
    expect(asked).toHaveBeenCalledExactlyOnceWith({ display_name: "Linus" });

    await user.click(within(box).getByRole("button", { name: "Done" }));
    expect(screen.queryByText(/setup#/)).not.toBeInTheDocument();
  });

  it("offers each account the link it can use", async () => {
    const user = open();

    const row = (await screen.findByText(newcomer.display_name)).closest("li")!;
    expect(within(row).getByText("Cannot sign in yet")).toBeInTheDocument();
    expect(screen.getAllByText("Cannot sign in yet")).toHaveLength(1);
    expect(
      screen.getByRole("button", {
        name: `Create reset link: ${member.display_name}`,
      }),
    ).toBeInTheDocument();
    // Nobody signs in to an organisation.
    expect(
      screen.queryByRole("button", {
        name: new RegExp(`link: ${space.display_name}`),
      }),
    ).not.toBeInTheDocument();

    await user.click(
      screen.getByRole("button", { name: "Create setup link: Grace Hopper" }),
    );
    await screen.findByRole("group", {
      name: "Send this link to Grace Hopper",
    });
    expect(asked).toHaveBeenCalledExactlyOnceWith({ account_id: newcomer.id });
  });

  it("shows which links still work and cancels one", async () => {
    const link = {
      display_name: "",
      created_at: "2026-01-01T00:00:00",
      admin: true,
    };
    const user = open([
      {
        ...link,
        account_id: newcomer.id,
        status: "waiting",
        expires_at: "2026-01-02T00:00:00",
      },
      {
        ...link,
        account_id: member.id,
        status: "used",
        expires_at: "2026-01-02T00:00:00",
      },
    ]);

    await user.click(
      await screen.findByRole("button", { name: "Cancel link: Grace Hopper" }),
    );
    expect(asked).toHaveBeenCalledExactlyOnceWith(newcomer.id);
    expect(
      screen.getAllByText(/Has a link that works until.*makes them an admin/),
    ).toHaveLength(1);
  });
});
