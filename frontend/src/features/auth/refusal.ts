/**
 * What to tell an operator whose pasted key the node refused (#649).
 *
 * The API gives a different reason for each way a key can fail, and each asks
 * for something different — a new key, a fresh sign-in, or just pasting the
 * right string — so they are kept apart here rather than collapsed into "key
 * rejected". The reasons are the server's own `detail` strings
 * (`AuthenticationService.validate_api_key` and `get_current_user`); anything
 * not recognised is passed through as given rather than guessed at.
 */
export function explainRefusal(detail: string): string {
  if (/expired/i.test(detail)) {
    // A persisted session that has simply aged out is the common case now that
    // self-service keys expire, and "rejected" reads as "something is wrong
    // with you" for what is really "this ran out, as designed".
    return "Your key expired, so you have been signed out. Sign in again, or recover your account if you no longer have it.";
  }
  if (/revoked/i.test(detail)) {
    return `The node refused this key: ${detail}. Ask an admin for a new key, or recover your account.`;
  }
  // Missing, empty, or not `Bearer <token>`: nothing was looked up, because
  // what arrived was not shaped like a key.
  if (/format|empty|missing/i.test(detail)) {
    return `That is not a usable key (${detail}). Paste only the key itself.`;
  }
  if (/^invalid authentication token$/i.test(detail.trim())) {
    // No stored key matches. Pasting a key id, or the CLI's
    // "Token (store now, shown once):" label with the token, fails the same way
    // as a wrong secret, and the field has already been cleared.
    return `The node does not recognise this key (${detail}). Paste the secret itself, not the key id and not the "Token (store now, shown once):" label.`;
  }
  return `The node refused this key: ${detail}.`;
}
