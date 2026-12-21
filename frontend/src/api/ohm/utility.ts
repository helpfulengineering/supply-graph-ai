import { apiBaseUrl, apiClient, ApiError, errorMessage } from "./client";
import type { components } from "../generated/schema";

/**
 * Generated from the route's response model (#373).
 *
 * `id` is the key the API matches on; `name` is for reading. Nothing declared
 * that before, which is how the match view came to send the second where the
 * first was required (#369).
 */
export type Domain = components["schemas"]["Domain"];

/** Available matching domains (manufacturing, cooking, …). */
export async function fetchDomains(): Promise<Domain[]> {
  const { data, error, response } = await apiClient.GET("/api/utility/domains");
  if (error || !response.ok) {
    throw new ApiError(
      response.status,
      errorMessage(error, `Failed to load domains (HTTP ${response.status})`),
    );
  }
  return data?.data.domains ?? [];
}

/**
 * Server-configured default domain (`OHM_DEFAULT_DOMAIN`) for first-time
 * visitors — e.g. a cooking-domain instance can default new browsers to
 * "cooking" instead of the hardcoded "manufacturing" fallback. Returns null on
 * any failure rather than throwing, since callers treat this as a
 * nice-to-have seed, not a hard requirement.
 */
export async function fetchDefaultDomain(): Promise<string | null> {
  try {
    const { data, error, response } = await apiClient.GET("/api/utility/domains");
    if (error || !response.ok) return null;
    return data?.data.default_domain ?? null;
  } catch {
    return null;
  }
}

export interface SystemMetrics {
  total_requests: number;
  recent_requests_1h: number;
  active_requests: number;
  total_errors: number;
}

/** System metrics for the dashboard health panel. */
export async function fetchMetrics(): Promise<SystemMetrics> {
  const { data, error, response } = await apiClient.GET("/api/utility/metrics");
  if (error || !response.ok) {
    throw new ApiError(
      response.status,
      errorMessage(error, `Failed to load metrics (HTTP ${response.status})`),
    );
  }
  const d =
    (
      data as {
        data?: {
          total_requests?: number;
          recent_requests_1h?: number;
          active_requests?: number;
          error_summary?: { total_errors?: number };
        };
      }
    )?.data ?? {};
  return {
    total_requests: d.total_requests ?? 0,
    recent_requests_1h: d.recent_requests_1h ?? 0,
    active_requests: d.active_requests ?? 0,
    total_errors: d.error_summary?.total_errors ?? 0,
  };
}

/** What the API says it is running (#704). */
export type ApiRelease = components["schemas"]["VersionResponse"];

export async function fetchApiRelease(): Promise<ApiRelease> {
  const { data, error, response } = await apiClient.GET("/api/utility/version");
  if (error || !data) {
    throw new ApiError(
      response.status,
      errorMessage(error, `Failed to load the API version (HTTP ${response.status})`),
    );
  }
  return data;
}

/**
 * The commit the web image was built from, which the image carries as
 * `/build-info.json` (written by the Dockerfile; the deploy gate asserts
 * against it). Served by the web app itself, not the API, so it is the web
 * half of "what is running" and says nothing about the API's half.
 */
export async function fetchWebBuild(): Promise<string> {
  const response = await globalThis.fetch(new URL("/build-info.json", apiBaseUrl));
  // Read the body whatever the status: an unread fetch body counts as a request
  // still in flight, which keeps the page from ever going network-idle.
  const body = await response.json().catch(() => null);
  if (!response.ok || typeof body?.build !== "string") {
    throw new Error(`No web build reported (HTTP ${response.status})`);
  }
  return body.build;
}
