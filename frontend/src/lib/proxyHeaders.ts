const HOP_BY_HOP = new Set([
  "connection",
  "keep-alive",
  "proxy-authenticate",
  "proxy-authorization",
  "te",
  "trailer",
  "transfer-encoding",
  "upgrade",
  "host",
]);

// Read by the API's WebsiteVisitorMiddleware (src/core/api/middleware.py).
const FORWARDED_FOR = "x-ohm-forwarded-for";
const PROXY_SECRET = "x-ohm-proxy-secret";

/**
 * The headers to send to the API for a visitor's request.
 *
 * X-Forwarded-For goes on unchanged, and the API decides which entry to believe
 * (src/config/proxy_trust.py). Where the API is reached over a public address it
 * cannot tell this website from any other caller, so with `secret` set the list
 * is sent again next to it. A visitor's own copy of either header is dropped.
 *
 * No x-real-ip: it would have to come from an entry the visitor may have written.
 */
export function requestHeaders(
  incoming: Headers,
  protocol: string,
  secret: string | undefined,
): Headers {
  const headers = new Headers();
  incoming.forEach((value, key) => {
    if (!HOP_BY_HOP.has(key)) headers.set(key, value);
  });
  headers.set("x-forwarded-proto", protocol);
  headers.delete(FORWARDED_FOR);
  headers.delete(PROXY_SECRET);

  const forwardedFor = incoming.get("x-forwarded-for");
  if (secret && forwardedFor) {
    headers.set(FORWARDED_FOR, forwardedFor);
    headers.set(PROXY_SECRET, secret);
  }
  return headers;
}

/**
 * Copy an upstream response's headers onto the proxied response.
 *
 * `Headers.set` keeps one value per name. A sign-in responds with two
 * Set-Cookie headers (the session and the CSRF cookie). Setting the name
 * keeps only the last, and the browser then has nothing to send back.
 */

export function copyUpstreamHeaders(upstream: Headers): Headers {
  const responseHeaders = new Headers();
  upstream.forEach((value, key) => {
    if (key.toLowerCase() === "set-cookie") return;
    if (!HOP_BY_HOP.has(key.toLowerCase())) responseHeaders.set(key, value);
  });
  const cookies =
    typeof upstream.getSetCookie === "function" ? upstream.getSetCookie() : [];
  for (const cookie of cookies) responseHeaders.append("set-cookie", cookie);
  return responseHeaders;
}
