import { describe, expect, it } from "vitest";
import { ApiError } from "../../api/ohm/client";
import { formRefusal, type AccountAction, type Problems } from "./formRefusal";

/**
 * Every refusal the node can give on these forms, in its own words, with where
 * it is shown and what it tells the person to do.
 */
const REFUSALS: [AccountAction, number, string, keyof Problems, RegExp][] = [
  [
    "signUp",
    409,
    "That username is already taken.",
    "username",
    /Choose another/,
  ],
  [
    "signUp",
    422,
    "A username is 3-32 characters: letters, digits, dots, underscores and hyphens.",
    "username",
    /3-32 characters/,
  ],
  [
    "signUp",
    422,
    "A password is between 10 and 256 characters.",
    "password",
    /between 10 and 256/,
  ],
  [
    "signUp",
    422,
    "Choose a password that is not your username or display name.",
    "password",
    /Choose a password/,
  ],
  [
    "signUp",
    403,
    "This node is closed to new sign-ups. To ask about joining, contact Mitra.",
    "form",
    /contact Mitra\.$/,
  ],
  [
    "signUp",
    403,
    "New accounts here need an invite link. To get one, contact Mitra.",
    "form",
    /contact Mitra\.$/,
  ],
  [
    "signUp",
    403,
    "That invite is not valid.",
    "form",
    /new link, contact Mitra/,
  ],
  [
    "signUp",
    403,
    "That invite has been revoked.",
    "form",
    /new link, contact Mitra/,
  ],
  [
    "signUp",
    403,
    "That invite has expired.",
    "form",
    /expired\. .*new link, contact Mitra/,
  ],
  [
    "signUp",
    403,
    "That invite has no uses left.",
    "form",
    /new link, contact Mitra/,
  ],
  [
    "signIn",
    401,
    "Username or password is incorrect.",
    "form",
    /Check both, or set a new password with your recovery code/,
  ],
  [
    "signIn",
    429,
    "Too many attempts. Wait a minute and try again.",
    "form",
    /Wait one minute/,
  ],
  [
    "signIn",
    403,
    "That account is disabled",
    "form",
    /disabled\. .*contact Mitra/,
  ],
  [
    "recover",
    401,
    "That recovery code is not valid",
    "code",
    /newest one you saved/,
  ],
  [
    "recover",
    422,
    "A password is between 10 and 256 characters.",
    "password",
    /between 10 and 256/,
  ],
  [
    "recover",
    403,
    "Recovery codes are turned off on this node. To get back in, contact Mitra.",
    "form",
    /contact Mitra\.$/,
  ],
  ["recover", 403, "That account is disabled", "form", /contact Mitra/],
  [
    "recover",
    500,
    "This node no longer holds the identity for that account",
    "form",
    /new password may already work.*contact Mitra/,
  ],
  ...(["signUp", "signIn", "recover"] as const).flatMap(
    (action): (typeof REFUSALS)[number][] => [
      [
        action,
        429,
        "Rate limit exceeded. Please try again later.",
        "form",
        /Wait one minute/,
      ],
      [
        action,
        403,
        "Password sign-in requires HTTPS while this node is shielded.",
        "form",
        /https:\/\/ address/,
      ],
      [
        action,
        403,
        "This request's origin is not allowed.",
        "form",
        /contact Mitra/,
      ],
      [
        action,
        500,
        "boom",
        "form",
        /Something went wrong on this node.*contact Mitra/,
      ],
    ],
  ),
];

describe("formRefusal", () => {
  it.each(REFUSALS)("%s %i %s", (action, status, said, field, next) => {
    const problems = formRefusal(action, new ApiError(status, said), "Mitra");
    expect(Object.keys(problems)).toEqual([field]);
    expect(problems[field]).toMatch(next);
    expect(problems[field]).not.toMatch(/API key|identity|DID|token/);
  });

  it("does not blame the person when the node cannot be reached", () => {
    expect(
      formRefusal("signIn", new TypeError("Failed to fetch"), "Mitra").form,
    ).toMatch(/could not be reached\. Check your connection/);
  });

  it("gives a reference to quote when the node sent one", () => {
    expect(
      formRefusal("signUp", new ApiError(500, "boom", "req-7"), "Mitra").form,
    ).toMatch(/quote req-7/);
  });
});
