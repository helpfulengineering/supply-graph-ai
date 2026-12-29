import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { server } from "../../test/msw/server";
import { setMockNavigation } from "../../test/nextNavigation";
import { AccountPrompt } from "./AccountPrompt";

const auth = vi.hoisted(() => ({ value: {} as Record<string, unknown> }));
vi.mock("../../context/AuthContext", () => ({ useAuth: () => auth.value }));

function registration(setting: string) {
  server.use(
    http.get("*/v1/api/identity/security-policy", () =>
      HttpResponse.json({
        mode: "peacetime",
        registration: setting,
        open_registration: setting === "open",
        node_name: "Fab Lyon",
        operator_name: "Mitra",
      }),
    ),
  );
}

function renderPrompt() {
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <AccountPrompt action="save a design" />
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  auth.value = { signedIn: false, hasWrite: false };
  setMockNavigation({ pathname: "/okh/new" });
});

describe("AccountPrompt", () => {
  it("offers a signed-out visitor both doors, and the way back", async () => {
    registration("open");
    renderPrompt();
    expect(screen.getByText(/need an account to save a design/i)).toBeVisible();
    expect(
      await screen.findByRole("link", { name: "Create account" }),
    ).toHaveAttribute("href", "/register?next=%2Fokh%2Fnew");
    expect(screen.getByRole("link", { name: "Sign in" })).toHaveAttribute(
      "href",
      "/login?next=%2Fokh%2Fnew",
    );
  });

  it("names the operator instead of a sign-up link on a closed node", async () => {
    registration("closed");
    renderPrompt();
    expect(
      await screen.findByText(/closed to new sign-ups/i),
    ).toHaveTextContent("Mitra");
    expect(
      screen.queryByRole("link", { name: "Create account" }),
    ).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Sign in" })).toBeVisible();
  });

  it("tells someone whose session ended to sign in again", () => {
    auth.value.sessionEnded = true;
    renderPrompt();
    expect(screen.getByText(/session has ended/i)).toBeVisible();
    expect(screen.getByRole("button", { name: "Sign in again" })).toBeVisible();
    expect(
      screen.queryByRole("link", { name: "Create account" }),
    ).not.toBeInTheDocument();
  });

  it("does not send someone already signed in to sign in", async () => {
    registration("open");
    auth.value = { signedIn: true, hasWrite: false, user: { name: "Ada" } };
    renderPrompt();
    expect(await screen.findByText(/Mitra/)).toHaveTextContent(
      /signed in as Ada.*not have permission to save a design/i,
    );
    expect(screen.queryByRole("link")).not.toBeInTheDocument();
  });

  it("does not claim a permission problem when the node could not be asked", () => {
    auth.value = { signedIn: true, hasWrite: false, user: null };
    renderPrompt();
    expect(screen.getByText(/could not check your account/i)).toBeVisible();
  });

  it.each([{ hasWrite: true }, { isLoading: true, signedIn: true }])(
    "stays out of the way for %j",
    (value) => {
      auth.value = value;
      const { container } = renderPrompt();
      expect(container).toBeEmptyDOMElement();
    },
  );
});
