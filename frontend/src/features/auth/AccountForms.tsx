"use client";

import {
  useEffect,
  useId,
  useRef,
  useState,
  type FormEvent,
  type InputHTMLAttributes,
} from "react";
import Link from "next/link";
import { useQueryClient } from "@tanstack/react-query";
import { FIELD, HINT, LABEL } from "../../components/ui/field";
import { useAuth } from "../../context/AuthContext";
import { ApiError } from "../../api/ohm/client";
import {
  changePassword,
  loginPerson,
  redeemRecoveryCode,
  redeemSetupLink,
  registerPerson,
  signOutSettled,
  unlockAdmin,
  type OpenedSetupLink,
  type RegistrationResponse,
} from "../../api/ohm/identity";
import {
  USERNAME_HINT,
  passwordHint,
  passwordProblem,
  usernameProblem,
} from "./accountRules";
import {
  operatorName,
  useCountOpened,
  useEntrance,
  useSecurityPolicy,
} from "./entrance";
import { formRefusal, type AccountAction, type Problems } from "./formRefusal";

/**
 * The sign-up, sign-in, recovery, link, change-password and admin-password forms.
 *
 * One of each, wherever it appears: the pages and the box that opens on top of
 * a page share these, so their rules and messages cannot differ.
 */

const DISPLAY_NAME_HINT =
  "The name other people see on what you share. It does not have to be your real name.";

function Field({
  label,
  hint,
  problem,
  onChange,
  type,
  ...input
}: {
  label: string;
  hint?: string;
  problem?: string;
  value: string;
  onChange: (value: string) => void;
} & Omit<InputHTMLAttributes<HTMLInputElement>, "onChange" | "value">) {
  const id = useId();
  const [shown, setShown] = useState(false);
  const secret = type === "password";
  const described = [problem && `${id}-problem`, hint && `${id}-hint`];

  return (
    <div>
      <label htmlFor={id} className={LABEL}>
        {label}
      </label>
      {hint && (
        <p id={`${id}-hint`} className={HINT}>
          {hint}
        </p>
      )}
      {problem && (
        <p id={`${id}-problem`} className="mt-1 text-sm text-destructive">
          {problem}
        </p>
      )}
      <div className="mt-1 flex gap-2">
        <input
          {...input}
          id={id}
          type={secret && shown ? "text" : type}
          onChange={(e) => onChange(e.target.value)}
          aria-required
          aria-invalid={problem ? true : undefined}
          aria-describedby={described.filter(Boolean).join(" ") || undefined}
          autoCapitalize="none"
          spellCheck={false}
          className={`${FIELD} min-w-0`}
        />
        {secret && (
          <button
            type="button"
            aria-controls={id}
            onClick={() => setShown(!shown)}
            className="shrink-0 rounded-md border border-input px-3 text-sm hover:bg-muted"
          >
            {shown ? "Hide " : "Show "}
            <span className="sr-only">password</span>
          </button>
        )}
      </div>
    </div>
  );
}

/**
 * Checks the fields, sends the form, and puts what went wrong where it belongs.
 *
 * Nothing typed is cleared on a refusal. Focus moves to the first field with a
 * problem, which is how a screen reader hears it; a problem with the whole form
 * is an alert above the button.
 */
function useAccountForm<T>(
  action: AccountAction,
  check: () => Problems,
  send: () => Promise<T>,
  onDone: (result: T) => void,
) {
  const { noteSession, reportAuthFailure } = useAuth();
  const policy = useSecurityPolicy().data;
  const ref = useRef<HTMLFormElement>(null);
  // These two are for someone who is signed in, and stays so.
  const signedInAlready =
    action === "password_change" || action === "admin_unlock";
  const [problems, setProblems] = useState<Problems>({});
  const [submitting, setSubmitting] = useState(false);
  useCountOpened(action);

  useEffect(() => {
    ref.current?.querySelector<HTMLElement>("[aria-invalid]")?.focus();
  }, [problems]);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    const found = check();
    setProblems(found);
    if (Object.values(found).some(Boolean)) return;
    setSubmitting(true);
    try {
      await signOutSettled();
      const result = await send();
      if (!signedInAlready) await noteSession();
      onDone(result);
    } catch (err) {
      if (signedInAlready && err instanceof ApiError && err.status === 401) {
        // The session ended while the form was open.
        return reportAuthFailure(err);
      }
      setProblems(formRefusal(action, err, operatorName(policy)));
    } finally {
      setSubmitting(false);
    }
  }

  return {
    form: { ref, onSubmit, noValidate: true, className: "mt-4 space-y-4" },
    problems,
    submitting,
  };
}

