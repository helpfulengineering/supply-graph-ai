import { ApiError } from "../../api/ohm/client";

/**
 * Toast options that show the server's own reason as the body.
 *
 * For the unauthenticated forms (sign in, register, recover). The generic copy
 * for a 401 or 403 ("sign in, then try again", "you do not have permission") is
 * written for someone past these forms, so here it points people at a problem
 * that does not exist. The server says exactly what it refused, for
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
