// How a call's timing is drawn. Every bar is built from the stage times the server measured for that turn
// (turns.vad_ms, stt_ms, tool_ms, llm_ms, tts_ms): nothing here is estimated or smoothed.
//
//   caller stops ─[silence]─[hearing]─[tool]─[thinking]─[speaking]─► first sound
import type { ReactNode } from "react";

import { fmtMs } from "../lib/format";

export type Stages = {
  vad_ms: number | null;
  stt_ms: number | null;
  tool_ms: number | null;
  llm_ms: number | null;
  tts_ms: number | null;
  first_audio_ms?: number | null;
};

const ORDER = [
  ["vad", "vad_ms", "silence"],
  ["stt", "stt_ms", "hearing"],
  ["tool", "tool_ms", "tool"],
  ["llm", "llm_ms", "thinking"],
  ["tts", "tts_ms", "speaking"],
] as const;

export function stageTotal(s: Stages): number {
  return ORDER.reduce((sum, [, k]) => sum + (s[k] ?? 0), 0);
}

export function hasStages(s: Stages): boolean {
  return ORDER.some(([, k]) => (s[k] ?? 0) > 0);
}

/** The thin bar under a turn on a call slip (mock-up `.wf`). scale = ms that fill the whole width. */
export function StageBar({ stages, scale = 1400 }: { stages: Stages; scale?: number }) {
  const total = stages.first_audio_ms ?? stageTotal(stages);
  return (
    <div className="wf" role="img" aria-label={`caller stops to first audio ${fmtMs(total)}`}>
      {ORDER.map(([cls, k]) => {
        const v = stages[k] ?? 0;
        return v > 0 ? <span key={cls} className={cls} style={{ width: `${Math.min(100, (v / scale) * 100)}%` }} /> : null;
      })}
    </div>
  );
}

export function Legend({ extra }: { extra?: ReactNode }) {
  return (
    <div className="wf-legend">
      {ORDER.map(([cls, , label]) => (
        <span key={cls}>
          <i style={{ background: `var(--stage-${cls})` }} />
          {label}
        </span>
      ))}
      {extra}
    </div>
  );
}

/** The per-turn waterfall on the call detail page (mock-up `.waterfall`). */
export function Waterfall({ rows }: { rows: { label: string; stages: Stages }[] }) {
  const scale = Math.max(1000, ...rows.map((r) => stageTotal(r.stages)));
  return (
    <div className="waterfall">
      {rows.map((r) => {
        let x = 0;
        return (
          <div className="row" key={r.label}>
            <span title={r.label}>{r.label}</span>
            <div className="lane">
              {ORDER.map(([cls, k, label]) => {
                const v = r.stages[k] ?? 0;
                if (v <= 0) return null;
                const left = x;
                x += v;
                return (
                  <span
                    key={cls}
                    title={`${label} ${fmtMs(v)}`}
                    style={{ left: `${(left / scale) * 100}%`, width: `${(v / scale) * 100}%`, background: `var(--stage-${cls})` }}
                  />
                );
              })}
            </div>
            <span className="fig">{fmtMs(r.stages.first_audio_ms ?? stageTotal(r.stages))}</span>
          </div>
        );
      })}
    </div>
  );
}

export function Line({ ts, who, cls, children }: { ts: string; who: string; cls: string; children: ReactNode }) {
  return (
    <div className={`line ${cls}`}>
      <span className="ts">{ts}</span>
      <span className="who">{who}</span>
      <p>{children}</p>
    </div>
  );
}

export function percentile(values: number[], p: number): number | null {
  if (!values.length) return null;
  const sorted = [...values].sort((a, b) => a - b);
  const i = Math.min(sorted.length - 1, Math.ceil((p / 100) * sorted.length) - 1);
  return sorted[Math.max(0, i)] ?? null;
}
