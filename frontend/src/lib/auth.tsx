// Who is logged in. The server says which mode it runs in (GET /api/config):
//
//   auth_mode "supabase" ─► supabase-js keeps the session; every API call carries its access token (a JWT)
//   auth_mode "dev"      ─► no login at all: the server treats every request as its dev user (local only)
import type { Session, SupabaseClient } from "@supabase/supabase-js";
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";

import { accountApi } from "../api/account";
import { configureClient } from "../api/client";
import type { AppConfig } from "../api/types";

type AuthValue = {
  config: AppConfig | undefined;
  configError: string | undefined;
  ready: boolean;
  signedIn: boolean;
  email: string | null;
  isDev: boolean;
  recovering: boolean; // the user arrived from a password-reset email
  signIn: (email: string, password: string) => Promise<void>;
  signUp: (email: string, password: string, name: string) => Promise<{ needsConfirmation: boolean }>;
  signInWithGoogle: () => Promise<void>;
  sendReset: (email: string) => Promise<void>;
  updatePassword: (password: string) => Promise<void>;
  signOut: () => Promise<void>;
};

const AuthContext = createContext<AuthValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [config, setConfig] = useState<AppConfig>();
  const [configError, setConfigError] = useState<string>();
  const [client, setClient] = useState<SupabaseClient>();
  const [session, setSession] = useState<Session | null>(null);
  const [ready, setReady] = useState(false);
  const [recovering, setRecovering] = useState(false);

  useEffect(() => {
    let unsub: (() => void) | undefined;
    accountApi
      .config()
      .then(async (cfg) => {
        setConfig(cfg);
        if (cfg.auth_mode !== "supabase") {
          setReady(true);
          return;
        }
        const { createClient } = await import("@supabase/supabase-js");
        const sb = createClient(cfg.supabase_url, cfg.supabase_publishable_key, {
          auth: { persistSession: true, autoRefreshToken: true, detectSessionInUrl: true },
        });
        setClient(sb);
        const { data } = await sb.auth.getSession();
        setSession(data.session);
        const sub = sb.auth.onAuthStateChange((event, next) => {
          setSession(next);
          if (event === "PASSWORD_RECOVERY") setRecovering(true);
        });
        unsub = () => sub.data.subscription.unsubscribe();
        setReady(true);
      })
      .catch(() => setConfigError("Could not reach the Relay server."));
    return () => unsub?.();
  }, []);

  useEffect(() => {
    configureClient({
      getToken: async () => {
        if (!client) return null;
        const { data } = await client.auth.getSession(); // refreshes the token when it is about to expire
        return data.session?.access_token ?? null;
      },
      onUnauthorized: () => {
        if (client) void client.auth.signOut();
      },
    });
  }, [client]);

  const need = useCallback((): SupabaseClient => {
    if (!client) throw new Error("Login is not configured on this server (AUTH_MODE=dev).");
    return client;
  }, [client]);

  const value = useMemo<AuthValue>(() => {
    const isDev = config?.auth_mode === "dev";
    return {
      config,
      configError,
      ready,
      isDev,
      recovering,
      signedIn: isDev || !!session,
      email: session?.user.email ?? null,
      signIn: async (email, password) => {
        const { error } = await need().auth.signInWithPassword({ email, password });
        if (error) throw new Error(error.message);
      },
      signUp: async (email, password, name) => {
        const { data, error } = await need().auth.signUp({
          email,
          password,
          options: { data: { name }, emailRedirectTo: `${window.location.origin}/app` },
        });
        if (error) throw new Error(error.message);
        return { needsConfirmation: !data.session };
      },
      signInWithGoogle: async () => {
        const { error } = await need().auth.signInWithOAuth({
          provider: "google",
          options: { redirectTo: `${window.location.origin}/app` },
        });
        if (error) throw new Error(error.message);
      },
      sendReset: async (email) => {
        const { error } = await need().auth.resetPasswordForEmail(email, {
          redirectTo: `${window.location.origin}/reset-password`,
        });
        if (error) throw new Error(error.message);
      },
      updatePassword: async (password) => {
        const { error } = await need().auth.updateUser({ password });
        if (error) throw new Error(error.message);
        setRecovering(false);
      },
      signOut: async () => {
        if (client) await client.auth.signOut();
      },
    };
  }, [config, configError, ready, session, recovering, client, need]);

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth outside AuthProvider");
  return ctx;
}
