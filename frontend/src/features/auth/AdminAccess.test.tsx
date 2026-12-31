import {
  QueryClient,
  QueryClientProvider,
  useMutation,
} from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { useState } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { createAccount, listAccounts } from "../../api/ohm/identity";
import { AuthProvider, useAuth } from "../../context/AuthContext";
import { lockedAdminFixture } from "../../test/fixtures";
import { server } from "../../test/msw/server";
import { AdminPasswordDialog } from "./AdminAccess";
import { RequireAdmin, RequireCoordinator } from "./RequireAdmin";
import { markSessionHint } from "./sessionHint";

const replace = vi.hoisted(() => vi.fn());
vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace }),
  usePathname: () => "/settings/keys",
  useSearchParams: () => new URLSearchParams(),
}));

const PASSWORD = "correct horse battery staple";

/** A node with one admin, whose access opens and locks as the real one does. */
const node = {
  unlocked: false,
  weak: false,
  capabilities: [] as string[],
  created: [] as unknown[],
  unlocks: [] as unknown[],
};

const refused = (status: number, reason: string, detail: string) =>
  HttpResponse.json({ detail, reason }, { status });
const locked = () => refused(403, "admin_password_needed", "Enter it.");

beforeEach(() => {
  localStorage.clear();
  sessionStorage.clear();
  markSessionHint();
  Object.assign(node, {
    unlocked: false,
    weak: false,
    capabilities: [],
    created: [],
    unlocks: [],
  });
  server.use(
    http.get("*/v1/api/identity/whoami", () =>
      HttpResponse.json({
        ...lockedAdminFixture,
        capabilities: node.capabilities,
        permissions: ["read", "write", ...(node.unlocked ? ["admin"] : [])],
      }),
    ),
    http.post("*/v1/api/identity/admin/unlock", async ({ request }) => {
      const body = (await request.json()) as Record<string, string>;
      node.unlocks.push(body);
      if (body.password !== PASSWORD) {
        return refused(403, "wrong_credentials", "That is not your password.");
      }
      if (node.weak && !body.new_password) {
        return refused(422, "admin_password_weak", "Choose a stronger one.");
      }
      node.unlocked = true;
      return new HttpResponse(null, { status: 204 });
    }),
    http.post("*/v1/api/identity/admin/lock", () => {
      node.unlocked = false;
      return new HttpResponse(null, { status: 204 });
    }),
    http.get("*/v1/api/identity/accounts", () =>
      node.unlocked ? HttpResponse.json([]) : locked(),
    ),
    http.post("*/v1/api/identity/accounts", async ({ request }) => {
      if (!node.unlocked) return locked();
      node.created.push(await request.json());
      return HttpResponse.json({ id: "1", display_name: "x" }, { status: 201 });
    }),
  );
});

function AdminPage() {
  const { reportAuthFailure, authFailure } = useAuth();
  const [name, setName] = useState("");
  const create = useMutation({
    mutationFn: () => createAccount({ display_name: name, kind: "person" }),
    onError: reportAuthFailure,
  });
  return (
    <>
      <label>
        Name
        <input value={name} onChange={(e) => setName(e.target.value)} />
      </label>
      <button onClick={() => create.mutate()}>Create</button>
      {create.isSuccess && <p>Created</p>}
      {authFailure && <p role="alert">{authFailure}</p>}
    </>
  );
}

function open(Gate = RequireAdmin) {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <AuthProvider>
        <Gate>
          <AdminPage />
        </Gate>
        <AdminPasswordDialog />
      </AuthProvider>
    </QueryClientProvider>,
  );
  return userEvent.setup();
}

async function unlock(
  user: ReturnType<typeof userEvent.setup>,
  password = PASSWORD,
  within_: Pick<typeof screen, "findByLabelText" | "getByRole"> = screen,
) {
  const field = await within_.findByLabelText("Your password");
  await user.clear(field);
  await user.type(field, password);
  await user.click(
    within_.getByRole("button", { name: "Unlock admin access" }),
  );
}

