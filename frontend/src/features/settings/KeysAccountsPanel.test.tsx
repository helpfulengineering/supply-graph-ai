import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { server } from "../../test/msw/server";
import {
  accountsFixture,
  apiKeysFixture,
  scriptsFixture,
} from "../../test/fixtures";
import { AuthProvider } from "../../context/AuthContext";
import { ToastProvider } from "../../components/ui/Toast";
import { KeysAccountsPanel } from "./KeysAccountsPanel";

const asked = vi.fn();
const [script] = scriptsFixture;
const [nodeKey] = apiKeysFixture;
const inDays = (days: number) =>
  new Date(Date.now() + days * 86_400_000).toISOString().replace("Z", "");

function open(scripts: object[] = scriptsFixture, keys: object[] = []) {
  const withKey = {
    ...script,
    key_expires_at: inDays(30),
    token: "script-secret",
  };
  server.use(
    http.get("*/v1/api/identity/scripts", () => HttpResponse.json(scripts)),
    http.get("*/v1/api/identity/keys", () => HttpResponse.json(keys)),
    http.post("*/v1/api/identity/scripts", async ({ request }) => {
      asked("add", await request.json());
      return HttpResponse.json(withKey, { status: 201 });
    }),
    http.post("*/v1/api/identity/scripts/:id/:change", ({ params }) => {
      asked(params.change, params.id);
      return HttpResponse.json(withKey);
    }),
  );
  render(
    <QueryClientProvider client={new QueryClient()}>
      <ToastProvider>
        <AuthProvider>
          <KeysAccountsPanel />
        </AuthProvider>
      </ToastProvider>
    </QueryClientProvider>,
  );
  return userEvent.setup();
}

const section = (name: string) => screen.findByRole("region", { name });

beforeEach(() => {
  asked.mockClear();
  vi.spyOn(window, "confirm").mockReturnValue(true);
});
afterEach(() => vi.restoreAllMocks());

describe("Scripts", () => {
  it("adds one and shows its key once", async () => {
    const user = open([]);
    await screen.findByText("No scripts yet.");
    await screen.findByRole("option", { name: "180 days (the longest)" });
    await user.type(screen.getByLabelText("Script name"), " nightly-import ");
    await user.selectOptions(screen.getByLabelText("It can"), "Read and write");
    await user.selectOptions(screen.getByLabelText("Its key lasts"), "30 days");
    await user.click(screen.getByRole("button", { name: "Add a script" }));

    const box = await screen.findByRole("group", {
      name: "Copy the key for nightly-import",
    });
    expect(within(box).getByText("script-secret")).toBeInTheDocument();
    expect(asked).toHaveBeenCalledExactlyOnceWith("add", {
      name: "nightly-import",
      access: "write",
      days: 30,
    });
    await user.click(within(box).getByRole("button", { name: "Done" }));
    expect(screen.queryByText("script-secret")).not.toBeInTheDocument();
  });

  it("lists one added while the list was still loading", async () => {
    const user = open([]);
    let added = false;
    let answerFirst = () => {};
    const first = new Promise<void>((resolve) => (answerFirst = resolve));
    server.use(
      http.get("*/v1/api/identity/scripts", async () => {
        const scripts = added ? scriptsFixture : [];
        if (!added) await first;
        return HttpResponse.json(scripts);
      }),
      http.post("*/v1/api/identity/scripts", () => {
        added = true;
        return HttpResponse.json(
          { ...script, token: "script-secret" },
          { status: 201 },
        );
      }),
    );
    await user.type(screen.getByLabelText("Script name"), "nightly-import");
    await user.click(screen.getByRole("button", { name: "Add a script" }));
    await screen.findByText("script-secret");
    answerFirst();
    expect(
      await screen.findByRole("button", {
        name: "Replace key: nightly-import",
      }),
    ).toBeInTheDocument();
  });

  it("replaces a key and disables a script, after asking", async () => {
    const user = open();
    vi.mocked(window.confirm).mockReturnValueOnce(false);
    const replace = await screen.findByRole("button", {
      name: "Replace key: nightly-import",
    });
    await user.click(replace);
    expect(asked).not.toHaveBeenCalled();

    await user.click(replace);
    expect(await screen.findByText("script-secret")).toBeInTheDocument();
    await user.click(
      screen.getByRole("button", { name: "Disable script: nightly-import" }),
    );
    await vi.waitFor(() =>
      expect(asked.mock.calls).toEqual([
        ["replace-key", script.id],
        ["disable", script.id],
      ]),
    );
  });

  it.each([
    [{ key_expires_at: inDays(13.5) }, /expires in 14 days, and then it stops/],
    [{ key_expires_at: inDays(-1) }, /has expired, so it has stopped/],
    [{ key_expires_at: null }, /no working key/],
  ])("warns about %j", async (change, warning) => {
    open([{ ...script, ...change }]);
    expect(await screen.findByText(warning)).toBeInTheDocument();
  });

  it.each([
    [{ key_expires_at: inDays(15) }],
    [{ key_expires_at: inDays(1), disabled: true }],
  ])("does not warn about %j", async (change) => {
    open([{ ...script, ...change }]);
    await screen.findByText("nightly-import");
    expect(screen.queryByText(/Replace the key/)).not.toBeInTheDocument();
  });

  it("are not listed among the accounts", async () => {
    server.use(
      http.get("*/v1/api/identity/accounts", () =>
        HttpResponse.json([
          ...accountsFixture,
          {
            ...accountsFixture[0],
            id: script.id,
            display_name: script.name,
            kind: "service",
          },
        ]),
      ),
    );
    open([]);
    const accounts = await section("Accounts");
    await within(accounts).findByText("Local admin");
    expect(within(accounts).queryByText(script.name)).not.toBeInTheDocument();
  });
});

describe("Older keys", () => {
  const key = (name: string, owner: object, more = {}) => ({
    ...nodeKey,
    key_id: name,
    name,
    owner,
    ...more,
  });

  it("names each owner, and leaves out scripts and revoked keys", async () => {
    const ada = { id: "a1", name: "Ada", kind: "person" };
    open(
      [],
      [
        nodeKey,
        key("laptop", ada),
        key("gone", ada, { revoked: true }),
        key("ci", { id: script.id, name: "ci", kind: "service" }),
      ],
    );
    const older = await section("Older keys");
    const rows = within(older).getAllByRole("listitem");
    expect(rows.map((r) => r.textContent)).toEqual([
      expect.stringMatching(/^Admin key.*Belongs to the node itself/),
      expect.stringMatching(/^laptop.*Belongs to Ada/),
    ]);
  });

  it("are not mentioned on a node without any", async () => {
    open();
    await screen.findByText("nightly-import");
    expect(screen.queryByText("Older keys")).not.toBeInTheDocument();
  });
});
