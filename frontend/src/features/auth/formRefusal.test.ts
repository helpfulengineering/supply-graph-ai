import { describe, expect, it } from "vitest";
import { ApiError } from "../../api/ohm/client";
import {
  formRefusal,
  type AccountAction,
  type Problems,
  type RefusalReason,
} from "./formRefusal";

/**
 * Every refusal the node can give on these forms, in its own words, with where
 * it is shown and what it tells the person to do.
 */
const REFUSALS: [
  AccountAction,
  RefusalReason,
  string,
  keyof Problems,
  RegExp,
][] = [
  [
    "sign_up",
    "username_taken",
    "That username is already taken.",
    "username",
    /Choose another/,
  ],
  [
    "sign_up",
    "username_invalid",
    "A username is 3-32 characters: letters, digits, dots, underscores and hyphens.",
    "username",
    /3-32 characters/,
  ],
  [
    "sign_up",
    "password_too_short",
    "A password is between 10 and 256 characters.",
    "password",
    /between 10 and 256/,
  ],
  [
    "sign_up",
    "password_is_a_name",
    "Choose a password that is not your username or display name.",
    "password",
    /Choose a password/,
  ],
  [
    "sign_up",
    "password_common",
    "Many people use that password. Choose another.",
    "password",
    /Choose another/,
  ],
  [
    "password_change",
    "wrong_credentials",
    "That is not your current password.",
    "currentPassword",
    /not your current password\. Check it/,
  ],
  [
    "password_change",
    "no_password",
    "This account has no password to change. It is used with a key.",
    "form",
    /used with a key/,
  ],
  [
    "sign_up",
    "registration_closed",
    "This node is closed to new sign-ups. To ask about joining, contact Mitra.",
    "form",
    /contact Mitra\.$/,
  ],
  [
    "sign_up",
    "invite_required",
    "New accounts here need an invite link. To get one, contact Mitra.",
    "form",
    /contact Mitra\.$/,
  ],
  [
    "sign_up",
    "invite_unknown",
    "That invite is not valid.",
    "form",
    /new link, contact Mitra/,
  ],
  [
    "sign_up",
    "invite_revoked",
    "That invite has been revoked.",
    "form",
    /new link, contact Mitra/,
  ],
  [
    "sign_up",
    "invite_expired",
    "That invite has expired.",
    "form",
    /expired\. .*new link, contact Mitra/,
  ],
  [
    "sign_up",
    "invite_used_up",
    "That invite has no uses left.",
    "form",
    /new link, contact Mitra/,
  ],
  [
    "sign_in",
    "wrong_credentials",
    "Username or password is incorrect.",
    "form",
    /Check both, or set a new password with your recovery code/,
  ],
  [
    "sign_in",
    "rate_limited",
    "Too many attempts. Wait a minute and try again.",
    "form",
    /Wait one minute/,
  ],
  [
    "sign_in",
    "account_disabled",
    "That account is disabled",
    "form",
    /disabled\. .*contact Mitra/,
  ],
  [
    "recovery",
    "recovery_code_unknown",
    "That recovery code is not valid",
    "code",
    /newest one you saved/,
  ],
  [
    "recovery",
    "password_too_short",
    "A password is between 10 and 256 characters.",
    "password",
    /between 10 and 256/,
  ],
  [
    "recovery",
    "recovery_off",
    "Recovery codes are turned off on this node. To get back in, contact Mitra.",
    "form",
    /contact Mitra\.$/,
  ],
  [
    "recovery",
    "account_disabled",
    "That account is disabled",
    "form",
    /contact Mitra/,
  ],
  [
    "recovery",
    "server_fault",
    "This node no longer holds the identity for that account",
    "form",
    /new password may already work.*contact Mitra/,
  ],
  [
    "sign_up",
    "password_too_long",
    "A password is between 10 and 256 characters.",
    "password",
    /between 10 and 256/,
  ],
  ...(["sign_up", "sign_in", "recovery", "password_change"] as const).flatMap(
    (action): (typeof REFUSALS)[number][] => [
      [
        action,
        "rate_limited",
        "Rate limit exceeded. Please try again later.",
        "form",
        /Wait one minute/,
      ],
      [
        action,
        "https_required",
        "Password sign-in requires HTTPS while this node is shielded.",
        "form",
        /https:\/\/ address/,
      ],
      [
        action,
        "origin_not_allowed",
        "This request's origin is not allowed.",
        "form",
        /contact Mitra/,
      ],
      [
        action,
        "invalid_request",
        "username: String should have at most 64 characters",
        "form",
        /Check each field.*contact Mitra/,
      ],
      [
        action,
        "server_fault",
        "boom",
        "form",
        /Something went wrong on this node.*contact Mitra/,
      ],
    ],
  ),
];

describe("formRefusal", () => {
  it.each(REFUSALS)("%s %s %s", (action, reason, said, field, next) => {
    const err = new ApiError(400, said, undefined, reason);
    const problems = formRefusal(action, err, "Mitra");
    expect(Object.keys(problems)).toEqual([field]);
    expect(problems[field]).toMatch(next);
    expect(problems[field]).not.toMatch(/API key|identity|DID|token/);
  });

  it("does not blame the person when the node cannot be reached", () => {
    expect(
      formRefusal("sign_in", new TypeError("Failed to fetch"), "Mitra").form,
    ).toMatch(/could not be reached\. Check your connection/);
  });

  it("does not repeat an answer that came from something else", () => {
    const err = new ApiError(502, "<html>Bad gateway</html>");
    expect(formRefusal("sign_in", err, "Mitra").form).toMatch(
      /^Something went wrong on this node/,
    );
  });

  it("gives a reference to quote when the node sent one", () => {
    expect(
      formRefusal("sign_up", new ApiError(500, "boom", "req-7"), "Mitra").form,
    ).toMatch(/quote req-7/);
  });
});
