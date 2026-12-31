import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { delay, http, HttpResponse } from "msw";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { server } from "../../test/msw/server";
import { logoutSession } from "../../api/ohm/identity";
import { AuthProvider } from "../../context/AuthContext";
import { SignInForm, SignUpForm } from "./AccountForms";

const onDone = vi.fn();
const sent = vi.fn();

function renderForm(form: React.ReactNode) {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <AuthProvider>{form}</AuthProvider>
    </QueryClientProvider>,
  );
  return userEvent.setup();
}

function registerAnswers(status: number, detail: string, reason?: string) {
  server.use(
    http.post("*/v1/api/identity/register", () => {
      sent();
      return HttpResponse.json({ detail, reason }, { status });
    }),
  );
}

beforeEach(() => {
  localStorage.clear();
  onDone.mockClear();
  sent.mockClear();
});

describe("SignUpForm", () => {
  it("states each rule before anything is typed", () => {
    renderForm(<SignUpForm onDone={onDone} />);
    expect(screen.getByLabelText("Username")).toHaveAccessibleDescription(
      /3 to 32 characters.*Not an email address/,
    );
    expect(screen.getByLabelText("Password")).toHaveAccessibleDescription(
      /At least 10 characters/,
    );
    expect(screen.getByLabelText("Display name")).toHaveAccessibleDescription(
      /other people see/,
    );
  });

  it("says what is wrong beside each field, without asking the node", async () => {
    registerAnswers(500, "should not be asked");
    const user = renderForm(<SignUpForm onDone={onDone} />);
    await user.type(screen.getByLabelText("Username"), "ada@example.org");
    await user.type(screen.getByLabelText("Password"), "short");
    await user.click(screen.getByRole("button", { name: "Create account" }));

    const username = screen.getByLabelText("Username");
    expect(username).toBeInvalid();
    expect(username).toHaveAccessibleDescription(/Leave out the @/);
    expect(username).toHaveFocus();
    expect(screen.getByLabelText("Password")).toHaveAccessibleDescription(
      /This one has 5/,
    );
    expect(screen.getByLabelText("Display name")).toHaveAccessibleDescription(
      /Enter a display name/,
    );
    expect(sent).not.toHaveBeenCalled();
  });

  it("keeps what was typed when the username is taken, and points at it", async () => {
    registerAnswers(409, "That username is already taken.", "username_taken");
    const user = renderForm(<SignUpForm onDone={onDone} />);
    await user.type(screen.getByLabelText("Username"), "ada");
    await user.type(screen.getByLabelText("Password"), "correct horse");
    await user.type(screen.getByLabelText("Display name"), "Ada");
    await user.click(screen.getByRole("button", { name: "Create account" }));

    await vi.waitFor(() =>
      expect(screen.getByLabelText("Username")).toHaveFocus(),
    );
    expect(screen.getByLabelText("Username")).toHaveAccessibleDescription(
      /taken\. Choose another/,
    );
    expect(screen.getByLabelText("Password")).toHaveValue("correct horse");
    expect(screen.getByLabelText("Display name")).toHaveValue("Ada");
    expect(onDone).not.toHaveBeenCalled();
  });

  it("shows and hides the password", async () => {
    const user = renderForm(<SignUpForm onDone={onDone} />);
    const password = screen.getByLabelText("Password");
    expect(password).toHaveAttribute("type", "password");
    await user.click(screen.getByRole("button", { name: "Show password" }));
    expect(password).toHaveAttribute("type", "text");
    await user.click(screen.getByRole("button", { name: "Hide password" }));
    expect(password).toHaveAttribute("type", "password");
  });
});

describe("SignInForm", () => {
  it("waits for a sign-out that is still going", async () => {
    // Its answer deletes the session cookie, whichever session that is by then.
    const order: string[] = [];
    server.use(
      http.post("*/v1/api/identity/logout", async () => {
        await delay(300);
        order.push("signed out");
        return new HttpResponse(null, { status: 204 });
      }),
      http.post("*/v1/api/identity/login", () => {
        order.push("sign-in sent");
        return HttpResponse.json({});
      }),
    );
    const user = renderForm(<SignInForm onDone={onDone} />);
    await user.type(screen.getByLabelText("Username"), "ada");
    await user.type(screen.getByLabelText("Password"), "correct horse");
    void logoutSession();
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    await vi.waitFor(() => expect(onDone).toHaveBeenCalled());
    expect(order).toEqual(["signed out", "sign-in sent"]);
  });

  it("still signs in when the sign-out never got through", async () => {
    server.use(
      http.post("*/v1/api/identity/logout", () => HttpResponse.error()),
      http.post("*/v1/api/identity/login", () => HttpResponse.json({})),
    );
    const user = renderForm(<SignInForm onDone={onDone} />);
    await user.type(screen.getByLabelText("Username"), "ada");
    await user.type(screen.getByLabelText("Password"), "correct horse");
    logoutSession().catch(() => undefined);
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    await vi.waitFor(() => expect(onDone).toHaveBeenCalled());
  });

  it("announces a refusal and has the way to recovery beside it", async () => {
    server.use(
      http.post("*/v1/api/identity/login", () =>
        HttpResponse.json(
          {
            detail: "Username or password is incorrect.",
            reason: "wrong_credentials",
          },
          { status: 401 },
        ),
      ),
    );
    const user = renderForm(<SignInForm onDone={onDone} />);
    await user.type(screen.getByLabelText("Username"), "ada");
    await user.type(screen.getByLabelText("Password"), "wrong");
    await user.click(screen.getByRole("button", { name: "Sign in" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      /set a new password with your recovery code/,
    );
    expect(
      screen.getByRole("link", { name: "Forgot your password?" }),
    ).toHaveAttribute("href", expect.stringMatching(/^\/recover/));
    expect(screen.getByLabelText("Username")).toHaveValue("ada");
  });
});
