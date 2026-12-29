import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { server } from "../../test/msw/server";
import { ApiError } from "../../api/ohm/client";
import { llmAccessFixture } from "../../test/fixtures";
import { AuthProvider } from "../../context/AuthContext";
import { ToastProvider } from "../../components/ui/Toast";
import { GenerateView, generationErrorMessage } from "./GenerateView";

function renderView() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <ToastProvider>
        <AuthProvider>
          <GenerateView />
        </AuthProvider>
      </ToastProvider>
    </QueryClientProvider>,
  );
}

describe("generationErrorMessage", () => {
  it("explains a 404 without blaming the user", () => {
    const msg = generationErrorMessage(new ApiError(404, "Not Found"));
    expect(msg).toContain("private");
    expect(msg).toContain("public repositories");
  });

  it("translates 429 into the shared-quota situation, not a status code", () => {
    const msg = generationErrorMessage(new ApiError(429, "Too Many Requests"));
    expect(msg).toContain("rate limit");
    expect(msg).not.toContain("429");
  });

  it("passes through the server's explanation on 422", () => {
    const msg = generationErrorMessage(
      new ApiError(422, "no manifest-like files found"),
    );
    expect(msg).toContain("no manifest-like files found");
  });

  it("keeps 5xx generic rather than leaking internals", () => {
    const msg = generationErrorMessage(
      new ApiError(500, "Traceback: KeyError foo"),
    );
    expect(msg).not.toContain("Traceback");
    expect(msg).toContain("Please try again");
  });

  it("names jobs unavailable on 503", () => {
    expect(generationErrorMessage(new ApiError(503, "disabled"))).toContain(
      "Background generation",
    );
  });

  it("falls back to the message for other 4xx", () => {
    expect(generationErrorMessage(new ApiError(400, "bad url"))).toBe(
      "bad url",
    );
  });

  it("handles a non-Error throw", () => {
    expect(generationErrorMessage("boom")).toBe("Generation failed.");
  });
});

describe("GenerateView — LLM generation without an account (#561)", () => {
  const RAW =
    "LLM-enabled generation requires authentication. Pass Authorization: Bearer <token>, or set no_llm=true.";

  function refuseLlm(bodies: Record<string, unknown>[]) {
    server.use(
      http.post("*/v1/api/okh/generate-from-url/jobs", async ({ request }) => {
        const body = (await request.json()) as Record<string, unknown>;
        bodies.push(body);
        return body.no_llm
          ? HttpResponse.json(
              { batch_id: "b", jobs: [{ job_id: "j", url: "u" }] },
              { status: 202 },
            )
          : HttpResponse.json({ detail: RAW }, { status: 401 });
      }),
    );
  }

  async function generate() {
    await userEvent.type(
      screen.getByLabelText(/Repository URL/i),
      "https://github.com/mitra42/frugal-iot-hw-sensor",
    );
    await userEvent.click(screen.getByRole("button", { name: "Generate" }));
  }

  it("says an account is needed, and where to get one, in plain words", async () => {
    refuseLlm([]);
    renderView();
    await generate();

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(/needs an account on this node/i);
    expect(alert).not.toHaveTextContent("Authorization");
    expect(
      await within(alert).findByRole("button", { name: "Create account" }),
    ).toBeInTheDocument();
    expect(
      within(alert).getByRole("button", { name: "Sign in" }),
    ).toBeInTheDocument();
  });

  it("signing in from the message happens here and keeps the address", async () => {
    refuseLlm([]);
    server.use(
      http.post("*/v1/api/identity/login", () =>
        HttpResponse.json({ name: "mitra", permissions: ["read", "write"] }),
      ),
    );
    renderView();
    await generate();
    await userEvent.click(
      within(await screen.findByRole("alert")).getByRole("button", {
        name: "Sign in",
      }),
    );

    const dialog = await screen.findByRole("dialog", { name: /^Sign in to/ });
    expect(within(dialog).queryByLabelText("Display name")).toBeNull();
    await userEvent.type(within(dialog).getByLabelText("Username"), "mitra");
    await userEvent.type(within(dialog).getByLabelText("Password"), "correct");
    await userEvent.click(
      within(dialog).getByRole("button", { name: "Sign in" }),
    );
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(screen.getByLabelText(/Repository URL/i)).toHaveValue(
      "https://github.com/mitra42/frugal-iot-hw-sensor",
    );
  });

  it("reruns the same URL without the language model from the message", async () => {
    const bodies: Record<string, unknown>[] = [];
    refuseLlm(bodies);
    renderView();
    await generate();

    await userEvent.click(
      await screen.findByRole("button", {
        name: "Generate without the language model",
      }),
    );
    await waitFor(() => expect(bodies).toHaveLength(2));
    expect(bodies[1]).toMatchObject({
      urls: ["https://github.com/mitra42/frugal-iot-hw-sensor"],
      no_llm: true,
    });
  });

  it("signing up from the message keeps the address for another try with the model", async () => {
    const bodies: Record<string, unknown>[] = [];
    refuseLlm(bodies);
    renderView();
    await generate();

    await userEvent.click(
      await screen.findByRole("button", { name: "Create account" }),
    );
    const dialog = await screen.findByRole("dialog");
    expect(dialog).toHaveTextContent("OHM Node");
    expect(dialog).toHaveTextContent("the operator of this node");
    await userEvent.type(within(dialog).getByLabelText("Username"), "mitra");
    await userEvent.type(
      within(dialog).getByLabelText("Password"),
      "correct horse",
    );
    await userEvent.type(
      within(dialog).getByLabelText("Display name"),
      "Mitra",
    );
    await userEvent.click(
      within(dialog).getByRole("button", { name: "Create account" }),
    );
    await userEvent.click(
      await screen.findByRole("checkbox", { name: /saved/i }),
    );
    await userEvent.click(screen.getByRole("button", { name: "Continue" }));

    expect(screen.getByLabelText(/Repository URL/i)).toHaveValue(
      "https://github.com/mitra42/frugal-iot-hw-sensor",
    );
    await userEvent.click(screen.getByRole("button", { name: "Generate" }));
    await waitFor(() => expect(bodies).toHaveLength(2));
    expect(bodies[1]).toMatchObject({
      urls: ["https://github.com/mitra42/frugal-iot-hw-sensor"],
    });
    expect(bodies[1].no_llm).not.toBe(true);
  });
});

