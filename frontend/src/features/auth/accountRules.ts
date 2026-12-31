/**
 * The rules for a username and a password, checked before the form is sent.
 *
 * The node decides (`src/core/auth/usernames.py`, `passwords.py`). These copies
 * exist so a person reads the rule before typing and not after being refused;
 * `tests/parity/test_account_form_rules.py` fails when the two differ.
 */
const USERNAME_PATTERN = /^[a-z0-9._-]{3,32}$/;
const MIN_PASSWORD_LENGTH = 10;
const MIN_ADMIN_PASSWORD_LENGTH = 15;
const MAX_PASSWORD_LENGTH = 256;

export const USERNAME_HINT =
  "You sign in with this. 3 to 32 characters: letters, digits, dots, underscores and hyphens. Not an email address.";

const shortest = (admin: boolean) =>
  admin ? MIN_ADMIN_PASSWORD_LENGTH : MIN_PASSWORD_LENGTH;

export const passwordHint = (admin = false) =>
  `At least ${shortest(admin)} characters${admin ? ", because you are an admin" : ""}, and not one that many people use. A few unrelated words are easy to remember and hard to guess.`;

export function usernameProblem(raw: string): string | undefined {
  const username = raw.normalize("NFKC").trim().toLowerCase();
  if (!username) return "Enter a username.";
  if (username.includes("@")) {
    return "A username is not an email address. Leave out the @ and what follows it.";
  }
  if (!USERNAME_PATTERN.test(username)) {
    return "Use 3 to 32 letters, digits, dots, underscores or hyphens, with no spaces.";
  }
}

export function passwordProblem(
  password: string,
  admin = false,
): string | undefined {
  const length = [...password].length;
  if (!length) return "Enter a password.";
  if (length < shortest(admin)) {
    return `Use at least ${shortest(admin)} characters. This one has ${length}.`;
  }
  if (length > MAX_PASSWORD_LENGTH) {
    return `Use at most ${MAX_PASSWORD_LENGTH} characters.`;
  }
}
