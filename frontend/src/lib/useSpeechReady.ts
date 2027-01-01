// Wake the voice before a call. The earshot-speech GPU on Modal sleeps when idle; a call that starts while it
// sleeps gets a silent agent ("TTS failed: ReadTimeout"). So the call box asks first:
//
//   GET /v1/speech/status           → ready?  yes → "ready"
//   GET /v1/speech/status?wake=true → waits up to 50 s (this request wakes the GPU); not yet → ask again
//   ... up to about 5 minutes        → "failed" (the call can still start; typing works, the voice may not)
import { useEffect, useState } from "react";

import { api } from "../api/client";
import type { SpeechStatus } from "../api/types";

export type SpeechReady = "checking" | "waking" | "ready" | "failed";

const MAX_TRIES = 6; // 6 × 50 s ≈ 5 minutes

export function useSpeechReady(): SpeechReady {
  const [state, setState] = useState<SpeechReady>("checking");

  useEffect(() => {
    let stopped = false;
    (async () => {
      try {
        const first = await api.get<SpeechStatus>("/v1/speech/status");
        if (first.ready) return void (!stopped && setState("ready"));
        for (let i = 0; i < MAX_TRIES && !stopped; i++) {
          setState("waking");
          const s = await api.get<SpeechStatus>("/v1/speech/status", { wake: "true" });
          if (s.ready) return void (!stopped && setState("ready"));
        }
        if (!stopped) setState("failed");
      } catch {
        if (!stopped) setState("failed");
      }
    })();
    return () => {
      stopped = true;
    };
  }, []);

  return state;
}
