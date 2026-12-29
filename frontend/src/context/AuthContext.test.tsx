import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { beforeEach, describe, expect, it } from "vitest";
import type { ReactNode } from "react";
import { server } from "../test/msw/server";
import { ApiError } from "../api/ohm/client";
import { markSessionHint } from "../features/auth/sessionHint";
import { AuthProvider, useAuth } from "./AuthContext";

function whoami(status: number) {
  server.use(
    http.get("*/v1/api/identity/whoami", () =>
      status === 200
        ? HttpResponse.json({ name: "Ada", permissions: ["read", "write"] })
        : HttpResponse.json({ detail: "Not signed in" }, { status }),
    ),
  );
}

function renderAuth() {
  const client = new QueryClient();
  return renderHook(() => useAuth(), {
    wrapper: ({ children }: { children: ReactNode }) => (
      <QueryClientProvider client={client}>
        <AuthProvider>{children}</AuthProvider>
      </QueryClientProvider>
    ),
  }).result;
}

beforeEach(() => {
  sessionStorage.clear();
  localStorage.clear();
  markSessionHint();
});

describe("a session that ends", () => {
  it("is noticed when a request is refused", async () => {
    whoami(200);
    const auth = renderAuth();
    await waitFor(() => expect(auth.current.hasWrite).toBe(true));

    whoami(401);
    act(() => auth.current.reportAuthFailure(new ApiError(401, "no")));
    await waitFor(() => expect(auth.current.sessionEnded).toBe(true));
    expect(auth.current.signedIn).toBe(false);
  });

  // Only after a session that worked: the cache then keeps the 401 on show
  // while it asks again, where a first-ever answer starts from nothing.
  it("does not undo the sign-in that follows it", async () => {
    whoami(200);
    const auth = renderAuth();
    await waitFor(() => expect(auth.current.hasWrite).toBe(true));
    whoami(401);
    act(() => auth.current.reportAuthFailure(new ApiError(401, "no")));
    await waitFor(() => expect(auth.current.sessionEnded).toBe(true));

    whoami(200);
    await act(() => auth.current.noteSession());
    await waitFor(() => expect(auth.current.hasWrite).toBe(true));
    expect(auth.current.sessionEnded).toBe(false);
  });
});
