import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { server } from "../../test/msw/server";
import {
  openedSetupLinkFixture,
  registrationFixture,
} from "../../test/fixtures";
import { mockRouter } from "../../test/nextNavigation";
import { AuthProvider } from "../../context/AuthContext";
import { ToastProvider } from "../../components/ui/Toast";
import { SetupView } from "./SetupView";

const checked = vi.fn();
const sent = vi.fn();

function linkOpens(as: object = {}) {
  server.use(
    http.post("*/v1/api/identity/setup-links/check", async ({ request }) => {
      checked(await request.json());
      return HttpResponse.json({ ...openedSetupLinkFixture, ...as });
    }),
    http.post("*/v1/api/identity/setup-links/use", async ({ request }) => {
      sent(await request.json());
      return HttpResponse.json(registrationFixture);
    }),
  );
}

function linkRefused(status: number, reason: string, detail: string) {
  server.use(
    http.post("*/v1/api/identity/setup-links/check", () => {
      checked();
      return HttpResponse.json({ detail, reason }, { status });
    }),
  );
}

function open(hash = "#a-token") {
  window.location.hash = hash;
  render(
    <QueryClientProvider client={new QueryClient()}>
      <ToastProvider>
        <AuthProvider>
          <SetupView />
        </AuthProvider>
      </ToastProvider>
    </QueryClientProvider>,
  );
  return userEvent.setup();
}

beforeEach(() => {
  checked.mockClear();
  sent.mockClear();
});

describe("SetupView", () => {
  it("lets a new person choose how to sign in, then shows their code", async () => {
    linkOpens();
    const user = open();

    await user.type(await screen.findByLabelText("Username"), "grace");
    await user.type(screen.getByLabelText("Password"), "correct horse");
    expect(screen.getByLabelText("Display name")).toHaveValue("Grace Hopper");
    await user.click(screen.getByRole("button", { name: "Set up account" }));

    expect(
      await screen.findByText(registrationFixture.recovery_code),
    ).toBeInTheDocument();
    expect(sent).toHaveBeenCalledExactlyOnceWith({
      token: "a-token",
      username: "grace",
      password: "correct horse",
      display_name: "Grace Hopper",
    });
    // The spent link is out of the address bar, and was not asked about again.
    expect(window.location.hash).toBe("");
    expect(checked).toHaveBeenCalledOnce();
    expect(screen.queryByText(/old recovery code/)).not.toBeInTheDocument();
  });

  it("does not name the first admin for them, and sends them to Settings", async () => {
    linkOpens({ display_name: "Admin", admin: true });
    const user = open();

    await user.type(await screen.findByLabelText("Username"), "grace");
    expect(screen.getByText(/the admin of this node/)).toBeInTheDocument();
    await user.type(screen.getByLabelText("Password"), "correct horse");
    expect(screen.getByLabelText("Display name")).toHaveValue("");
    await user.type(screen.getByLabelText("Display name"), "Grace");
    const send = screen.getByRole("button", { name: "Set up account" });
    await user.click(send);
    // Long enough for a member, not for an admin
    expect(sent).not.toHaveBeenCalled();
    await user.type(screen.getByLabelText("Password"), " battery");
    await user.click(send);

    await user.click(await screen.findByRole("checkbox"));
    await user.click(screen.getByRole("button", { name: "Continue" }));
    expect(
      screen.getByRole("link", { name: /where this node keeps its data/ }),
    ).toHaveAttribute("href", "/settings/storage");
  });

  it("asks someone who is locked out only for a new password", async () => {
    linkOpens({ kind: "reset", username: "grace" });
    const user = open();

    expect(
      await screen.findByRole("heading", { name: "Your username is grace" }),
    ).toBeInTheDocument();
    expect(screen.queryByLabelText("Username")).not.toBeInTheDocument();
    await user.type(screen.getByLabelText("New password"), "correct horse");
    await user.click(screen.getByRole("button", { name: "Set new password" }));

    expect(
      await screen.findByText(/old recovery code no longer works/i),
    ).toBeInTheDocument();
    expect(sent).toHaveBeenCalledExactlyOnceWith({
      token: "a-token",
      password: "correct horse",
    });
    await user.click(screen.getByRole("checkbox"));
    await user.click(screen.getByRole("button", { name: "Continue" }));
    expect(mockRouter.push).toHaveBeenCalledWith("/account");
  });

  it("says why a link does not work and who to ask", async () => {
    linkRefused(400, "setup_link_used", "That link has already been used.");
    open();

    expect(
      await screen.findByText("This link does not work"),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/already been used\. To get a new link, contact/),
    ).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Try again" })).toBeNull();
  });

  it("does not blame the link when the node is at fault", async () => {
    linkRefused(500, "server_fault", "Internal error");
    const user = open();

    await screen.findByText("The link was not checked");
    linkOpens();
    await user.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByLabelText("Username")).toBeInTheDocument();
  });

  it("says when the end of the link is missing, and reads one pasted later", async () => {
    linkOpens();
    open("");

    expect(
      await screen.findByText(/Part of the link is missing/),
    ).toBeInTheDocument();
    expect(checked).not.toHaveBeenCalled();
    act(() => {
      window.location.hash = "#a-token";
    });
    expect(await screen.findByLabelText("Username")).toBeInTheDocument();
  });
});