describe("a locked admin", () => {
  it("is asked for their password in place, and not sent away", async () => {
    const user = open();
    await unlock(user);
    expect(await screen.findByLabelText("Name")).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent("unlocked");
    expect(replace).not.toHaveBeenCalled();
  });

  it("hears about a wrong password beside the field, and can try again", async () => {
    const user = open();
    await unlock(user, "not it");
    expect(
      await screen.findByText(/not your password.*try again/i),
    ).toBeInTheDocument();
    expect(screen.getByLabelText("Your password")).toHaveFocus();
    await unlock(user);
    expect(await screen.findByLabelText("Name")).toBeInTheDocument();
  });

  it("chooses a longer password when theirs is too weak for an admin", async () => {
    node.weak = true;
    const user = open();
    await unlock(user);
    const next = await screen.findByLabelText("New password");
    const send = screen.getByRole("button", { name: "Unlock admin access" });
    await user.type(next, "only fourteen!");
    await user.click(send);
    expect(await screen.findByText(/Use at least 15/)).toBeInTheDocument();
    await user.type(next, " and more");
    await user.click(send);
    expect(await screen.findByLabelText("Name")).toBeInTheDocument();
    expect(node.unlocks).toEqual([
      { password: PASSWORD },
      { password: PASSWORD, new_password: "only fourteen! and more" },
    ]);
  });

  it("who also coordinates sees that page without unlocking", async () => {
    node.capabilities = ["coordinate"];
    open(RequireCoordinator);
    expect(await screen.findByLabelText("Name")).toBeInTheDocument();
    expect(screen.queryByLabelText("Your password")).toBeNull();
  });
});

describe("access that locks while a form is open", () => {
  async function typeThenLock() {
    const user = open();
    await unlock(user);
    await user.type(await screen.findByLabelText("Name"), "Fab Lab");
    node.unlocked = false;
    await user.click(screen.getByRole("button", { name: "Create" }));
    return { user, dialog: within(await screen.findByRole("dialog")) };
  }

  it("asks again, then sends the same form", async () => {
    const { user, dialog } = await typeThenLock();
    expect(node.created).toEqual([]);
    await unlock(user, PASSWORD, dialog);
    expect(await screen.findByText("Created")).toBeInTheDocument();
    expect(node.created).toEqual([{ display_name: "Fab Lab", kind: "person" }]);
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(screen.getByLabelText("Name")).toHaveValue("Fab Lab");
  });

  it("keeps what was typed when they cancel, and says it was not done", async () => {
    const { user, dialog } = await typeThenLock();
    await user.click(dialog.getByRole("button", { name: "Cancel" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/not done/);
    expect(node.created).toEqual([]);
    expect(screen.getByLabelText("Name")).toHaveValue("Fab Lab");

    // Something the page only wants to show does not ask a second time...
    await expect(listAccounts()).rejects.toThrow(/locked/);
    expect(screen.queryByRole("dialog")).toBeNull();
    // ...and something they do themselves does.
    await user.click(screen.getByRole("button", { name: "Create" }));
    expect(await screen.findByRole("dialog")).toBeInTheDocument();
  });

  it("asks once for several requests", async () => {
    const user = open();
    await unlock(user);
    await screen.findByLabelText("Name");
    node.unlocked = false;
    const all = Promise.all([listAccounts(), listAccounts()]);
    await unlock(user, PASSWORD, within(await screen.findByRole("dialog")));
    await expect(all).resolves.toEqual([[], []]);
    expect(node.unlocks).toHaveLength(2);
  });
});

it("Lock now puts the page away and asks for the password again", async () => {
  const user = open();
  await unlock(user);
  await user.click(await screen.findByRole("button", { name: "Lock now" }));
  await waitFor(() => expect(screen.queryByLabelText("Name")).toBeNull());
  expect(screen.getByLabelText("Your password")).toHaveValue("");
});
