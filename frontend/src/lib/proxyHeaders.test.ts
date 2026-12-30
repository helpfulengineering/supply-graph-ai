import { describe, expect, it } from "vitest";
import { copyUpstreamHeaders, requestHeaders } from "./proxyHeaders";

describe("copyUpstreamHeaders", () => {
  it("keeps every Set-Cookie, not only the last", () => {
    const upstream = new Headers();
    upstream.append("set-cookie", "ohm_session=a; HttpOnly; Path=/");
    upstream.append("set-cookie", "ohm_csrf=b; Path=/");
    upstream.set("content-type", "application/json");

    const copied = copyUpstreamHeaders(upstream);

    expect(copied.get("content-type")).toBe("application/json");
    expect(copied.getSetCookie()).toEqual([
      "ohm_session=a; HttpOnly; Path=/",
      "ohm_csrf=b; Path=/",
    ]);
  });
});

describe("requestHeaders", () => {
  const visitor = () =>
    new Headers({
      "x-forwarded-for": "198.51.100.7, 203.0.113.42",
      "x-ohm-forwarded-for": "192.0.2.1",
      "x-ohm-proxy-secret": "guess",
      connection: "keep-alive",
      accept: "application/json",
    });

  it("sends the addresses it received, with the secret", () => {
    const headers = requestHeaders(visitor(), "https", "s3cret");

    expect(headers.get("x-ohm-forwarded-for")).toBe(
      "198.51.100.7, 203.0.113.42",
    );
    expect(headers.get("x-ohm-proxy-secret")).toBe("s3cret");
    expect(headers.get("x-forwarded-proto")).toBe("https");
    expect(headers.get("accept")).toBe("application/json");
    expect(headers.has("connection")).toBe(false);
  });

  it.each([undefined, ""])(
    "drops a visitor's own copies when no secret is set (%j)",
    (secret) => {
      const headers = requestHeaders(visitor(), "https", secret);

      expect(headers.has("x-ohm-forwarded-for")).toBe(false);
      expect(headers.has("x-ohm-proxy-secret")).toBe(false);
      expect(headers.get("x-forwarded-for")).toBe("198.51.100.7, 203.0.113.42");
    },
  );
});
