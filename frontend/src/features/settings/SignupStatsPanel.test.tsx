import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { server } from "../../test/msw/server";
import type { SignupDay } from "../../api/ohm/identity";
import { SignupStatsPanel } from "./SignupStatsPanel";

const NONE = { opened: 0, succeeded: 0, refused: 0, failed: 0, reasons: {} };

function day(daysAgo: number, changes: Partial<SignupDay>): SignupDay {
  return {
    date: new Date(Date.now() - daysAgo * 86_400_000)
      .toISOString()
      .slice(0, 10),
    sign_up: NONE,
    sign_in: NONE,
    recovery: NONE,
    nobody_joined: false,
    server_fault: false,
    ...changes,
  };
}

function renderWith(days: SignupDay[], status = 200) {
  server.use(
    http.get("*/v1/api/identity/signup-stats", () =>
      HttpResponse.json(status === 200 ? days : { detail: "boom" }, { status }),
    ),
  );
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  render(
    <QueryClientProvider client={client}>
      <SignupStatsPanel />
    </QueryClientProvider>,
  );
}

describe("SignupStatsPanel", () => {
  it("says whether anyone failed to join this week, and why", async () => {
    renderWith([
      day(0, {
        sign_up: {
          ...NONE,
          succeeded: 2,
          refused: 1,
          reasons: { invite_expired: 1 },
        },
      }),
      day(6, {
        sign_up: {
          ...NONE,
          succeeded: 1,
          refused: 3,
          failed: 1,
          reasons: { username_taken: 3, server_fault: 1 },
        },
      }),
      day(7, {
        sign_up: { ...NONE, refused: 9, reasons: { invite_revoked: 9 } },
      }),
    ]);

    expect(
      await screen.findByText(
        "Last 7 days: 3 accounts created. 5 attempts did not work: username taken 3, invite expired 1, fault on this node 1.",
      ),
    ).toBeInTheDocument();
  });

  it("puts the days to look into where they are seen without a click", async () => {
    renderWith([
      day(0, { sign_in: { ...NONE, opened: 1, succeeded: 1 } }),
      day(1, {
        nobody_joined: true,
        sign_up: {
          ...NONE,
          opened: 4,
          refused: 2,
          reasons: { invite_expired: 2 },
        },
      }),
      day(2, {
        server_fault: true,
        sign_in: { ...NONE, failed: 1, reasons: { server_fault: 1 } },
      }),
    ]);

    const heading = await screen.findByRole("heading", {
      name: "Days to look into",
    });
    const flagged = within(heading.parentElement!);
    expect(flagged.getByText("Nobody could join")).toBeVisible();
    expect(flagged.getByText("Fault on this node")).toBeVisible();
    expect(
      flagged.getByText(
        "Sign-up: opened 4, worked 0, did not work 2 (invite expired 2)",
      ),
    ).toBeVisible();
    expect(flagged.queryByText(/worked 1/)).not.toBeInTheDocument();

    const quiet = screen.getByText(/Sign-in: opened 1, worked 1/);
    expect(quiet).not.toBeVisible();
    await userEvent.click(screen.getByText("Every day, last 30 days"));
    expect(quiet).toBeVisible();
  });

  it("says so when nobody tried", async () => {
    renderWith([]);
    expect(
      await screen.findByText(
        "Last 7 days: nobody tried to create an account.",
      ),
    ).toBeInTheDocument();
    expect(screen.queryByText("Every day, last 30 days")).toBeNull();
  });

  it("does not pass off a failure to load as nobody trying", async () => {
    renderWith([], 500);
    expect(
      await screen.findByRole("button", { name: "Try again" }),
    ).toBeInTheDocument();
    expect(screen.queryByText(/nobody tried/)).toBeNull();
  });
});
