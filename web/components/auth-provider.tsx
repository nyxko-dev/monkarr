"use client";

import * as React from "react";
import { useRouter } from "next/navigation";

import { setCsrfToken, setUnauthorizedHandler } from "@/lib/api/client";
import { getSession } from "@/lib/api/endpoints";
import type { SessionInfo } from "@/lib/api/types";
import { useT } from "@/lib/i18n/provider";

export type AuthState =
  | { status: "loading" }
  | { status: "authenticated"; username: string }
  | { status: "anonymous" }
  | { status: "unreachable" };

interface AuthContextValue {
  state: AuthState;
  /** Call after a successful login (the API client already stored the CSRF token). */
  signedIn(info: SessionInfo): void;
  /** Call after logout or when a 401 shows the session is gone. */
  signedOut(): void;
  retry(): void;
}

const AuthContext = React.createContext<AuthContextValue | null>(null);

export function useAuth(): AuthContextValue {
  const value = React.useContext(AuthContext);
  if (value === null) throw new Error("useAuth must be used inside <AuthProvider>");
  return value;
}

/**
 * Client-side auth state (the export has no server to guard routes): the session is read once
 * at load from GET /api/auth/session, the CSRF token it returns stays in memory only.
 */
export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [state, setState] = React.useState<AuthState>({ status: "loading" });
  const [attempt, setAttempt] = React.useState(0);

  const signedOut = React.useCallback(() => {
    setCsrfToken(null);
    setState({ status: "anonymous" });
  }, []);

  React.useEffect(() => {
    setUnauthorizedHandler(signedOut);
    return () => setUnauthorizedHandler(null);
  }, [signedOut]);

  React.useEffect(() => {
    const controller = new AbortController();
    getSession(controller.signal)
      .then((info) => {
        setState(
          info.authenticated && info.username
            ? { status: "authenticated", username: info.username }
            : { status: "anonymous" },
        );
      })
      .catch((error: unknown) => {
        if (error instanceof DOMException && error.name === "AbortError") return;
        setState({ status: "unreachable" });
      });
    return () => controller.abort();
  }, [attempt]);

  const value = React.useMemo<AuthContextValue>(
    () => ({
      state,
      signedIn: (info) =>
        setState(
          info.authenticated && info.username
            ? { status: "authenticated", username: info.username }
            : { status: "anonymous" },
        ),
      signedOut,
      retry: () => {
        setState({ status: "loading" });
        setAttempt((n) => n + 1);
      },
    }),
    [state, signedOut],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

/** Wrap protected pages: redirects to /login when anonymous, renders nothing until known. */
export function RequireAuth({ children }: { children: React.ReactNode }) {
  const { state, retry } = useAuth();
  const router = useRouter();
  const t = useT();

  React.useEffect(() => {
    if (state.status === "anonymous") router.replace("/login");
  }, [state.status, router]);

  if (state.status === "unreachable") {
    return (
      <div role="alert" className="mx-auto mt-24 max-w-md space-y-4 p-6 text-center">
        <p>{t("auth.unreachable")}</p>
        <button
          type="button"
          onClick={retry}
          className="rounded-md bg-primary px-4 py-2 text-sm font-medium text-primary-foreground"
        >
          {t("common.tryAgain")}
        </button>
      </div>
    );
  }
  if (state.status !== "authenticated") {
    return (
      <p role="status" className="mt-24 text-center text-muted-foreground">
        {t("common.loading")}
      </p>
    );
  }
  return <>{children}</>;
}
