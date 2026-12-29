"use client";

import { useState } from "react";
import { InlineEntrance } from "./InlineEntrance";

/**
 * For a session that ended while a page was open.
 *
 * Opens sign-in on top of that page. A link would leave it, and with it
 * whatever the person had typed.
 */
export function SignInAgain() {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button
        type="button"
        onClick={() => setOpen(true)}
        className="font-medium underline"
      >
        Sign in again
      </button>
      {open && (
        <InlineEntrance
          start="signin"
          signInOnly
          onClose={() => setOpen(false)}
        />
      )}
    </>
  );
}
