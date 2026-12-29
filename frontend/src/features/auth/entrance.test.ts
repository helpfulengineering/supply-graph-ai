import { describe, expect, it } from "vitest";
import { accountHref, safeReturnPath, signupRefusal } from "./entrance";

describe("safeReturnPath", () => {
  it.each(["/okh/new", "/facilities?source=local&view=map", "/", "/okh/a%2Fb"])(
    "keeps a path on this site: %s",
    (path) => expect(safeReturnPath(path)).toBe(path),
  );

  // Each of these reaches another site, or runs script, in at least one browser.
  it.each([
    "https://evil.example/x",
    "//evil.example",
    "/\\evil.example",
    "\\\\evil.example",
    "/\t/evil.example",
    "/..//evil.example",
    "/.//evil.example",
    "javascript:alert(1)",
    "evil.example",
    " //evil.example",
    "",
    null,
  ])("refuses %j", (path) => expect(safeReturnPath(path)).toBeNull());

  it.each(["/login", "/login?next=%2Fokh", "/register", "/recover"])(
    "does not send someone back to %s",
    (path) => expect(safeReturnPath(path)).toBeNull(),
  );
});

describe("accountHref", () => {
  it("carries the way back, and an invite when there is one", () => {
    expect(accountHref("/login", "/okh/new?a=1")).toBe(
      "/login?next=%2Fokh%2Fnew%3Fa%3D1",
    );
    expect(accountHref("/register", null, "tok")).toBe("/register?invite=tok");
    expect(accountHref("/login", null)).toBe("/login");
  });
});

describe("signupRefusal", () => {
  const policy = { open_registration: false, operator_name: "Mitra" };

  it("is empty while anyone may sign up", () => {
    expect(signupRefusal({ ...policy, registration: "open" })).toBeNull();
    expect(signupRefusal(undefined)).toBeNull();
  });

  it("names who to ask, without promising what a closed node cannot do", () => {
    expect(signupRefusal({ ...policy, registration: "invite" })).toMatch(
      /invite link.*Mitra|Mitra.*invite link/,
    );
    const closed = signupRefusal({ ...policy, registration: "closed" });
    expect(closed).toContain("closed to new sign-ups");
    expect(closed).toContain("Mitra");
    expect(closed).not.toMatch(/create an account|invite/i);
  });
});
