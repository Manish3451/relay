// Pick the agent's voice by ear: one card per voice, each with a ▶ sample.
//
//   ┌ Heart ───────── ▶ ┐ ┌ Bella ───────── ▶ ┐
//   │ US · female        │ │ US · female        │   click a card = choose it
//   │ Kokoro             │ │ Kokoro             │   click ▶     = hear it (doesn't choose)
//   └────────────────────┘ └────────────────────┘
//
// Samples are plain WAV files (public/voices/<id>.wav, made once by backend/scripts/make_voice_samples.py), so
// listening costs nothing and never wakes the GPU. A Hindi agent only shows the voices that speak Hindi.
import { useEffect, useRef, useState } from "react";

import { agentsApi } from "../api/agents";
import type { VoiceOption } from "../api/types";
import { useApi } from "../lib/useApi";

const LEGACY: Record<string, string> = { "warm-female": "af_heart", "calm-male": "am_michael" };

export function VoicePicker({ value, language, onChange, disabled }: {
  value: string;
  language: "en" | "hi";
  onChange: (id: string) => void;
  disabled?: boolean;
}) {
  const voices = useApi(() => agentsApi.voices(), []);
  const [playing, setPlaying] = useState<string | null>(null);
  const [missing, setMissing] = useState<Set<string>>(new Set());
  const audio = useRef<HTMLAudioElement | null>(null);
  const chosen = LEGACY[value] ?? value;

  useEffect(() => () => audio.current?.pause(), []);

  const play = (v: VoiceOption) => {
    audio.current?.pause();
    if (playing === v.id) return setPlaying(null);
    const a = new Audio(v.sample_url);
    audio.current = a;
    a.onended = () => setPlaying(null);
    a.onerror = () => {
      setPlaying(null);
      setMissing((m) => new Set(m).add(v.id));
    };
    setPlaying(v.id);
    void a.play().catch(() => setPlaying(null));
  };

  const list = (voices.data ?? []).filter((v) => v.languages.includes(language));
  if (voices.error) return <p className="hint">Couldn't load the voices.</p>;
  if (!voices.data) return <p className="hint">Loading voices…</p>;

  return (
    <div className="voicepick" role="radiogroup" aria-label="Voice">
      {list.map((v) => (
        <div key={v.id} className="voicecard" aria-checked={chosen === v.id} role="radio" tabIndex={disabled ? -1 : 0}
          aria-disabled={disabled}
          onClick={() => !disabled && onChange(v.id)}
          onKeyDown={(e) => {
            if (!disabled && (e.key === "Enter" || e.key === " ")) {
              e.preventDefault();
              onChange(v.id);
            }
          }}>
          <div>
            <strong>{v.name}</strong>
            <span className="sub">{v.accent} · {v.gender}</span>
            <span className="sub muted">{v.model}{v.languages.includes("hi") ? " · Hindi + English" : ""}</span>
          </div>
          <button type="button" className="voiceplay" aria-label={playing === v.id ? `Stop ${v.name}` : `Play ${v.name}`}
            disabled={missing.has(v.id)} title={missing.has(v.id) ? "No sample yet" : undefined}
            onClick={(e) => {
              e.stopPropagation();
              play(v);
            }}>
            {playing === v.id ? "■" : "▶"}
          </button>
        </div>
      ))}
    </div>
  );
}