describe("GenerateView — save for an organisation", () => {
  it("saves a generated design for the caller's only organisation", async () => {
    sessionStorage.setItem("ohm_api_key", "test-token");
    const organisations: Array<string | null> = [];
    const manifest = {
      title: "Widget",
      version: "1.0.0",
      function: "Holds things",
      documentation_language: "en",
      licensor: { name: "Ada" },
      license: { hardware: "MIT" },
    };
    server.use(
      http.get("*/v1/api/identity/affiliations", () =>
        HttpResponse.json([
          {
            space_did: "did:key:zFab",
            display_name: "FabLab",
            expires_at: "2026-12-01T00:00:00Z",
          },
        ]),
      ),
      http.post("*/v1/api/okh/generate-from-url/jobs", () =>
        HttpResponse.json(
          {
            batch_id: "b",
            jobs: [{ job_id: "j", url: "https://github.com/acme/widget" }],
          },
          { status: 202 },
        ),
      ),
      http.get("*/v1/api/okh/generate-from-url/jobs/j", () =>
        HttpResponse.json({ state: "SUCCESS", manifest }),
      ),
      http.get("*/v1/api/okh/generate-from-url/jobs/j/events", () =>
        HttpResponse.json({ events: [] }),
      ),
      http.post("*/v1/api/okh/create", ({ request }) => {
        organisations.push(
          new URL(request.url).searchParams.get("on_behalf_of"),
        );
        return HttpResponse.json(
          { success: true, message: "created", okh: { id: "okh-1" } },
          { status: 201 },
        );
      }),
    );

    try {
      renderView();
      await userEvent.type(
        screen.getByLabelText(/Repository URL/i),
        "https://github.com/acme/widget",
      );
      await userEvent.click(screen.getByRole("button", { name: "Generate" }));
      expect(
        await screen.findByRole(
          "option",
          { name: "FabLab" },
          { timeout: 3000 },
        ),
      ).toBeInTheDocument();
      await waitFor(() =>
        expect(
          screen.getByRole("combobox", { name: /on behalf of/i }),
        ).toHaveValue("did:key:zFab"),
      );
      await userEvent.click(
        screen.getByRole("button", { name: "Save to this node" }),
      );
      await waitFor(() => expect(organisations).toEqual(["did:key:zFab"]));
    } finally {
      sessionStorage.removeItem("ohm_api_key");
    }
  });
});

describe("GenerateView — before a run", () => {
  it("says what will happen, in the stage names a reader can act on", () => {
    renderView();
    expect(screen.getByText("What will happen")).toBeInTheDocument();
    // The user-facing labels, not the pipeline's own stage keys.
    expect(screen.getByText("Reading repository")).toBeInTheDocument();
    expect(screen.getByText("Enhancing with AI")).toBeInTheDocument();
    expect(screen.queryByText("bom_verification")).not.toBeInTheDocument();
  });

  it("drops the model stage from the plan when the run will skip it", async () => {
    const user = userEvent.setup();
    renderView();
    await user.click(screen.getByLabelText("Skip the language model"));
    // Promising a stage that will not run is worse than saying nothing.
    expect(screen.queryByText("Enhancing with AI")).not.toBeInTheDocument();
    expect(screen.getByText("Reading repository")).toBeInTheDocument();
  });

  it("offers a way back in for a record already on disk", () => {
    renderView();
    expect(screen.getByText("Re-open a past run")).toBeInTheDocument();
    expect(screen.getByLabelText("Generation record")).toBeInTheDocument();
  });
});

