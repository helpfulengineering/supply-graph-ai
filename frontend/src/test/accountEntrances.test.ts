import { describe, expect, it } from "vitest";
import { readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";

/**
 * People reach an account through sign-in and sign-up, not through a key.
 *
 * Ten pages once sent a signed-out visitor to Settings → Session to "connect a
 * write-capable API key", which only an operator has. AccountPrompt is the one
 * place that decides where such a visitor goes. This fails when a page grows
 * its own answer.
 */
const ROOT = join(import.meta.dirname, "../..");

// The pages that are about keys, and the menu that lists those pages.
const ABOUT_KEYS =
  /^(app\/(settings|account)\/|src\/(features\/settings|components\/layout|api|test)\/|src\/views\/SettingsPage)/;
// The one way across from sign-in, for a person holding an admin or script key.
const SIGN_IN = "src/features/auth/LoginView.tsx";

const files = ["src", "app"].flatMap((dir) =>
  readdirSync(join(ROOT, dir), { recursive: true, encoding: "utf-8" })
    .map((name) => join(dir, name))
    .filter((name) => /\.tsx?$/.test(name) && !name.includes(".test.")),
);

function uncommented(file: string): string {
  return readFileSync(join(ROOT, file), "utf-8")
    .replace(/\/\*[\s\S]*?\*\//g, "")
    .replace(/^\s*\/\/.*$/gm, "");
}

function filesMatching(pattern: RegExp): string[] {
  return files.filter(
    (file) => !ABOUT_KEYS.test(file) && pattern.test(uncommented(file)),
  );
}

describe("the way to an account", () => {
  it("is never the key page, except from sign-in", () => {
    expect(filesMatching(/\/settings\/session/)).toEqual([SIGN_IN]);
  });

  it("is never described as an API key", () => {
    expect(
      filesMatching(
        /write-capable|(connect|add|needs?|requires?) an? (API )?key/i,
      ),
    ).toEqual([]);
  });
});
