import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { describe, expect, it, beforeEach } from "vitest";
import { server } from "../../test/msw/server";
import {
  registrationFixture,
  securityPolicyFixture,
} from "../../test/fixtures";
import { mockRouter, setMockNavigation } from "../../test/nextNavigation";
import { AuthProvider } from "../../context/AuthContext";
import { ToastProvider } from "../../components/ui/Toast";
import { RegisterView } from "./RegisterView";
import { getToken } from "./tokenStorage";

function renderView() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <ToastProvider>
        <AuthProvider>
          <RegisterView />
        </AuthProvider>
      </ToastProvider>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  sessionStorage.clear();
  localStorage.clear();
});

async function registerAs(
  user: ReturnType<typeof userEvent.setup>,
  name: string,
) {
  await user.type(await screen.findByLabelText("Username"), "ada");
  await user.type(screen.getByLabelText("Password"), "correct horse");
  await user.type(screen.getByLabelText(/display name/i), name);
  await user.click(screen.getByRole("button", { name: "Create account" }));
}

describe("RegisterView", () => {
  it("shows the form, and does not keep asking, when the node does not answer", async () => {
    let asked = 0;
    server.use(
      http.get("*/v1/api/identity/security-policy", () => {
        asked += 1;
        return HttpResponse.json({ detail: "Too many" }, { status: 429 });
      }),
    );
    renderView();

    const field = await screen.findByLabelText("Username");
    await new Promise((resolve) => setTimeout(resolve, 300));

    // The same field, so what someone has typed is still there.
    expect(field).toBeInTheDocument();
    expect(asked).toBeLessThanOrEqual(2);
  });

  it("signs the visitor in without handing them a token", async () => {
    const user = userEvent.setup();
    renderView();

    await registerAs(user, "Ada Lovelace");

    expect(await screen.findByText("ohm_recovery_once")).toBeInTheDocument();
    expect(screen.queryByText("ohm_registered_once")).not.toBeInTheDocument();
    expect(getToken()).toBeNull();
    expect(screen.getByText("Your account is ready")).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Download" }),
    ).toBeInTheDocument();
    const proceed = screen.getByRole("button", { name: "Continue" });
    expect(proceed).toBeDisabled();
    await user.click(screen.getByRole("checkbox", { name: /saved/i }));
    expect(proceed).toBeEnabled();

    // Nobody sent them here, so they are offered somewhere to start.
    await user.click(proceed);
    expect(screen.getByRole("link", { name: "Add a design" })).toHaveAttribute(
      "href",
      "/okh/new",
    );
    expect(
      screen.getByRole("link", { name: "List a facility" }),
    ).toHaveAttribute("href", "/facilities/new");
    expect(mockRouter.push).not.toHaveBeenCalled();
  });

  it("does not store an API token in either web store", async () => {
    const user = userEvent.setup();
    renderView();

    await registerAs(user, "Ada");
    await screen.findByText("ohm_recovery_once");

    expect(localStorage.getItem("ohm_api_key")).toBeNull();
    expect(sessionStorage.getItem("ohm_api_key")).toBeNull();
    expect(localStorage.getItem("ohm_session_hint")).toBe("1");
  });

  it("registers from an invite link and names the node", async () => {
    setMockNavigation({ pathname: "/register", search: "invite=invite-token" });
    let sent: unknown;
    server.use(
      http.get("*/v1/api/identity/security-policy", () =>
        HttpResponse.json({
          ...securityPolicyFixture,
          open_registration: true,
          registration: "invite",
        }),
      ),
      http.post("*/v1/api/identity/register", async ({ request }) => {
        sent = await request.json();
        return HttpResponse.json(registrationFixture, { status: 201 });
      }),
    );
    const user = userEvent.setup();
    renderView();

    expect(
      await screen.findByText(securityPolicyFixture.node_name),
    ).toBeInTheDocument();
    expect(
      screen.getByText(securityPolicyFixture.operator_name),
    ).toBeInTheDocument();
    await registerAs(user, "Ada Lovelace");
    expect(sent).toMatchObject({ invite: "invite-token" });
  });

  it("tells an invite-only node that a link is required", async () => {
    server.use(
      http.get("*/v1/api/identity/security-policy", () =>
        HttpResponse.json({
          ...securityPolicyFixture,
          open_registration: true,
          registration: "invite",
        }),
      ),
    );
    renderView();

    expect(
      await screen.findByText(
        /need an invite link.*the operator of this node/i,
      ),
    ).toBeInTheDocument();
    expect(screen.queryByLabelText(/display name/i)).not.toBeInTheDocument();
  });

  it("shows no form at all when the node has registration closed", async () => {
    server.use(
      http.get("*/v1/api/identity/security-policy", () =>
        HttpResponse.json({
          ...securityPolicyFixture,
          mode: "shielded",
          open_registration: false,
          registration: "closed",
        }),
      ),
    );
    renderView();

    expect(
      await screen.findByText(
        /closed to new sign-ups.*the operator of this node/i,
      ),
    ).toBeInTheDocument();
    // An operator cannot mint an account by hand, and a key is not a way in.
    expect(screen.queryByText(/create an account for|key/i)).toBeNull();
    expect(screen.queryByLabelText(/display name/i)).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Create account" }),
    ).not.toBeInTheDocument();
  });

  it("reports a refusal rather than appearing to succeed", async () => {
    server.use(
      http.post("*/v1/api/identity/register", () =>
        HttpResponse.json(
          { detail: "Registration is disabled" },
          { status: 403 },
        ),
      ),
    );
    const user = userEvent.setup();
    renderView();

    await registerAs(user, "Ada");

    expect(await screen.findByRole("alert")).toBeInTheDocument();
    expect(getToken()).toBeNull();
    expect(screen.queryByText("Your account is ready")).not.toBeInTheDocument();
  });
});

describe("RegisterView — session (#570)", () => {
  it("offers a way to sign in", async () => {
    setMockNavigation({ pathname: "/register" });
    renderView();
    expect(
      await screen.findByRole("link", { name: "Sign in" }),
    ).toHaveAttribute("href", "/login");
  });

  it("goes back to the page that asked for an account", async () => {
    setMockNavigation({ pathname: "/register", search: "next=%2Fokh%2Fnew" });
    const user = userEvent.setup();
    renderView();
    expect(
      await screen.findByRole("link", { name: "Sign in" }),
    ).toHaveAttribute("href", "/login?next=%2Fokh%2Fnew");

    await registerAs(user, "Ada");
    await user.click(await screen.findByRole("checkbox", { name: /saved/i }));
    await user.click(screen.getByRole("button", { name: "Continue" }));
    expect(mockRouter.push).toHaveBeenCalledWith("/okh/new");
  });
  // The registration route is unauthenticated, so the generic 401/403/409 copy
  // ("sign in, then try again", "conflicts with something already saved") is wrong or
  // vague here. The server says exactly what was refused (#669).
  it.each([
    [
      409,
      "username_taken",
      "That username is already taken.",
      /taken\. Choose another one/,
    ],
    [
      403,
      "invite_expired",
      "That invite has expired.",
      /expired\. To get a new link, contact/,
    ],
  ])("%i %s says what to do", async (status, reason, detail, shown) => {
    server.use(
      http.post("*/v1/api/identity/register", () =>
        HttpResponse.json({ detail, reason }, { status }),
      ),
    );
    const user = userEvent.setup();
    renderView();

    await registerAs(user, "Ada");

    expect(await screen.findByText(shown)).toBeVisible();
    expect(
      screen.queryByText(/You need an account for this/i),
    ).not.toBeInTheDocument();
    expect(getToken()).toBeNull();
  });
});
