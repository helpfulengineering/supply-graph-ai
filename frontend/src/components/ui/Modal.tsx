"use client";

import { useId, useRef, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { useDialogFocus } from "../../lib/useDialogFocus";
import { PANEL } from "./surface";
import { SECTION_TITLE } from "./typography";

/** A box on top of the page, for a step that must not lose what is behind it. */
export function Modal({
  title,
  onClose,
  children,
}: {
  title: string;
  /** Escape and a click outside. */
  onClose: () => void;
  children: ReactNode;
}) {
  const panel = useRef<HTMLDivElement>(null);
  const titleId = useId();
  useDialogFocus(panel, { active: true, onClose });

  return createPortal(
    <div className="fixed inset-0" style={{ zIndex: "var(--z-overlay)" }}>
      <div
        className="absolute inset-0 bg-black/50"
        onClick={onClose}
        aria-hidden="true"
      />
      <div
        ref={panel}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        className={`${PANEL} absolute left-1/2 top-1/2 max-h-[calc(100dvh-2rem)] w-[min(30rem,calc(100vw-2rem))] -translate-x-1/2 -translate-y-1/2 overflow-y-auto p-5`}
      >
        <h2 id={titleId} className={SECTION_TITLE}>
          {title}
        </h2>
        {children}
      </div>
    </div>,
    document.body,
  );
}
