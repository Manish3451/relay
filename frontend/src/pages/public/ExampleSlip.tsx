// The signature call slip on the public pages. It is an illustration of the trace format (what the call
// detail page shows for a real call), labelled as such: no real call, business or timing is shown here.
import { Legend, StageBar } from "../../components/trace";

const TURNS: { who: string; text: string; tool?: boolean; stages?: [number, number, number, number, number] }[] = [
  { who: "Agent", text: "Hi, this is Relay, an automated assistant for a home-services company. How can I help?" },
  { who: "Caller", text: "Can someone fix my boiler Thursday afternoon?" },
  { who: "Tool", text: "check_availability(service=boiler, day=Thu, part_of_day=afternoon) gave 3 slots", tool: true },
  { who: "Agent", text: "I have 2 pm or 4:30 on Thursday. Which suits you?", stages: [360, 150, 210, 310, 140] },
  { who: "Caller", text: "Four thirty. My number is 555 0142… sorry, 555 014 2277." },
  { who: "Tool", text: "book_slot(slot=Thu 16:30) booked; a retry with the same key returns this booking", tool: true },
  { who: "Agent", text: "Done: Thursday at 4:30. I’ll text you a confirmation.", stages: [350, 140, 50, 280, 130] },
];

export function ExampleSlip({ stamp = "Booked" }: { stamp?: string }) {
  return (
    <article className="slip stock" aria-label="An illustrated call slip">
      <div className="slip-head">
        <b>Example call slip</b>
        <span className="small muted">Illustration of the trace format</span>
      </div>
      {TURNS.map((t, i) => (
        <div className="turn" key={i}>
          <span className="who">{t.who}</span>
          <p className={t.tool ? "tool" : undefined}>{t.text}</p>
          {t.stages ? (
            <StageBar stages={{ vad_ms: t.stages[0], stt_ms: t.stages[1], tool_ms: t.stages[2], llm_ms: t.stages[3], tts_ms: t.stages[4] }} />
          ) : null}
        </div>
      ))}
      <Legend />
      <span className="pressed">{stamp}</span>
    </article>
  );
}
