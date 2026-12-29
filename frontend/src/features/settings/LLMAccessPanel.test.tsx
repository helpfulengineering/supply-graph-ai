import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { AuthProvider } from "../../context/AuthContext";
import { llmAccessFixture } from "../../test/fixtures";
import { server } from "../../test/msw/server";
import { LLMAccessPanel } from "./LLMAccessPanel";

/** A node that keeps what it is told, and what it was told. */
function node(over: Partial<typeof llmAccessFixture> = {}) {
  let state = { ...llmAccessFixture, ...over };
  const saved: unknown[] = [];
  server.use(
    http.get("*/v1/api/llm/access", () => HttpResponse.json(state)),
    http.put("*/v1/api/llm/access", async ({ request }) => {
      const body = (await request.json()) as object;
      saved.push(body);
      state = { ...state, ...body };
      return HttpResponse.json(state);
    }),
  );
  render(
    <QueryClientProvider
      client={
        new QueryClient({ defaultOptions: { queries: { retry: false } } })
      }
    >
      <AuthProvider>
        <LLMAccessPanel />
      </AuthProvider>
    </QueryClientProvider>,
  );
  return saved;
}

const radio = (name: RegExp) => screen.findByRole("radio", { name });
const save = () => screen.getByRole("button", { name: "Save" });

describe("LLMAccessPanel", () => {
  it("shows the setting in force and saves another", async () => {
    const saved = node();
    expect(await radio(/^Signed-in members/)).toBeChecked();
    expect(save()).toBeDisabled();

    await userEvent.click(await radio(/^Off/));
    await userEvent.click(save());

    expect(await screen.findByRole("status")).toHaveTextContent(/^Saved/);
    expect(saved).toEqual([{ access: "off" }]);
    expect(await radio(/^Off/)).toBeChecked();
  });

  it("opens to everyone only once the operator accepts who pays", async () => {
    const saved = node();
    await userEvent.click(await radio(/^Everyone/));
    expect(save()).toBeDisabled();

    await userEvent.click(
      screen.getByRole("checkbox", { name: /strangers can spend/ }),
    );
    const limit = screen.getByRole("spinbutton", { name: /Runs a day/ });
    expect(limit).toHaveValue(20);
    await userEvent.clear(limit);
    expect(save()).toBeDisabled();
    await userEvent.type(limit, "5");
    await userEvent.click(save());

    await waitFor(() =>
      expect(saved).toEqual([
        { access: "everyone", signed_out_runs_per_day: 5 },
      ]),
    );
  });

  it("does not carry an acceptance over to a second change of mind", async () => {
    node();
    await userEvent.click(await radio(/^Everyone/));
    await userEvent.click(screen.getByRole("checkbox"));
    await userEvent.click(await radio(/^Off/));
    await userEvent.click(await radio(/^Everyone/));
    expect(screen.getByRole("checkbox")).not.toBeChecked();
  });

  it("changes the limit on an open node without asking again", async () => {
    node({ access: "everyone", signed_out_runs_today: 7 });
    expect(await screen.findByText(/Used today: 7/)).toBeInTheDocument();
    expect(screen.queryByRole("checkbox")).toBeNull();
    expect(save()).toBeDisabled();
    await userEvent.type(screen.getByRole("spinbutton"), "0");
    expect(save()).toBeEnabled();
  });

  it("is locked, and says by what, when the server holds it off", async () => {
    node({ access: "off", locked_by: "LLM_ENABLED" });
    expect(await screen.findByText("LLM_ENABLED=false")).toBeInTheDocument();
    for (const option of screen.getAllByRole("radio"))
      expect(option).toBeDisabled();
  });

  it("says why Everyone cannot be chosen", async () => {
    node({ everyone_allowed: false });
    expect(await radio(/^Everyone.*Ruled out by/)).toBeDisabled();
    expect(await radio(/^Off/)).toBeEnabled();
  });

  it("says when no provider is connected", async () => {
    node({ provider_connected: false });
    expect(
      await screen.findByText(/No provider is connected/),
    ).toBeInTheDocument();
  });

  it("shows the node's reason when a change is refused", async () => {
    node();
    server.use(
      http.put("*/v1/api/llm/access", () =>
        HttpResponse.json({ detail: "Held by the server." }, { status: 409 }),
      ),
    );
    await userEvent.click(await radio(/^Off/));
    await userEvent.click(save());
    expect(await screen.findByText(/Held by the server/)).toBeInTheDocument();
  });
});
