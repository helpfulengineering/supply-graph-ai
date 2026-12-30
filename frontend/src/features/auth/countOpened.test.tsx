import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { beforeEach, describe, expect, it } from "vitest";
import { server } from "../../test/msw/server";
import { securityPolicyFixture } from "../../test/fixtures";
import { AuthProvider } from "../../context/AuthContext";
import { ToastProvider } from "../../components/ui/Toast";
import { LoginView } from "./LoginView";
import { RecoverView } from "./RecoverView";
import { RegisterView } from "./RegisterView";

let counted: unknown[];

beforeEach(() => {
  counted = [];
  server.use(
    http.post("*/v1/api/identity/form-opened", async ({ request }) => {
      counted.push(await request.json());
      return new HttpResponse(null, { status: 204 });
    }),
  );
});

function open(view: React.ReactNode, policy = {}) {
  server.use(
    http.get("*/v1/api/identity/security-policy", () =>
      HttpResponse.json({ ...securityPolicyFixture, ...policy }),
    ),
  );
  render(
    <QueryClientProvider client={new QueryClient()}>
      <ToastProvider>
        <AuthProvider>{view}</AuthProvider>
      </ToastProvider>
    </QueryClientProvider>,
  );
}

describe("counting that a form was opened", () => {
  it.each([
    ["sign_up", <RegisterView key="r" />],
    ["sign_in", <LoginView key="l" />],
    ["recovery", <RecoverView key="c" />],
  ])("%s once, however much is typed", async (form, view) => {
    open(view);
    await userEvent.type(await screen.findByLabelText(/password/i), "typing");
    await waitFor(() => expect(counted).toEqual([{ form }]));
  });

  it("counts someone turned away before they saw a form", async () => {
    open(<RegisterView />, {
      registration: "closed",
      open_registration: false,
    });
    await screen.findByText("Sign-ups are closed");
    await waitFor(() => expect(counted).toEqual([{ form: "sign_up" }]));
  });

  it("leaves the form usable when the count cannot be sent", async () => {
    server.use(
      http.post("*/v1/api/identity/form-opened", () => HttpResponse.error()),
    );
    open(<RegisterView />);
    expect(
      await screen.findByRole("button", { name: "Create account" }),
    ).toBeEnabled();
  });
});
