// Wake the voice before a call. The earshot-speech GPU on Modal sleeps when idle; a call that starts while it
// sleeps gets a silent agent ("TTS failed: ReadTimeout"). So the call box asks first:
//
//   GET /v1/speech/status           → ready?  yes → "ready"
//   GET /v1/speech/status?wake=true → waits up to 50 s (this request wakes the GPU); not yet → ask again
//   ... up to about 5 minutes        → "failed" (the call can still start; typing works, the voice may not)
//
// "Ready" goes stale: the GPU falls asleep again after a few idle minutes. So a call does not trust the check
// made when the page opened: it calls ensure() right before it starts, which checks again unless the voice was
// confirmed in the last minute.
//
//   open page ─► check ─► ready (15:43)
//   ... 15 minutes on the page, GPU sleeps ...
//   press Start ─► ensure(): older than 60 s ─► check again ─► asleep ─► wake ─► then start the call
import { useCallback, useEffect, useRef, useState } from "react";

import { api } from "../api/client";
import type { SpeechStatus } from "../api/types";

export type SpeechReady = "checking" | "waking" | "ready" | "failed";

const MAX_TRIES = 6; // 6 × 50 s ≈ 5 minutes
const FRESH_MS = 60_000; // a "ready" younger than this is trusted without asking again

export function useSpeechReady(): { state: SpeechReady; ensure: () => Promise<void> } {
  const [state, setState] = useState<SpeechReady>("checking");
  const readyAt = useRef(0);
  const running = useRef<Promise<void> | null>(null);
  const alive = useRef(true);

  const check = useCallback((): Promise<void> => {
    if (running.current) return running.current; // one check at a time; a second caller waits for the same one
    const set = (s: SpeechReady) => {
      if (alive.current) setState(s);
    };
    running.current = (async () => {
      try {
        set("checking");
        const first = await api.get<SpeechStatus>("/v1/speech/status");
        if (first.ready) {
          readyAt.current = Date.now();
          return set("ready");
        }
        for (let i = 0; i < MAX_TRIES && alive.current; i++) {
          set("waking");
          const s = await api.get<SpeechStatus>("/v1/speech/status", { wake: "true" });
          if (s.ready) {
            readyAt.current = Date.now();
            return set("ready");
          }
        }
        set("failed");
      } catch {
        set("failed");
      } finally {
        running.current = null;
      }
    })();
    return running.current;
  }, []);

  useEffect(() => {
    alive.current = true;
    void check();
    return () => {
      alive.current = false;
    };
  }, [check]);

  const ensure = useCallback(async () => {
    if (Date.now() - readyAt.current < FRESH_MS) return;
    await check();
  }, [check]);

  return { state, ensure };
}
