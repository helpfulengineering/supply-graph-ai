import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { server } from "../../test/msw/server";
import { ReleaseStamp } from "./ReleaseStamp";

const NEW = "9ff79be63ca34d4d8fd0ea92aa6adae4001a94f4";
const OLD = "f9d60172008e92528344c35a293419f535cb1d2a";

const api = (version: string, build: string) =>
  http.get("*/v1/api/utility/version", () =>
    HttpResponse.json({ version, build }),
  );
const web = (build: string) =>
  http.get("*/build-info.json", () => HttpResponse.json({ build }));

function renderStamp() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <ReleaseStamp />
    </QueryClientProvider>,
  );
}

describe("ReleaseStamp", () => {
  it("names the release and the build when web and API are on the same one", async () => {
    server.use(api("0.17.0", NEW), web(NEW));
    renderStamp();

    const stamp = await screen.findByText("v0.17.0 · 9ff79be");
    expect(stamp).not.toHaveAttribute("data-mismatch");
    expect(stamp).toHaveAttribute("title", expect.stringContaining(NEW));
  });

  it("flags it when the web app and the API are on different builds", async () => {
    server.use(api("0.17.0", NEW), web(OLD));
    renderStamp();

    const stamp = await screen.findByText(
      "v0.17.0 · API 9ff79be · web f9d6017",
    );
    expect(stamp).toHaveAttribute("data-mismatch", "true");
    expect(stamp).toHaveAttribute(
      "title",
      expect.stringMatching(/different builds/i),
    );
  });

  it("still says what it can when the API does not answer", async () => {
    server.use(
      http.get("*/v1/api/utility/version", () =>
        HttpResponse.json({ detail: "down" }, { status: 503 }),
      ),
      web(OLD),
    );
    renderStamp();

    expect(await screen.findByText("web f9d6017")).toBeInTheDocument();
  });

  it("still says what it can when the web build file is missing", async () => {
    server.use(
      api("0.17.0", NEW),
      http.get("*/build-info.json", () => new HttpResponse(null, { status: 404 })),
    );
    renderStamp();

    expect(await screen.findByText("v0.17.0 · API 9ff79be")).toBeInTheDocument();
  });

  it("renders nothing, and does not break the page, when neither answers", async () => {
    server.use(
      http.get("*/v1/api/utility/version", () => HttpResponse.error()),
      http.get("*/build-info.json", () => HttpResponse.error()),
    );
    const { container } = renderStamp();

    // Give both failed requests time to settle.
    await new Promise((resolve) => setTimeout(resolve, 50));
    expect(container).toBeEmptyDOMElement();
  });
});
