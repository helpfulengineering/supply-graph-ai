import type { components } from "../../api/generated/schema";
import { ApiError } from "../../api/ohm/client";

export type RefusalReason = components["schemas"]["RefusalReason"];
export type AccountAction =
  | components["schemas"]["FormOpened"]["form"]
  | "password_change"
  | "admin_unlock";
export type Problems = Partial<
  Record<
    | "username"
    | "currentPassword"
    | "password"
    | "displayName"
    | "code"
    | "form",
    string
  >
>;

type Say = (said: string, operator: string, action: AccountAction) => Problems;

const newLink: Say = (said, operator) => ({
  form: `${said} To get a new link, contact ${operator}.`,
});
const askForHelp: Say = (said, operator) => ({
  form: `${said} To get help, contact ${operator}.`,
});
const wholeForm: Say = (said) => ({ form: said });
const onUsername: Say = (said) => ({ username: said });
const onPassword: Say = (said) => ({ password: said });

/**
 * What each reason says, and beside which field. A reason the node gains is a
 * type error here until it has an answer.
 */
const ANSWERS: Record<Exclude<RefusalReason, "server_fault">, Say> = {
  username_taken: () => ({
    username: "That username is taken. Choose another one.",
  }),
  username_invalid: onUsername,
  password_too_short: onPassword,
  password_too_long: onPassword,
  password_is_a_name: onPassword,
  password_common: onPassword,
  no_password: wholeForm,
  admin_password_needed: wholeForm,
  admin_password_weak: onPassword,
  // These three already say who to contact.
  registration_closed: wholeForm,
  invite_required: wholeForm,
  recovery_off: wholeForm,
  invite_unknown: newLink,
  invite_revoked: newLink,
  invite_expired: newLink,
  invite_used_up: newLink,
  setup_link_unknown: newLink,
  setup_link_expired: newLink,
  setup_link_used: newLink,
  setup_link_revoked: newLink,
  wrong_credentials: (said, _operator, action) =>
    action === "password_change" || action === "admin_unlock"
      ? { currentPassword: `${said} Check it and try again.` }
      : {
          form: "That username and password do not match an account on this node. Check both, or set a new password with your recovery code.",
        },
  recovery_code_unknown: () => ({
    code: "That recovery code is not valid. Check that you copied all of it. Each code works once, so use the newest one you saved.",
  }),
  account_disabled: askForHelp,
  origin_not_allowed: askForHelp,
  https_required: (said) => ({
    form: `${said} Open this page at its https:// address.`,
  }),
  rate_limited: () => ({
    form: "Too many attempts. Wait one minute, then try again.",
  }),
  invalid_request: (_said, operator) => ({
    form: `The node could not accept what was entered. Check each field and try again. If that does not help, contact ${operator}.`,
  }),
};

/**
 * What a refused form says, and beside which field.
 *
 * Each message ends in something to do. The node's own sentence is kept
 * wherever it is specific ("That invite has expired."), and a next step is
 * added when it has none.
 */
export function formRefusal(
  action: AccountAction,
  err: unknown,
  operator: string,
): Problems {
  if (!(err instanceof ApiError)) {
    return {
      form: "This node could not be reached. Check your connection, then try again.",
    };
  }
  const answer = ANSWERS[err.reason as keyof typeof ANSWERS];
  if (answer) return answer(err.message.replace(/\.?$/, "."), operator, action);
  // A fault on the node, or an answer from something in front of it.
  return {
    form:
      (action === "recovery"
        ? "Something went wrong on this node. Your new password may already work, so try signing in with it first."
        : "Something went wrong on this node. Try again in a minute.") +
      ` If that does not help, contact ${operator}` +
      (err.requestId ? ` and quote ${err.requestId}.` : "."),
  };
}
