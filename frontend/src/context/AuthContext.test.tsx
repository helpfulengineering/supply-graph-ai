import {
  QueryClient,
  QueryClientProvider,
  useQuery,
} from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import { delay, http, HttpResponse } from "msw";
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

describe("a key pasted while signed in", () => {
  beforeEach(() => {
    server.use(
      http.get("*/v1/api/identity/whoami", ({ request }) =>
        HttpResponse.json({
          name: request.headers.get("Authorization") ?? "Ada",
          permissions: ["read"],
        }),
      ),
    );
  });

  it("is used, until the person signs in again", async () => {
    const auth = renderAuth();
    await waitFor(() => expect(auth.current.user?.name).toBe("Ada"));

    await act(() => auth.current.setToken("script-key"));
    await waitFor(() =>
      expect(auth.current.user?.name).toBe("Bearer script-key"),
    );

    await act(() => auth.current.noteSession());
    await waitFor(() => expect(auth.current.user?.name).toBe("Ada"));
    expect(auth.current.token).toBeNull();
  });
});

describe("records on screen when who is signed in changes", () => {
  let live: boolean;

  function renderWithRecords() {
    live = true;
    whoami(200);
    server.use(
      http.post("*/v1/api/identity/logout", async () => {
        await delay(50);
        live = false;
        return HttpResponse.json({ signed_out: true });
      }),
    );
    const client = new QueryClient();
    return renderHook(
      () => {
        const auth = useAuth();
        const records = useQuery({
          queryKey: ["okh-list"],
          queryFn: () => (live ? "private" : "public"),
          staleTime: Infinity,
        });
        return { auth, records: records.data };
      },
      {
        wrapper: ({ children }: { children: ReactNode }) => (
          <QueryClientProvider client={client}>
            <AuthProvider>{children}</AuthProvider>
          </QueryClientProvider>
        ),
      },
    ).result;
  }

  it("are asked for again once the session is over", async () => {
    const page = renderWithRecords();
    await waitFor(() => expect(page.current.records).toBe("private"));
    act(() => page.current.auth.clear());
    await waitFor(() => expect(page.current.records).toBe("public"));
  });

  it("stay put when someone signs in again, so a form keeps its text", async () => {
    const page = renderWithRecords();
    await waitFor(() => expect(page.current.records).toBe("private"));
    live = false;
    await act(() => page.current.auth.noteSession());
    expect(page.current.records).toBe("private");
  });
});
