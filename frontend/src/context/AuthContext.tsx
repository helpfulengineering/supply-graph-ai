import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  clearToken,
  getSessionOrigin,
  getToken,
  seedTokenFromEnv,
  setToken as persistToken,
  type SessionOrigin,
} from "../features/auth/tokenStorage";
import {
  fetchWhoami,
  logoutSession,
  type AuthenticatedUser,
} from "../api/ohm/identity";
import { ApiError } from "../api/ohm/client";
import { explainRefusal } from "../features/auth/refusal";
import {
  clearSessionHint,
  hasSessionHint,
  markSessionHint,
} from "../features/auth/sessionHint";

export type AuthContextValue = {
  token: string | null;
  user: AuthenticatedUser | null;
  /** An admin, whether or not their admin access is unlocked. */
  isAdmin: boolean;
  /** An admin who has to enter their password before doing admin work. */
  adminLocked: boolean;
  /** A node-scoped coordinate grant. Not an admin. */
  isCoordinator: boolean;
  hasWrite: boolean;
  isLoading: boolean;
  authError: Error | null;
  /**
   * Why the node refused the key that was just pasted. Unlike `authFailure`
   * this is not dismissible: it stays until the operator clears the session or
   * saves another key, so Settings → Session never reads as if the paste was
   * never stored (#649).
   */
  refusal: string | null;
  /** The website session was refused, so this visitor had one until now. */
  sessionEnded: boolean;
  /** `origin` decides whether the session outlives the tab — see tokenStorage. */
  setToken: (token: string, origin?: SessionOrigin) => Promise<void>;
  /** How the active session began, so the UI can say why it persists. */
  sessionOrigin: SessionOrigin | null;
  /** A pasted key or a session cookie. */
  signedIn: boolean;
  /** The browser just received a session cookie. */
  noteSession: () => Promise<void>;
  clear: () => void;
  /** Last 401/403 from a mutation or whoami — drives AuthBanner. */
  reportAuthFailure: (err: unknown) => void;
  clearAuthFailure: () => void;
  authFailure: string | null;
};

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const [token, setTokenState] = useState<string | null>(() => {
    seedTokenFromEnv();
    return getToken();
  });
  const [authFailure, setAuthFailure] = useState<string | null>(null);
  const [refusal, setRefusal] = useState<string | null>(null);
  const [sessionOrigin, setSessionOrigin] = useState<SessionOrigin | null>(() =>
    getSessionOrigin(),
  );
  const [sessionHint, setSessionHint] = useState<boolean>(() =>
    hasSessionHint(),
  );

  const [sessionEnded, setSessionEnded] = useState(false);
  // The same rule as `usesSession`, from state so that a change is rendered.
  const viaSession = sessionHint && sessionOrigin !== "pasted";

  const whoami = useQuery({
    queryKey: ["identity", "whoami", viaSession ? "session" : token],
    queryFn: fetchWhoami,
    enabled: sessionHint || Boolean(token),
    retry: false,
    staleTime: 60_000,
    // Admin access locks on the node by itself, so keep what the page says true.
    refetchInterval: ({ state: { data } }) =>
      data?.admin_role && data.permissions.includes("admin") ? 60_000 : false,
  });

  useEffect(() => {
    if (!(whoami.error instanceof ApiError) || whoami.error.status !== 401) {
      return;
    }
    if (viaSession) {
      clearSessionHint();
      setSessionHint(false);
      setSessionEnded(true);
      return;
    }
    const reason = explainRefusal(whoami.error.message);
    clearToken();
    setTokenState(null);
    setSessionOrigin(null);
    setAuthFailure(reason);
    setRefusal(reason);
  }, [whoami.error, viaSession]);

  // Records are cached as the last person was allowed to see them, so they go
  // whenever that person changes. Not the ones on screen: someone signing in
  // again over a half-filled form would lose what they typed.
  const forgetRecords = useCallback(
    () => queryClient.removeQueries({ type: "inactive" }),
    [queryClient],
  );

  const setToken = useCallback(
    async (next: string, origin: SessionOrigin = "pasted") => {
      setSessionEnded(false);
      persistToken(next, origin);
      setTokenState(getToken());
      setSessionOrigin(getSessionOrigin());
      setAuthFailure(null);
      setRefusal(null);
      forgetRecords();
      await queryClient.invalidateQueries({ queryKey: ["identity", "whoami"] });
    },
    [queryClient, forgetRecords],
  );

  const noteSession = useCallback(async () => {
    // Forget the last answer first. After an ended session it is a 401, and
    // the effect above would read it as this new session being refused.
    const settled = queryClient.resetQueries({
      queryKey: ["identity", "whoami"],
    });
    clearToken();
    setTokenState(null);
    setSessionOrigin(null);
    markSessionHint();
    setSessionHint(true);
    setSessionEnded(false);
    setAuthFailure(null);
    setRefusal(null);
    forgetRecords();
    await settled;
  }, [queryClient, forgetRecords]);

  const clear = useCallback(() => {
    const ended = hasSessionHint() ? logoutSession() : Promise.resolve();
    clearSessionHint();
    setSessionHint(false);
    setSessionEnded(false);
    clearToken();
    setTokenState(null);
    setSessionOrigin(null);
    setAuthFailure(null);
    setRefusal(null);
    queryClient.removeQueries({ queryKey: ["identity", "whoami"] });
    forgetRecords();
    // What is on screen goes too, but only once the session is over: asked for
    // again any sooner, the node would answer as if they were still here.
    void ended.catch(() => undefined).then(() => queryClient.resetQueries());
  }, [queryClient, forgetRecords]);

  const reportAuthFailure = useCallback(
    (err: unknown) => {
      if (!(err instanceof ApiError)) return;
      if (err.status === 403) {
        setAuthFailure(
          err.reason === "admin_password_needed"
            ? err.message
            : "You do not have permission to do that.",
        );
      } else if (err.status === 401) {
        setAuthFailure("You need to sign in to do that.");
        // Whatever this tab believed about who is signed in is out of date.
        void queryClient.invalidateQueries({
          queryKey: ["identity", "whoami"],
        });
      }
    },
    [queryClient],
  );

  const user = whoami.data ?? null;
  const permissions = user?.permissions ?? [];
  const adminUnlocked = permissions.includes("admin");
  const isAdmin = adminUnlocked || Boolean(user?.admin_role);
  const adminLocked = isAdmin && !adminUnlocked;
  const isCoordinator = (user?.capabilities ?? []).includes("coordinate");
  const hasWrite = isAdmin || permissions.includes("write");
  const signedIn = Boolean(token) || sessionHint;

  const value = useMemo<AuthContextValue>(
    () => ({
      token,
      user,
      isAdmin,
      adminLocked,
      isCoordinator,
      hasWrite,
      isLoading:
        (Boolean(token) || sessionHint) &&
        // Not while checking again: pages put a spinner in place of a form.
        (whoami.isPending || (whoami.isFetching && !user)),
      authError: whoami.error instanceof Error ? whoami.error : null,
      setToken,
      signedIn,
      noteSession,
      clear,
      reportAuthFailure,
      clearAuthFailure: () => setAuthFailure(null),
      authFailure,
      refusal,
      sessionEnded,
      sessionOrigin,
    }),
    [
      token,
      user,
      isAdmin,
      adminLocked,
      isCoordinator,
      hasWrite,
      whoami.isPending,
      whoami.isFetching,
      whoami.error,
      setToken,
      signedIn,
      noteSession,
      clear,
      reportAuthFailure,
      authFailure,
      refusal,
      sessionEnded,
      sessionOrigin,
      sessionHint,
    ],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used within AuthProvider");
  }
  return ctx;
}
