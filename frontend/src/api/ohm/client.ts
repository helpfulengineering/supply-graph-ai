/**
 * Typed OHM API client (module 1 of the frontend architecture).
 *
 * Built on `openapi-fetch` over the types generated from the backend OpenAPI
 * spec (`src/api/generated/schema.d.ts`). Paths, query params, and response
 * envelopes are type-checked against the real contract, so backend drift is a
 * compile error. Per-domain wrappers (e.g. `okh.ts`) live alongside this and
 * expose small, intention-revealing functions to the rest of the app.
 *
 * The generated `paths` are rooted at `/api/...`; the versioned app is mounted
 * at `/v1` (proxied to the OHM API in dev), so the base URL is `/v1`.
 */
import createClient from "openapi-fetch";
import type { paths } from "../generated/schema";
import { readCsrfToken, usesSession } from "../../features/auth/sessionHint";
import { authHeader } from "../../features/auth/tokenStorage";

// Absolute base so requests work identically in the browser (real origin +
// dev-proxy) and in the node/jsdom test env, where undici's fetch rejects
// relative URLs. In a browser this resolves to the current origin + /v1.
const origin =
  typeof window !== "undefined" && window.location?.origin
    ? window.location.origin
    : "http://localhost";

/** Versioned API base (origin + /v1). Exported for the rare call that must
 * bypass the generated client — e.g. an endpoint not yet in the committed
 * schema. Prefer `apiClient` (typed) for everything covered by the spec. */
export const apiBaseUrl = `${origin}/v1`;

export const apiClient = createClient<paths>({
  baseUrl: apiBaseUrl,
  credentials: "include",
  fetch: fetchAsAdmin,
});

apiClient.use({
  async onRequest({ request }) {
    // The node reads the key and ignores the cookie when it gets both.
    if (usesSession()) {
      request.headers.delete("Authorization");
    } else {
      const auth = authHeader();
      if (auth.Authorization && !request.headers.has("Authorization")) {
        request.headers.set("Authorization", auth.Authorization);
      }
    }
    const method = request.method.toUpperCase();
    if (method !== "GET" && method !== "HEAD" && method !== "OPTIONS") {
      const csrf = readCsrfToken();
      if (csrf && !request.headers.has("X-OHM-CSRF")) {
        request.headers.set("X-OHM-CSRF", csrf);
      }
    }
    return request;
  },
});

/** Thrown by domain wrappers when a request fails; carries the HTTP status. */
export class ApiError extends Error {
  constructor(
    public readonly status: number,
    message: string,
    public readonly requestId?: string,
    /** Why, when the node says so in a fixed word (sign-up, sign-in, recovery). */
    public readonly reason?: string,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

type AskForPassword = () => Promise<boolean>;
let askInPage: AskForPassword | null = null;
let asking: Promise<boolean> | null = null;
let declined = false;

/** Whoever can show the password box says so here. Returns how to stop. */
export function onAdminPasswordNeeded(ask: AskForPassword): () => void {
  askInPage = ask;
  return () => {
    askInPage = null;
    asking = null;
  };
}

/** Ask an admin for their password, once however many requests need it. */
export function askForAdminPassword(): Promise<boolean> {
  asking ??= (askInPage?.() ?? Promise.resolve(false)).then((unlocked) => {
    asking = null;
    declined = !unlocked;
    return unlocked;
  });
  return asking;
}

/**
 * Send a request. If admin access has locked, ask for the password and send the
 * same one again, so that whoever sent it sees one request that took a while.
 */
export async function fetchAsAdmin(request: Request): Promise<Response> {
  const again = request.clone();
  // Defer to the *current* global fetch on each call rather than the reference
  // captured at module load, so test-time interceptors (MSW) that replace
  // globalThis.fetch after import are honored. No-op difference in the browser.
  const response = await globalThis.fetch(request);
  // They are doing things again, entering their password on a page included.
  if (response.ok && request.method !== "GET") declined = false;
  if (response.status !== 403) return response;
  const body: unknown = await response
    .clone()
    .json()
    .catch(() => undefined);
  const reason = reasonFromError(body);
  if (reason !== "admin_password_needed") return response;
  // After Cancel, do not ask again for something the page only wanted to show.
  const askAgain = request.method !== "GET" || !declined;
  if (askAgain && (await askForAdminPassword())) return globalThis.fetch(again);
  throw new ApiError(
    403,
    "Admin access is locked, so this was not done. Try again and enter your password.",
    requestIdFromError(body, response),
    reason,
  );
}

/** Extract request_id from an OHM error envelope or response header. */
export function requestIdFromError(
  body: unknown,
  response: Response,
): string | undefined {
  const header = response.headers.get("x-request-id");
  if (header) return header;
  if (body && typeof body === "object") {
    const id = (body as { request_id?: unknown }).request_id;
    if (typeof id === "string" && id.trim()) return id;
  }
  return undefined;
}

/** The fixed word a refused sign-up, sign-in or recovery carries. */
export function reasonFromError(body: unknown): string | undefined {
  const reason = (body as { reason?: unknown } | undefined)?.reason;
  return typeof reason === "string" ? reason : undefined;
}

/** Best-effort human message from a JSON error body ({message} or {detail}). */
export function errorMessage(body: unknown, fallback: string): string {
  if (body && typeof body === "object") {
    const b = body as {
      message?: unknown;
      detail?: unknown;
      errors?: Array<{ message?: unknown }>;
    };
    // FastAPI validation errors (422) put an array of {loc, msg} in `detail`.
    // Rendered raw that is "[object Object]"; joined it is a sentence naming
    // the field the server rejected, which is the only part a reader needs.
    if (Array.isArray(b.detail)) {
      const parts = (b.detail as Array<{ loc?: unknown[]; msg?: unknown }>)
        .map((d) => {
          const field = Array.isArray(d.loc)
            ? d.loc.filter((x) => x !== "body").join(".")
            : "";
          const msg = typeof d.msg === "string" ? d.msg : "invalid value";
          return field ? `${field}: ${msg}` : msg;
        })
        .filter(Boolean);
      if (parts.length) return parts.join("; ");
    }
    if (typeof b.detail === "string") return b.detail;
    if (typeof b.message === "string") return b.message;
    const first = b.errors?.[0]?.message;
    if (typeof first === "string") return first;
  }
  return fallback;
}
