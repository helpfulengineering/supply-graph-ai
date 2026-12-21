import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { SiteFooter } from "./SiteFooter";

function renderFooter() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <SiteFooter />
    </QueryClientProvider>,
  );
}

describe("SiteFooter", () => {
  it("links the source to this project's repository", () => {
    renderFooter();

    const link = screen.getByRole("link", { name: "OpenSource" });
    expect(link).toHaveAttribute(
      "href",
      expect.stringMatching(
        /^https:\/\/github\.com\/helpfulengineering\/supply-graph-ai\/tree\//,
      ),
    );
  });
});
