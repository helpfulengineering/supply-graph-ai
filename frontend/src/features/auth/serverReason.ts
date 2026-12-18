import { ApiError } from "../../api/ohm/client";

/**
 * Toast options that show the server's own reason as the body.
 *
 * For the unauthenticated forms (sign in, register, recover). The generic copy
 * for a 401 or 403 ("needs an API key", "your key lacks permission") is written
 * for a request that carries a key, so on these routes it points people at a
 * problem that does not exist. The server says exactly what it refused, for
 * example "Username or password is incorrect." or "That invite has expired."
 * (#669).
 *
 * Not for authenticated surfaces, where a 401 really does mean "sign in".
 */
export function serverReason(
  err: unknown,
): { description: string } | undefined {
  return err instanceof ApiError && err.message
    ? { description: err.message }
    : undefined;
}
