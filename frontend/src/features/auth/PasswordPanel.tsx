"use client";

import { useRef, useState } from "react";
import { FIELD_SM } from "../../components/ui/field";
import { PANEL } from "../../components/ui/surface";
import { SECTION_TITLE } from "../../components/ui/typography";
import { ChangePasswordForm } from "./AccountForms";

/** Change the password you signed in with. */
export function PasswordPanel() {
  const button = useRef<HTMLButtonElement>(null);
  const [open, setOpen] = useState(false);
  const [changed, setChanged] = useState(false);

  return (
    <section className={PANEL} aria-labelledby="password">
      <h2 id="password" className={SECTION_TITLE}>
        Password
      </h2>
      <p className="mt-1 text-sm text-muted-foreground">
        Changing it signs you out in every other browser. Your keys and your
        recovery code keep working.
      </p>
      <p role="status" className="mt-2 text-sm text-foreground empty:hidden">
        {changed && "Your password is changed. Use the new one from now on."}
      </p>
      <button
        ref={button}
        type="button"
        aria-expanded={open}
        onClick={() => {
          setOpen(!open);
          setChanged(false);
        }}
        className={`${FIELD_SM} mt-3 font-medium hover:bg-background dark:hover:bg-muted`}
      >
        {open ? "Cancel" : "Change password"}
      </button>
      {open && (
        <ChangePasswordForm
          onDone={() => {
            setOpen(false);
            setChanged(true);
            // The form is about to go, and focus with it.
            button.current?.focus();
          }}
        />
      )}
    </section>
  );
}
