// Which organisation the dashboard is acting for. Every API call sends it as X-Org-Id.
//
//   GET /v1/me ─► memberships [{org, role}] ─► the saved choice (localStorage) or the first one
//   no memberships yet ─► the app sends the user to onboarding to create one
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";

import { accountApi } from "../api/account";
import { configureClient, type ApiError } from "../api/client";
import type { Me, Org, Role } from "../api/types";
import { useAuth } from "./auth";
import { toApiError } from "./useApi";

const KEY = "relay.org";

type OrgValue = {
  me: Me | undefined;
  org: Org | undefined;
  role: Role | undefined;
  loading: boolean;
  error: ApiError | undefined;
  switchOrg: (id: string) => void;
  refresh: () => Promise<Me | undefined>;
  can: (min: Role) => boolean;
};

const RANK: Record<Role, number> = { viewer: 0, member: 1, admin: 2, owner: 3 };
const OrgContext = createContext<OrgValue | null>(null);

let currentOrg: string | null = localStorage.getItem(KEY);
configureClient({ getOrgId: () => currentOrg });

export function OrgProvider({ children }: { children: ReactNode }) {
  const { ready, signedIn } = useAuth();
  const [me, setMe] = useState<Me>();
  const [orgId, setOrgId] = useState<string | null>(currentOrg);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<ApiError>();

  const pick = useCallback((id: string | null) => {
    currentOrg = id;
    setOrgId(id);
    if (id) localStorage.setItem(KEY, id);
    else localStorage.removeItem(KEY);
  }, []);

  const refresh = useCallback(async () => {
    setLoading(true);
    try {
      const next = await accountApi.me();
      setMe(next);
      setError(undefined);
      const ids = next.memberships.map((m) => m.org.id);
      pick(currentOrg && ids.includes(currentOrg) ? currentOrg : (ids[0] ?? null));
      return next;
    } catch (e) {
      setError(toApiError(e));
      return undefined;
    } finally {
      setLoading(false);
    }
  }, [pick]);

  useEffect(() => {
    if (!ready) return;
    if (!signedIn) {
      setMe(undefined);
      setLoading(false);
      return;
    }
    void refresh();
  }, [ready, signedIn, refresh]);

  const value = useMemo<OrgValue>(() => {
    const membership = me?.memberships.find((m) => m.org.id === orgId);
    return {
      me,
      org: membership?.org,
      role: membership?.role,
      loading,
      error,
      refresh,
      switchOrg: (id) => {
        pick(id);
        window.location.assign("/app/agents"); // a clean reload: no page keeps data of the old org
      },
      can: (min) => !!membership && RANK[membership.role] >= RANK[min],
    };
  }, [me, orgId, loading, error, refresh, pick]);

  return <OrgContext.Provider value={value}>{children}</OrgContext.Provider>;
}

export function useOrg(): OrgValue {
  const ctx = useContext(OrgContext);
  if (!ctx) throw new Error("useOrg outside OrgProvider");
  return ctx;
}

/** After creating an org: make it the current one. */
export function selectOrg(id: string): void {
  currentOrg = id;
  localStorage.setItem(KEY, id);
}
