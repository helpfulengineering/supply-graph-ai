import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { server } from "../../test/msw/server";
import { whoamiAdminFixture } from "../../test/fixtures";
import { AuthProvider } from "../../context/AuthContext";
import { SessionPanel } from "./SessionPanel";

function renderPanel() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <AuthProvider>
        <SessionPanel />
      </AuthProvider>
    </QueryClientProvider>,
  );
}

function refuseWith(detail: string) {
  server.use(
    http.get("*/v1/api/identity/whoami", () =>
      HttpResponse.json({ detail }, { status: 401 }),
    ),
  );
}

async function pasteAndSave(token: string) {
  const user = userEvent.setup();
  await user.type(screen.getByLabelText(/^token$/i), token);
  await user.click(screen.getByRole("button", { name: /^save$/i }));
  return user;
}

// What the page said before #649: the node refused the token, the context
// dropped it, and the identity panel — which only knew "no key" — reported
// "No API key in this session." as if the paste had never been stored.
describe("SessionPanel after a refused key", () => {
  it("says the node refused the token and keeps saying so", async () => {
    refuseWith("Invalid authentication token");
    renderPanel();

    await pasteAndSave("ohm_wrong");

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(/refused|does not recognise/i);
    expect(alert).toHaveTextContent(/Invalid authentication token/);
    // The empty state is a different claim: that nothing was ever pasted.
    expect(
      screen.queryByText(/no api key in this session/i),
    ).not.toBeInTheDocument();
  });

  // Each of the API's reasons asks the operator to do something different, so
  // the page must not collapse them into one sentence.
  it.each([
    {
      reason: "unknown",
      detail: "Invalid authentication token",
      says: /does not recognise this key/i,
      mentions: /key id|store now, shown once/i,
    },
    {
      reason: "revoked",
      detail: "API key has been revoked",
      says: /has been revoked/i,
      mentions: /new key|recover/i,
    },
    {
      reason: "expired",
      detail: "API key has expired",
      says: /expired/i,
      mentions: /sign in again|recover/i,
    },
    {
      reason: "malformed",
      detail: "Invalid authentication token format. Expected 'Bearer <token>'",
      says: /not a usable key|malformed/i,
      mentions: /Expected 'Bearer <token>'/,
    },
  ])("keeps a $reason key distinct", async ({ detail, says, mentions }) => {
    refuseWith(detail);
    renderPanel();

    await pasteAndSave("ohm_whatever");

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(says);
    expect(alert).toHaveTextContent(mentions);
  });

  it("gives the four reasons four different sentences", async () => {
    const seen = new Set<string>();
    for (const detail of [
      "Invalid authentication token",
      "API key has been revoked",
      "API key has expired",
      "Invalid authentication token format. Expected 'Bearer <token>'",
    ]) {
      refuseWith(detail);
      const { unmount } = renderPanel();
      await pasteAndSave("ohm_whatever");
      seen.add((await screen.findByRole("alert")).textContent ?? "");
      unmount();
      sessionStorage.clear();
    }
    expect(seen.size).toBe(4);
  });

  it("shows the identity when a later save is accepted, and drops the refusal", async () => {
    refuseWith("Invalid authentication token");
    renderPanel();
    await pasteAndSave("ohm_wrong");
    await screen.findByRole("alert");

    server.use(
      http.get("*/v1/api/identity/whoami", () =>
        HttpResponse.json(whoamiAdminFixture),
      ),
    );
    const user = userEvent.setup();
    await user.type(screen.getByLabelText(/^token$/i), "ohm_right");
    await user.click(screen.getByRole("button", { name: /^save$/i }));

    const identity = screen
      .getByRole("heading", { name: /current identity/i })
      .closest("section") as HTMLElement;
    expect(
      await within(identity).findByText(whoamiAdminFixture.name),
    ).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("goes back to the empty state only when the operator clears the session", async () => {
    refuseWith("Invalid authentication token");
    renderPanel();
    const user = await pasteAndSave("ohm_wrong");
    await screen.findByRole("alert");

    // There is no token left to clear, but there is a refusal to dismiss.
    const clear = screen.getByRole("button", { name: /clear session/i });
    expect(clear).toBeEnabled();
    await user.click(clear);

    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(screen.getByText(/no api key in this session/i)).toBeInTheDocument();
  });
});