function Submit({
  problem,
  submitting,
  busy,
  children,
}: {
  problem?: string;
  submitting: boolean;
  busy: string;
  children: string;
}) {
  return (
    <>
      {problem && (
        <p role="alert" className="text-sm text-destructive">
          {problem}
        </p>
      )}
      <button
        type="submit"
        disabled={submitting}
        className="rounded-md bg-primary px-3 py-1.5 text-sm font-medium text-on-accent hover:bg-primary disabled:opacity-50"
      >
        {submitting ? busy : children}
      </button>
    </>
  );
}

export function SignUpForm({
  invite,
  onDone,
}: {
  invite?: string;
  onDone: (account: RegistrationResponse) => void;
}) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [displayName, setDisplayName] = useState("");
  const { form, problems, submitting } = useAccountForm(
    "sign_up",
    () => ({
      username: usernameProblem(username),
      password: passwordProblem(password),
      displayName: displayName.trim() ? undefined : "Enter a display name.",
    }),
    () =>
      registerPerson({
        username: username.trim(),
        password,
        display_name: displayName.trim(),
        ...(invite ? { invite } : {}),
      }),
    onDone,
  );

  return (
    <form {...form}>
      <Field
        label="Username"
        hint={USERNAME_HINT}
        problem={problems.username}
        value={username}
        onChange={setUsername}
        autoComplete="username"
      />
      <Field
        label="Password"
        type="password"
        hint={passwordHint()}
        problem={problems.password}
        value={password}
        onChange={setPassword}
        autoComplete="new-password"
      />
      <Field
        label="Display name"
        hint={DISPLAY_NAME_HINT}
        problem={problems.displayName}
        value={displayName}
        onChange={setDisplayName}
        maxLength={200}
        autoComplete="name"
      />
      <Submit
        problem={problems.form}
        submitting={submitting}
        busy="Creating account…"
      >
        Create account
      </Submit>
    </form>
  );
}

export function SignInForm({
  onDone,
  recoverInNewTab = false,
}: {
  onDone: () => void;
  /** Set where leaving would lose what is on the page behind. */
  recoverInNewTab?: boolean;
}) {
  const { recover } = useEntrance();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const { form, problems, submitting } = useAccountForm(
    "sign_in",
    () => ({
      username: username.trim() ? undefined : "Enter your username.",
      password: password ? undefined : "Enter your password.",
    }),
    () => loginPerson(username.trim(), password),
    onDone,
  );

  return (
    <form {...form}>
      <Field
        label="Username"
        problem={problems.username}
        value={username}
        onChange={setUsername}
        autoComplete="username"
      />
      <Field
        label="Password"
        type="password"
        problem={problems.password}
        value={password}
        onChange={setPassword}
        autoComplete="current-password"
      />
      <Submit
        problem={problems.form}
        submitting={submitting}
        busy="Signing in…"
      >
        Sign in
      </Submit>
      <p className="text-sm">
        <Link
          href={recover}
          target={recoverInNewTab ? "_blank" : undefined}
          className="underline"
        >
          Forgot your password?
        </Link>
      </p>
    </form>
  );
}

export function RecoverForm({
  onDone,
}: {
  onDone: (account: RegistrationResponse) => void;
}) {
  const [code, setCode] = useState("");
  const [password, setPassword] = useState("");
  const { form, problems, submitting } = useAccountForm(
    "recovery",
    () => ({
      code: code.trim() ? undefined : "Enter your recovery code.",
      password: passwordProblem(password),
    }),
    () => redeemRecoveryCode(code.trim(), password),
    onDone,
  );

  return (
    <form {...form}>
      <Field
        label="Recovery code"
        hint="You were shown this when you created your account. If you downloaded it, look for a file named ohm-recovery-code.txt."
        problem={problems.code}
        value={code}
        onChange={setCode}
        autoComplete="off"
      />
      <Field
        label="New password"
        type="password"
        hint={passwordHint()}
        problem={problems.password}
        value={password}
        onChange={setPassword}
        autoComplete="new-password"
      />
      <Submit problem={problems.form} submitting={submitting} busy="Checking…">
        Set new password
      </Submit>
    </form>
  );
}

