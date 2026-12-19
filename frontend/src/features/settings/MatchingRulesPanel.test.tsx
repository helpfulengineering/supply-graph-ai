import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { server } from "../../test/msw/server";
import { AuthProvider, useAuth } from "../../context/AuthContext";
import { ToastProvider } from "../../components/ui/Toast";
import { MatchingRulesPanel } from "./MatchingRulesPanel";

// The app shows `authFailure` in a banner; the panel under test does not own
// that banner, so a probe stands in for it.
function AuthFailureProbe() {
  const { authFailure } = useAuth();
  return authFailure ? <p data-testid="auth-failure">{authFailure}</p> : null;
}

function renderPanel() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <AuthProvider>
        <ToastProvider>
          <AuthFailureProbe />
          <MatchingRulesPanel />
        </ToastProvider>
      </AuthProvider>
    </QueryClientProvider>,
  );
}

// Five operator buttons that change or read server state, and the call each
// makes. Before #688 none of them said anything when the call failed: a
// forgotten key (401), a refusal (403) and a crash (500) all looked like a
// button that stopped spinning.
const OPERATIONS = [
  {
    name: "Reload from disk",
    button: /^reload from disk$/i,
    method: "post",
    url: "*/v1/api/match/rules/import",
  },
  {
    name: "Export",
    button: /^export$/i,
    method: "post",
    url: "*/v1/api/match/rules/export",
  },
  {
    name: "Check processes",
    button: /^check processes$/i,
    method: "get",
    url: "*/v1/api/taxonomy/validate",
  },
  {
    name: "Reload processes",
    button: /^reload processes$/i,
    method: "post",
    url: "*/v1/api/taxonomy/reload",
  },
  {
    name: "Check file types",
    button: /^check file types$/i,
    method: "get",
    url: "*/v1/api/file-types/validate",
  },
] as const;

function failWith(
  operation: (typeof OPERATIONS)[number],
  status: number,
  detail: string,
) {
  const handler = operation.method === "post" ? http.post : http.get;
  server.use(
    handler(operation.url, () => HttpResponse.json({ detail }, { status })),
  );
}

describe("MatchingRulesPanel failures", () => {
  it.each(OPERATIONS)(
    "says why $name failed instead of going quiet",
    async (operation) => {
      failWith(operation, 500, "the rules directory is unreadable");
      const user = userEvent.setup();
      renderPanel();

      // The loaded-rules list is on screen, so the panel has settled.
      await screen.findByText(/^Loaded rules$/);
      await user.click(screen.getByRole("button", { name: operation.button }));

      expect(await screen.findByRole("alert")).toHaveTextContent(
        /the rules directory is unreadable/i,
      );
    },
  );

  it.each(OPERATIONS)(
    "reports a refused key from $name so the app can ask for one",
    async (operation) => {
      failWith(operation, 401, "Authentication required");
      const user = userEvent.setup();
      renderPanel();

      await screen.findByText(/^Loaded rules$/);
      await user.click(screen.getByRole("button", { name: operation.button }));

      expect(await screen.findByTestId("auth-failure")).toHaveTextContent(
        /authentication required/i,
      );
    },
  );

  it("shows nothing when the operations succeed", async () => {
    const user = userEvent.setup();
    renderPanel();

    await screen.findByText(/^Loaded rules$/);
    await user.click(
      screen.getByRole("button", { name: /^reload processes$/i }),
    );

    // Wait for the call to settle, then check no error appeared.
    await screen.findByRole("button", { name: /^reload processes$/i });
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(screen.queryByTestId("auth-failure")).not.toBeInTheDocument();
  });
});
