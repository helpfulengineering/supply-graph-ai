import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { server } from "../../test/msw/server";
import {
  llmCredentialsFixture,
  llmHealthFixture,
  llmProvidersFixture,
} from "../../test/fixtures";
import { AuthProvider } from "../../context/AuthContext";
import { LLMCredentialsPanel } from "./LLMCredentialsPanel";

function renderPanel() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <AuthProvider>
        <LLMCredentialsPanel />
      </AuthProvider>
    </QueryClientProvider>,
  );
}

describe("LLMCredentialsPanel", () => {
  it("marks a credential the node cannot decrypt, and says what to do", async () => {
    renderPanel();

    // The fixture's openai row is stored but unreadable — the production
    // shape: present in the listing, unusable by the runtime.
    expect(await screen.findByText("unreadable")).toBeInTheDocument();
    expect(screen.getByText(/cannot be decrypted/i)).toBeInTheDocument();
    expect(screen.getByText(/Save the key again/i)).toBeInTheDocument();
  });

  it("offers no way to activate a key that cannot be read", async () => {
    renderPanel();
    await screen.findByText("unreadable");

    // anthropic is already active, openai is unreadable — so neither row
    // should offer activation, and the button should be absent entirely.
    expect(screen.queryByRole("button", { name: /make active/i })).toBeNull();
  });
  // The Runtime panel above the form reports the live service. Saving a key
  // swaps the provider in the running service, so the panel has to be asked
  // again; otherwise the operator sees the old model "unhealthy" next to a
  // stored record of the new one and cannot tell whether the fix worked (#670).
  it("refreshes the Runtime panel after a key is saved", async () => {
    const oldModel = "claude-sonnet-4-5-20250929";
    const newModel = "claude-sonnet-5-5";
    let saved = false;
    const provider = (model: string, status: string) => ({
      ...llmProvidersFixture.providers[0],
      model,
      status,
    });
    server.use(
      http.get("*/v1/api/llm/health", () =>
        HttpResponse.json({
          ...llmHealthFixture,
          health_status: saved ? "healthy" : "degraded",
          providers: {
            anthropic: saved
              ? provider(newModel, "healthy")
              : provider(oldModel, "unhealthy"),
          },
        }),
      ),
      http.get("*/v1/api/llm/providers", () =>
        HttpResponse.json({
          ...llmProvidersFixture,
          providers: [
            saved
              ? provider(newModel, "healthy")
              : provider(oldModel, "unhealthy"),
          ],
        }),
      ),
      http.put("*/v1/api/llm/credentials/anthropic", () => {
        saved = true;
        return HttpResponse.json({
          ...llmCredentialsFixture.credentials[0],
          model: newModel,
        });
      }),
    );
    const user = userEvent.setup();
    renderPanel();

    expect(await screen.findByText(oldModel)).toBeInTheDocument();
    expect(screen.getByText("degraded")).toBeInTheDocument();

    await user.type(screen.getByLabelText("Model (optional)"), newModel);
    await user.type(screen.getByLabelText("API key"), "sk-ant-new");
    await user.click(screen.getByRole("button", { name: "Save and activate" }));

    expect(await screen.findByText(newModel)).toBeInTheDocument();
    expect(screen.queryByText(oldModel)).not.toBeInTheDocument();
    expect(screen.queryByText("degraded")).not.toBeInTheDocument();
  });
});