/** What a link from an admin asks for: everything, or only a new password. */
export function SetupForm({
  token,
  link,
  onDone,
}: {
  token: string;
  link: OpenedSetupLink;
  onDone: (account: RegistrationResponse) => void;
}) {
  const isNew = link.kind === "setup";
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [displayName, setDisplayName] = useState(
    // The first admin was not named by anyone. The node calls them "Admin".
    isNew && link.admin ? "" : link.display_name,
  );
  const { form, problems, submitting } = useAccountForm(
    isNew ? "sign_up" : "recovery",
    () => ({
      username: isNew ? usernameProblem(username) : undefined,
      password: passwordProblem(password, link.admin),
      displayName: displayName.trim() ? undefined : "Enter a display name.",
    }),
    () =>
      redeemSetupLink({
        token,
        password,
        ...(isNew && {
          username: username.trim(),
          display_name: displayName.trim(),
        }),
      }),
    onDone,
  );

  return (
    <form {...form}>
      {isNew && (
        <Field
          label="Username"
          hint={USERNAME_HINT}
          problem={problems.username}
          value={username}
          onChange={setUsername}
          autoComplete="username"
        />
      )}
      <Field
        label={isNew ? "Password" : "New password"}
        type="password"
        hint={passwordHint(link.admin)}
        problem={problems.password}
        value={password}
        onChange={setPassword}
        autoComplete="new-password"
      />
      {isNew && (
        <Field
          label="Display name"
          hint={DISPLAY_NAME_HINT}
          problem={problems.displayName}
          value={displayName}
          onChange={setDisplayName}
          maxLength={200}
          autoComplete="name"
        />
      )}
      <Submit problem={problems.form} submitting={submitting} busy="Saving…">
        {isNew ? "Set up account" : "Set new password"}
      </Submit>
    </form>
  );
}

export function ChangePasswordForm({ onDone }: { onDone: () => void }) {
  const { recover } = useEntrance();
  const admin = useAuth().user?.admin_role;
  const [current, setCurrent] = useState("");
  const [password, setPassword] = useState("");
  const { form, problems, submitting } = useAccountForm(
    "password_change",
    () => ({
      currentPassword: current ? undefined : "Enter your current password.",
      password: passwordProblem(password, admin),
    }),
    () => changePassword(current, password),
    onDone,
  );

  return (
    <form {...form}>
      <Field
        label="Current password"
        type="password"
        problem={problems.currentPassword}
        value={current}
        onChange={setCurrent}
        autoComplete="current-password"
      />
      <Field
        label="New password"
        type="password"
        hint={passwordHint(admin)}
        problem={problems.password}
        value={password}
        onChange={setPassword}
        autoComplete="new-password"
      />
      <Submit problem={problems.form} submitting={submitting} busy="Changing…">
        Set new password
      </Submit>
      <p className="text-sm">
        <Link href={recover} className="underline">
          Forgot your current password?
        </Link>
      </p>
    </form>
  );
}

/** Unlock admin access. Asks for a better password when the node says so. */
export function UnlockForm({ onDone }: { onDone: () => void }) {
  const queryClient = useQueryClient();
  const [current, setCurrent] = useState("");
  const [password, setPassword] = useState("");
  const [weak, setWeak] = useState(false);
  const { form, problems, submitting } = useAccountForm(
    "admin_unlock",
    () => ({
      currentPassword: current ? undefined : "Enter your password.",
      password: weak ? passwordProblem(password, true) : undefined,
    }),
    async () => {
      try {
        await unlockAdmin(current, weak ? password : undefined);
      } catch (err) {
        if (err instanceof ApiError && err.reason === "admin_password_weak") {
          setWeak(true);
        }
        throw err;
      }
      // What they may see has changed, starting with who they are.
      await queryClient.invalidateQueries({ queryKey: ["identity"] });
    },
    onDone,
  );

  return (
    <form {...form}>
      <Field
        label="Your password"
        type="password"
        problem={problems.currentPassword}
        value={current}
        onChange={setCurrent}
        autoComplete="current-password"
      />
      {weak && (
        <Field
          label="New password"
          type="password"
          hint={`${passwordHint(true)} It replaces the one you sign in with, and signs you out in other browsers.`}
          problem={problems.password}
          value={password}
          onChange={setPassword}
          autoComplete="new-password"
        />
      )}
      <Submit problem={problems.form} submitting={submitting} busy="Unlocking…">
        Unlock admin access
      </Submit>
    </form>
  );
}