describe("GenerateView — whether the language model runs", () => {
  const access = (over: Partial<typeof llmAccessFixture>) =>
    server.use(
      http.get("*/v1/api/llm/access", () =>
        HttpResponse.json({ ...llmAccessFixture, ...over }),
      ),
    );

  function finishesWith(llm_status: string, bodies: unknown[] = []) {
    server.use(
      http.post("*/v1/api/okh/generate-from-url/jobs", async ({ request }) => {
        bodies.push(await request.json());
        return HttpResponse.json(
          {
            batch_id: "b",
            jobs: [
              {
                job_id: `j${bodies.length}`,
                url: "https://github.com/acme/widget",
              },
            ],
          },
          { status: 202 },
        );
      }),
      http.get("*/v1/api/okh/generate-from-url/jobs/:id", () =>
        HttpResponse.json({
          state: "SUCCESS",
          manifest: { title: "Widget" },
          quality_report: { overall_quality: 0.5, llm_status },
        }),
      ),
      http.get("*/v1/api/okh/generate-from-url/jobs/:id/events", () =>
        HttpResponse.json({ events: [] }),
      ),
    );
  }

  async function generate() {
    await userEvent.type(
      screen.getByLabelText(/Repository URL/i),
      "https://github.com/acme/widget",
    );
    await userEvent.click(screen.getByRole("button", { name: "Generate" }));
  }

  it.each([
    [{}, /The language model will be used/],
    [{ will_run: false, reason: "disabled" }, /switched off on this node/],
    [{ will_run: false, reason: "not_configured" }, /no provider is connected/],
    [{ will_run: false, reason: "needs_account" }, /needs an account here/],
    [{ will_run: false, reason: "daily_limit" }, /for visitors are used up/],
  ])("says so before the run: %o", async (over, text) => {
    access(over);
    renderView();
    expect(await screen.findByText(text)).toBeInTheDocument();
    // The plan must agree with the line above it.
    const stage = screen.queryByText("Enhancing with AI");
    if ("will_run" in over) expect(stage).toBeNull();
    else expect(stage).toBeInTheDocument();
  });

  it("says so when the person chose to skip it", async () => {
    renderView();
    await screen.findByText(/will be used/);
    await userEvent.click(screen.getByLabelText("Skip the language model"));
    expect(screen.getByText(/you chose to skip it/)).toBeInTheDocument();
  });

  it("offers a run with the model after one without, on the same repository", async () => {
    const bodies: unknown[] = [];
    finishesWith("not_requested", bodies);
    renderView();
    await userEvent.click(screen.getByLabelText("Skip the language model"));
    await generate();

    const again = await screen.findByRole(
      "button",
      { name: "Run again with the language model" },
      { timeout: 3000 },
    );
    expect(screen.getByText(/including anything you changed/)).toBeVisible();
    // The box may have moved on to another repository since.
    await userEvent.clear(screen.getByLabelText(/Repository URL/i));
    await userEvent.click(again);
    await waitFor(() => expect(bodies).toHaveLength(2));
    expect(bodies[0]).toMatchObject({ no_llm: true });
    expect(bodies[1]).toMatchObject({
      urls: ["https://github.com/acme/widget"],
    });
    expect((bodies[1] as { no_llm?: boolean }).no_llm).not.toBe(true);
  });

  it("does not offer a run the node would do without the model again", async () => {
    access({ will_run: false, reason: "disabled" });
    finishesWith("disabled");
    renderView();
    await generate();
    await screen.findByText(/Overall quality/, {}, { timeout: 3000 });
    expect(screen.queryByRole("button", { name: /Run again/ })).toBeNull();
  });

  it("says the model helped, and offers nothing more", async () => {
    finishesWith("used");
    renderView();
    await generate();
    expect(
      await screen.findByText(/helped fill in/, {}, { timeout: 3000 }),
    ).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Run again/ })).toBeNull();
  });

  it("at the daily limit, offers an account or a run without the model", async () => {
    access({ access: "everyone", will_run: false, reason: "daily_limit" });
    server.use(
      http.post("*/v1/api/okh/generate-from-url/jobs", () =>
        HttpResponse.json({ detail: "raw" }, { status: 401 }),
      ),
    );
    renderView();
    await screen.findByText(/for visitors are used up/);
    await generate();
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(/enough language model runs left today/);
    expect(alert).not.toHaveTextContent(/needs an account/);
    expect(
      within(alert).getByRole("button", { name: "Sign in" }),
    ).toBeInTheDocument();
    expect(
      within(alert).getByRole("button", {
        name: "Generate without the language model",
      }),
    ).toBeInTheDocument();
  });
});
