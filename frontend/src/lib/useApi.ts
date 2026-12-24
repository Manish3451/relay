// A tiny data hook: run a request, keep {data, error, loading}, and let the page refetch.
//
//   const agents = useApi(() => agentsApi.list(), []);
//   agents.loading / agents.error / agents.data / agents.refetch()
//
// Results of an older request are dropped if a newer one started (typing in a search box).
import { useCallback, useEffect, useRef, useState } from "react";

import { ApiError } from "../api/client";

export type ApiState<T> = {
  data: T | undefined;
  error: ApiError | undefined;
  loading: boolean;
  refetch: () => Promise<void>;
  setData: (update: T | ((prev: T | undefined) => T)) => void;
};

export function toApiError(e: unknown): ApiError {
  if (e instanceof ApiError) return e;
  return new ApiError(0, "error", e instanceof Error ? e.message : "Something went wrong");
}

export function useApi<T>(fetcher: () => Promise<T>, deps: readonly unknown[], opts: { enabled?: boolean } = {}): ApiState<T> {
  const enabled = opts.enabled ?? true;
  const [data, setDataState] = useState<T>();
  const [error, setError] = useState<ApiError>();
  const [loading, setLoading] = useState(enabled);
  const seq = useRef(0);
  const fetcherRef = useRef(fetcher);
  fetcherRef.current = fetcher;

  const run = useCallback(async () => {
    const mine = ++seq.current;
    setLoading(true);
    try {
      const result = await fetcherRef.current();
      if (mine === seq.current) {
        setDataState(result);
        setError(undefined);
      }
    } catch (e) {
      if (mine === seq.current) setError(toApiError(e));
    } finally {
      if (mine === seq.current) setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (!enabled) {
      setLoading(false);
      return;
    }
    void run();
    // the caller lists what the request depends on, like useEffect
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [enabled, run, ...deps]);

  const setData = useCallback((update: T | ((prev: T | undefined) => T)) => {
    setDataState((prev) => (typeof update === "function" ? (update as (p: T | undefined) => T)(prev) : update));
  }, []);

  return { data, error, loading, refetch: run, setData };
}

/** Re-run a refetch every `ms` while the tab is visible (live pages). */
export function usePolling(refetch: () => Promise<void>, ms: number, active = true): void {
  useEffect(() => {
    if (!active) return;
    const id = window.setInterval(() => {
      if (document.visibilityState === "visible") void refetch();
    }, ms);
    return () => window.clearInterval(id);
  }, [refetch, ms, active]);
}

export type Mutation<A extends unknown[], R> = {
  run: (...args: A) => Promise<R | undefined>;
  busy: boolean;
  error: ApiError | undefined;
  reset: () => void;
};

/** Wrap a write: tracks busy + the last error; resolves undefined instead of throwing so forms stay simple. */
export function useMutation<A extends unknown[], R>(fn: (...args: A) => Promise<R>): Mutation<A, R> {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError>();
  const fnRef = useRef(fn);
  fnRef.current = fn;
  const run = useCallback(async (...args: A) => {
    setBusy(true);
    setError(undefined);
    try {
      return await fnRef.current(...args);
    } catch (e) {
      setError(toApiError(e));
      return undefined;
    } finally {
      setBusy(false);
    }
  }, []);
  return { run, busy, error, reset: () => setError(undefined) };
}
