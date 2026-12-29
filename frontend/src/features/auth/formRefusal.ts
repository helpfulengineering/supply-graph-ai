import { ApiError } from "../../api/ohm/client";

export type AccountAction = "signUp" | "signIn" | "recover";
export type Problems = Partial<
  Record<"username" | "password" | "displayName" | "code" | "form", string>
>;

/**
 * What a refused sign-up, sign-in or recovery says, and beside which field.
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
  const said = err.message.replace(/\.?$/, ".");
  switch (err.status) {
    case 401:
      return action === "recover"
        ? {
            code: "That recovery code is not valid. Check that you copied all of it. Each code works once, so use the newest one you saved.",
          }
        : {
            form: "That username and password do not match an account on this node. Check both, or set a new password with your recovery code.",
          };
    case 409:
      return { username: "That username is taken. Choose another one." };
    case 422:
      return /^A username/.test(said) ? { username: said } : { password: said };
    case 429:
      return { form: "Too many attempts. Wait one minute, then try again." };
    case 403:
      if (said.includes(" contact ")) return { form: said };
      if (said.includes("HTTPS")) {
        return { form: `${said} Open this page at its https:// address.` };
      }
      if (said.includes("invite")) {
        return { form: `${said} To get a new link, contact ${operator}.` };
      }
      return { form: `${said} To get help, contact ${operator}.` };
    default:
      return {
        form:
          (action === "recover"
            ? "Something went wrong on this node. Your new password may already work, so try signing in with it first."
            : "Something went wrong on this node. Try again in a minute.") +
          ` If that does not help, contact ${operator}` +
          (err.requestId ? ` and quote ${err.requestId}.` : "."),
      };
  }
}
