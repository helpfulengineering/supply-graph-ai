import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { beforeEach, describe, expect, it } from "vitest";
import { server } from "../../test/msw/server";
import { AuthProvider } from "../../context/AuthContext";
import { ToastProvider } from "../../components/ui/Toast";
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

// The toast renders its description twice (visible copy plus a live region), so
// these assert "shown", not "shown exactly once".
function loginFails(status: number, detail: string) {
  server.use(
    http.post("*/v1/api/identity/login", () =>
      HttpResponse.json({ detail }, { status }),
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
  // The login route is unauthenticated, so "this action needs an API key" (the
  // generic 401 copy) is wrong here and sent an operator looking for a key
  // problem that did not exist (#669).
  it("says the username or password is wrong, not that an API key is missing", async () => {
    loginFails(401, "Username or password is incorrect.");
    await submit();

    expect(
      (await screen.findAllByText("Username or password is incorrect.")).length,
    ).toBeGreaterThan(0);
    expect(screen.queryByText(/needs an API key/i)).not.toBeInTheDocument();
    expect(getToken()).toBeNull();
  });

  it("passes on the reason when sign-in is rate limited", async () => {
    loginFails(429, "Too many attempts. Wait a minute and try again.");
    await submit();

    expect(
      (
        await screen.findAllByText(
          "Too many attempts. Wait a minute and try again.",
        )
      ).length,
    ).toBeGreaterThan(0);
  });

  it("passes on the reason when the node refuses a password over HTTP", async () => {
    loginFails(
      403,
      "Password sign-in requires HTTPS while this node is shielded.",
    );
    await submit();

    expect(
      (
        await screen.findAllByText(
          "Password sign-in requires HTTPS while this node is shielded.",
        )
      ).length,
    ).toBeGreaterThan(0);
    expect(
      screen.queryByText(/does not carry permission/i),
    ).not.toBeInTheDocument();
  });
});
