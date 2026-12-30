import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { describe, expect, it, beforeEach } from "vitest";
import { server } from "../../test/msw/server";
import { securityPolicyFixture } from "../../test/fixtures";
import { AuthProvider } from "../../context/AuthContext";
import { ToastProvider } from "../../components/ui/Toast";
import { RecoverView } from "./RecoverView";
import { getToken } from "./tokenStorage";

function renderView() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <ToastProvider>
        <AuthProvider>
          <RecoverView />
        </AuthProvider>
      </ToastProvider>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  sessionStorage.clear();
  localStorage.clear();
});

describe("RecoverView", () => {
  it("shows the form, and does not keep asking, when the node does not answer", async () => {
    let asked = 0;
    server.use(
      http.get("*/v1/api/identity/security-policy", () => {
        asked += 1;
        return HttpResponse.json({ detail: "Too many" }, { status: 429 });
      }),
    );
    renderView();

    const field = await screen.findByLabelText("Recovery code");
    await new Promise((resolve) => setTimeout(resolve, 300));

    // The same field, so what someone has typed is still there.
    expect(field).toBeInTheDocument();
    expect(asked).toBeLessThanOrEqual(2);
  });

  it("signs the visitor back in and issues a replacement code", async () => {
    const user = userEvent.setup();
    renderView();

    await user.type(
      await screen.findByLabelText(/recovery code/i),
      "ohm_recovery_once",
    );
    await user.type(screen.getByLabelText("New password"), "brand new horse");
    await user.click(screen.getByRole("button", { name: "Set new password" }));

    // The code just used is spent, so a replacement has to be shown. The
    // session is a cookie, so the replacement API token is not.
    expect(
      await screen.findByText("ohm_recovery_replacement"),
    ).toBeInTheDocument();
    expect(screen.queryByText("ohm_recovered_token")).not.toBeInTheDocument();
    expect(getToken()).toBeNull();
    expect(localStorage.getItem("ohm_session_hint")).toBe("1");
  });

  it("shows the recovery code as the only secret", async () => {
    const user = userEvent.setup();
    renderView();

    await user.type(await screen.findByLabelText(/recovery code/i), "x");
    await user.type(screen.getByLabelText("New password"), "brand new horse");
    await user.click(screen.getByRole("button", { name: "Set new password" }));

    await screen.findByText("ohm_recovery_replacement");
    expect(screen.getByText("Save your new recovery code")).toBeInTheDocument();
    expect(screen.queryByText("Copy this token now")).not.toBeInTheDocument();
  });

  it("reports a bad code rather than appearing to succeed", async () => {
    server.use(
      http.post("*/v1/api/identity/recover", () =>
        HttpResponse.json(
          {
            detail: "That recovery code is not valid",
            reason: "recovery_code_unknown",
          },
          { status: 401 },
        ),
      ),
    );
    const user = userEvent.setup();
    renderView();

    await user.type(await screen.findByLabelText(/recovery code/i), "wrong");
    await user.type(screen.getByLabelText("New password"), "brand new horse");
    await user.click(screen.getByRole("button", { name: "Set new password" }));

    expect(
      await screen.findByText(/recovery code is not valid.*newest one/),
    ).toBeVisible();
    expect(screen.getByLabelText("Recovery code")).toHaveValue("wrong");
    expect(localStorage.getItem("ohm_session_hint")).toBeNull();
    expect(getToken()).toBeNull();
  });

  it("says where the code came from, and what to do without one", async () => {
    renderView();
    expect(
      await screen.findByLabelText("Recovery code"),
    ).toHaveAccessibleDescription(/ohm-recovery-code\.txt/);
    expect(
      screen.getByRole("link", { name: "create a new account" }),
    ).toHaveAttribute("href", expect.stringMatching(/^\/register/));
  });

  it("shows no form at all when the node has recovery closed", async () => {
    server.use(
      http.get("*/v1/api/identity/security-policy", () =>
        HttpResponse.json({
          ...securityPolicyFixture,
          mode: "shielded",
          open_registration: false,
        }),
      ),
    );
    renderView();

    expect(
      await screen.findByText("Recovery codes are turned off on this node"),
    ).toBeInTheDocument();
    expect(screen.queryByLabelText(/recovery code/i)).not.toBeInTheDocument();
  });
});
