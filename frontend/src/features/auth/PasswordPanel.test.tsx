import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { server } from "../../test/msw/server";
import { whoamiAdminFixture } from "../../test/fixtures";
import { AuthProvider, useAuth } from "../../context/AuthContext";
import { PasswordPanel } from "./PasswordPanel";
import { markSessionHint } from "./sessionHint";

const sent = vi.fn();
const opened = vi.fn();

function nodeAnswers(status: number, body: object) {
  server.use(
    http.post("*/v1/api/identity/password", async ({ request }) => {
      sent(await request.json());
      return HttpResponse.json(body, { status });
    }),
  );
}

function SignedIn() {
  return <p>{useAuth().signedIn ? "signed in" : "signed out"}</p>;
}

async function openAndSend(current: string, next: string) {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <AuthProvider>
        <SignedIn />
        <PasswordPanel />
      </AuthProvider>
    </QueryClientProvider>,
  );
  const user = userEvent.setup();
  await user.click(screen.getByRole("button", { name: "Change password" }));
  if (current) {
    await user.type(screen.getByLabelText("Current password"), current);
  }
  if (next) await user.type(screen.getByLabelText("New password"), next);
  await user.click(screen.getByRole("button", { name: "Set new password" }));
}

beforeEach(() => {
  localStorage.clear();
  sent.mockClear();
  opened.mockClear();
  markSessionHint();
  server.use(
    http.post("*/v1/api/identity/form-opened", () => {
      opened();
      return new HttpResponse(null, { status: 204 });
    }),
  );
});

describe("PasswordPanel", () => {
  it("shows when an admin's link was used to get in", async () => {
    server.use(
      http.get("*/v1/api/identity/whoami", () =>
        HttpResponse.json({
          ...whoamiAdminFixture,
          link_uses: [{ at: "2026-01-02T12:00:00", by: "Grace" }],
        }),
      ),
    );
    render(
      <QueryClientProvider client={new QueryClient()}>
        <AuthProvider>
          <PasswordPanel />
        </AuthProvider>
      </QueryClientProvider>,
    );

    expect(
      await screen.findByText(
        /link from an admin was used.*2026.*made by Grace/,
      ),
    ).toBeInTheDocument();
  });

  it("sends both passwords, says it worked and puts the form away", async () => {
    nodeAnswers(200, { success: true, message: "Password changed." });
    await openAndSend("correct horse", "brand new horse");
    expect(await screen.findByText(/Your password is changed/)).toBeVisible();
    expect(sent).toHaveBeenCalledWith({
      current_password: "correct horse",
      new_password: "brand new horse",
    });
    expect(screen.queryByLabelText("New password")).not.toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Change password" }),
    ).toHaveFocus();
    expect(screen.getByText("signed in")).toBeInTheDocument();
    // The operator's numbers are about people getting in.
    expect(opened).not.toHaveBeenCalled();
  });

  it("checks both fields before asking the node", async () => {
    nodeAnswers(500, {});
    await openAndSend("", "short");
    expect(screen.getByLabelText("Current password")).toHaveFocus();
    expect(screen.getByLabelText("New password")).toHaveAccessibleDescription(
      /This one has 5/,
    );
    expect(sent).not.toHaveBeenCalled();
  });

  it("puts a wrong current password beside that field, and stays signed in", async () => {
    nodeAnswers(403, {
      detail: "That is not your current password.",
      reason: "wrong_credentials",
    });
    await openAndSend("wrong horse", "brand new horse");
    await vi.waitFor(() =>
      expect(screen.getByLabelText("Current password")).toHaveFocus(),
    );
    expect(
      screen.getByLabelText("Current password"),
    ).toHaveAccessibleDescription(/not your current password/);
    expect(screen.getByLabelText("New password")).toHaveValue(
      "brand new horse",
    );
    expect(screen.getByText("signed in")).toBeInTheDocument();
  });

  it("says why a common password is refused", async () => {
    nodeAnswers(422, {
      detail: "Many people use that password. Choose another.",
      reason: "password_common",
    });
    await openAndSend("correct horse", "password123");
    await vi.waitFor(() =>
      expect(screen.getByLabelText("New password")).toHaveFocus(),
    );
    expect(screen.getByLabelText("New password")).toHaveAccessibleDescription(
      /Many people use that password/,
    );
  });

  it("notices that the session has ended", async () => {
    nodeAnswers(401, { detail: "API key has expired" });
    server.use(
      http.get("*/v1/api/identity/whoami", () =>
        HttpResponse.json({ detail: "API key has expired" }, { status: 401 }),
      ),
    );
    await openAndSend("correct horse", "brand new horse");
    expect(await screen.findByText("signed out")).toBeInTheDocument();
  });
});
