import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { server } from "../../test/msw/server";
import { AuthProvider } from "../../context/AuthContext";
import { ToastProvider } from "../../components/ui/Toast";
import { mockRouter, setMockNavigation } from "../../test/nextNavigation";
import { LoginView } from "./LoginView";
import { getToken } from "./tokenStorage";

function renderView() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <ToastProvider>
        <AuthProvider>
          <LoginView />
        </AuthProvider>
      </ToastProvider>
    </QueryClientProvider>,
  );
}

function loginFails(status: number, detail: string, reason: string) {
  server.use(
    http.post("*/v1/api/identity/login", () =>
      HttpResponse.json({ detail, reason }, { status }),
    ),
  );
}

async function submit() {
  const user = userEvent.setup();
  renderView();
  await user.type(await screen.findByLabelText("Username"), "operator");
  await user.type(screen.getByLabelText("Password"), "not the password");
  await user.click(screen.getByRole("button", { name: "Sign in" }));
}

beforeEach(() => {
  sessionStorage.clear();
  localStorage.clear();
});

describe("LoginView failures", () => {
  // The login route is unauthenticated, so "you need an account for this" (the
  // generic 401 copy) is wrong here and sent an operator looking for a key
  // problem that did not exist (#669).
  it("says the two do not match and names the way back in", async () => {
    loginFails(401, "Username or password is incorrect.", "wrong_credentials");
    await submit();

    expect(await screen.findByRole("alert")).toHaveTextContent(
      /do not match an account on this node.*recovery code/,
    );
    expect(
      screen.queryByText(/You need an account for this/i),
    ).not.toBeInTheDocument();
    expect(getToken()).toBeNull();
  });

  it("says how long to wait when sign-in is rate limited", async () => {
    loginFails(
      429,
      "Too many attempts. Wait a minute and try again.",
      "rate_limited",
    );
    await submit();
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Too many attempts. Wait one minute, then try again.",
    );
  });

  it("passes on the reason when the node refuses a password over HTTP", async () => {
    loginFails(
      403,
      "Password sign-in requires HTTPS while this node is shielded.",
      "https_required",
    );
    await submit();
    expect(await screen.findByRole("alert")).toHaveTextContent(
      /requires HTTPS.*https:\/\/ address/,
    );
  });
});

describe("LoginView — where it leads", () => {
  function loginWorks() {
    server.use(
      http.post("*/v1/api/identity/login", () =>
        HttpResponse.json({ name: "operator", permissions: ["read", "write"] }),
      ),
    );
  }

  it("returns to the page that asked for an account", async () => {
    setMockNavigation({
      pathname: "/login",
      search: "next=%2Ffacilities%2Fnew",
    });
    loginWorks();
    await submit();
    await vi.waitFor(() =>
      expect(mockRouter.replace).toHaveBeenCalledWith("/facilities/new"),
    );
  });

  it("stays here when the link points at another site", async () => {
    setMockNavigation({
      pathname: "/login",
      search: "next=%2F%2Fevil.example",
    });
    loginWorks();
    await submit();
    expect(await screen.findByText("You are signed in")).toBeVisible();
    expect(mockRouter.replace).not.toHaveBeenCalled();
  });

  it("points someone holding a key to where keys go", async () => {
    renderView();
    expect(
      screen.getByRole("link", { name: "Use an admin or script key" }),
    ).toHaveAttribute("href", "/settings/session");
  });
});
