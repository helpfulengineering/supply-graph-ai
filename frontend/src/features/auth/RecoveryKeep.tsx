"use client";

import { useState } from "react";
import { FIELD_SM } from "../../components/ui/field";
import { TokenOnce } from "./TokenOnce";

/**
 * The one secret signup and recovery ask someone to keep.
 *
 * Copy is on the token panel. Download is the other way out of the browser.
 * Continue stays disabled until they say they have saved it.
 */
export function RecoveryKeep({
  code,
  replacement = false,
  onContinue,
}: {
  code: string;
  /** Issued by a recovery, which used up the code before it. */
  replacement?: boolean;
  onContinue: () => void;
}) {
  const [saved, setSaved] = useState(false);

  function download() {
    const blob = new Blob([`${code}\n`], { type: "text/plain" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = "ohm-recovery-code.txt";
    link.click();
    URL.revokeObjectURL(url);
  }

  return (
    <div className="space-y-3">
      <TokenOnce
        token={code}
        heading={`Save your ${replacement ? "new " : ""}recovery code`}
        description={
          <>
            {replacement &&
              "The code you just used no longer works. This one replaces it. "}
            If you forget your password, this is the only way back in. It is
            shown once. Keep it somewhere other than this browser, such as a
            password manager.
          </>
        }
      />
      <div className="flex flex-wrap items-center gap-3">
        <button type="button" className={FIELD_SM} onClick={download}>
          Download
        </button>
        <label className="flex items-center gap-2 text-sm text-foreground">
          <input
            type="checkbox"
            checked={saved}
            onChange={(event) => setSaved(event.target.checked)}
          />
          I have saved this recovery code
        </label>
        <button
          type="button"
          disabled={!saved}
          className="rounded-md bg-primary px-3 py-1.5 text-sm font-medium text-on-accent hover:bg-primary disabled:opacity-50"
          onClick={onContinue}
        >
          Continue
        </button>
      </div>
    </div>
  );
}
