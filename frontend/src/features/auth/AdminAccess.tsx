"use client";

import { useEffect, useState, type ReactNode } from "react";
import { useQueryClient } from "@tanstack/react-query";
import {
  askForAdminPassword,
  onAdminPasswordNeeded,
} from "../../api/ohm/client";
import { lockAdmin } from "../../api/ohm/identity";
import { Modal } from "../../components/ui/Modal";
import { FIELD_SM } from "../../components/ui/field";
import { PANEL } from "../../components/ui/surface";
import { SECTION_TITLE } from "../../components/ui/typography";
import { useAuth } from "../../context/AuthContext";
import { UnlockForm } from "./AccountForms";

/**
 * Admin access, for someone signed in with a password.
 *
 * Being an admin gives nothing until they enter their password, and it locks
 * again by itself. It can lock at any moment, including over a half-filled
 * form, so asking again never replaces the page they are on.
 */

/**
 * The password box for a request the node refused because access is locked. The
 * request is held until this answers, then sent again.
 */
export function AdminPasswordDialog() {
  const { signedIn } = useAuth();
  const [settle, setSettle] = useState<((unlocked: boolean) => void) | null>(
    null,
  );

  useEffect(
    () =>
      onAdminPasswordNeeded(
        () => new Promise((resolve) => setSettle(() => resolve)),
      ),
    [],
  );

  useEffect(() => {
    // Their session ended while the box was open: a password cannot help now.
    if (!signedIn && settle) {
      settle(false);
      setSettle(null);
    }
  }, [signedIn, settle]);

  if (!settle) return null;
  const close = (unlocked: boolean) => {
    settle(unlocked);
    setSettle(null);
  };

  return (
    <Modal title="Enter your password" onClose={() => close(false)}>
      <p className="mt-1 text-sm text-muted-foreground">
        Changing this node needs your password again. What is on the page stays
        as it is.
      </p>
      <UnlockForm onDone={() => close(true)} />
      <button
        type="button"
        onClick={() => close(false)}
        className="mt-4 text-sm text-muted-foreground underline"
      >
        Cancel
      </button>
    </Modal>
  );
}

/**
 * Asks a locked admin for their password before showing an admin page.
 *
 * Once shown, the page stays, even if access locks: taking it away would take
 * what they had typed with it.
 */
export function AdminGate({
  optional = false,
  children,
}: {
  /** They may see this page without admin access, as a coordinator. */
  optional?: boolean;
  children: ReactNode;
}) {
  const { adminLocked, user } = useAuth();
  const [opened, setOpened] = useState(!adminLocked);
  // Set by Lock now. The page goes once the node's answer says it is locked:
  // any sooner, the last answer would open it again.
  const [closing, setClosing] = useState(false);
  if (closing && adminLocked) {
    setClosing(false);
    setOpened(false);
  } else if (!adminLocked && !opened) {
    setOpened(true);
  }

  if (!opened && !optional) {
    return (
      <section
        className={`${PANEL} mx-auto max-w-lg`}
        aria-labelledby="admin-unlock"
      >
        <h1 id="admin-unlock" className={SECTION_TITLE}>
          Enter your password
        </h1>
        <p className="mt-1 text-sm text-muted-foreground">
          You are an admin on this node. This page needs your password, even
          though you are signed in.
        </p>
        <UnlockForm onDone={() => undefined} />
      </section>
    );
  }

  return (
    <>
      {opened && user?.admin_role && (
        <AdminAccessBar onLocked={() => setClosing(true)} />
      )}
      {children}
    </>
  );
}

function AdminAccessBar({ onLocked }: { onLocked: () => void }) {
  const { adminLocked, reportAuthFailure } = useAuth();
  const queryClient = useQueryClient();
  const [locking, setLocking] = useState(false);

  async function lock() {
    setLocking(true);
    try {
      await lockAdmin();
      onLocked();
      await queryClient.invalidateQueries({ queryKey: ["identity", "whoami"] });
    } catch (err) {
      reportAuthFailure(err);
    } finally {
      setLocking(false);
    }
  }

  return (
    <div className="mb-4 flex flex-wrap items-center justify-between gap-3 rounded-lg border border-border bg-muted px-3 py-2 text-sm">
      <p role="status">
        {adminLocked
          ? "Admin access is locked. What you typed is still here."
          : "Admin access is unlocked. It locks after 30 minutes without admin work."}
      </p>
      <button
        type="button"
        disabled={locking}
        onClick={() => void (adminLocked ? askForAdminPassword() : lock())}
        className={`${FIELD_SM} font-medium hover:bg-background`}
      >
        {locking ? "Locking…" : adminLocked ? "Unlock" : "Lock now"}
      </button>
    </div>
  );
}
