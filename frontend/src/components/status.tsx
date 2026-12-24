// One place that decides how a status word looks (its tag tone and its label).
import type {
  AgentStatus, AttemptResult, CampaignStatus, KbStatus, Outcome, ScheduleStatus, SyncStatus,
} from "../api/types";
import { titleCase } from "../lib/format";
import { Tag, type Tone } from "./ui";

const OUTCOME: Record<Outcome, [Tone, string]> = {
  booked: ["ok", "Booked"],
  rescheduled: ["ok", "Rescheduled"],
  cancelled: ["", "Cancelled"],
  transferred: ["warn", "Transferred"],
  callback_scheduled: ["", "Callback set"],
  message_taken: ["", "Message taken"],
  info_given: ["", "Answered"],
  no_action: ["off", "No action"],
  wrong_number: ["off", "Wrong number"],
  voicemail: ["off", "Voicemail"],
  failed: ["bad", "Failed"],
};

const SCHEDULE: Record<ScheduleStatus, Tone> = {
  scheduled: "",
  calling: "live",
  done: "ok",
  no_answer: "off",
  busy: "off",
  retrying: "warn",
  blocked: "bad",
  failed: "bad",
  cancelled: "off",
};

const ATTEMPT: Record<AttemptResult, Tone> = {
  ringing: "live",
  answered: "ok",
  no_answer: "off",
  busy: "off",
  blocked: "bad",
  failed: "bad",
};

export function OutcomeTag({ outcome, live }: { outcome: Outcome | null; live?: boolean }) {
  if (live) return <Tag tone="live">Live</Tag>;
  if (!outcome) return <Tag tone="off">No outcome</Tag>;
  const [tone, label] = OUTCOME[outcome];
  return <Tag tone={tone}>{label}</Tag>;
}

export function outcomeLabel(outcome: Outcome): string {
  return OUTCOME[outcome][1];
}

export function ScheduleTag({ status, reason }: { status: ScheduleStatus; reason?: string | null }) {
  const label = status === "blocked" && reason ? reason : titleCase(status);
  return <Tag tone={SCHEDULE[status]}>{label}</Tag>;
}

export function AttemptTag({ result }: { result: AttemptResult }) {
  return <Tag tone={ATTEMPT[result]}>{titleCase(result)}</Tag>;
}

export function AgentStatusTag({ status }: { status: AgentStatus }) {
  const tone: Tone = status === "live" ? "live" : status === "paused" ? "warn" : "off";
  return <Tag tone={tone}>{titleCase(status)}</Tag>;
}

export function CampaignTag({ status }: { status: CampaignStatus }) {
  const tone: Tone = status === "running" ? "live" : status === "done" ? "ok" : status === "paused" ? "warn" : "off";
  return <Tag tone={tone}>{status === "done" ? "Finished" : titleCase(status)}</Tag>;
}

export function KbTag({ status }: { status: KbStatus }) {
  if (status === "indexed") return <Tag tone="ok">Indexed</Tag>;
  if (status === "failed") return <Tag tone="bad">Could not read</Tag>;
  return <Tag tone="warn">Indexing</Tag>;
}

export function SyncTag({ status }: { status: SyncStatus }) {
  if (status === "failed") return <Tag tone="bad">Held: calendar sync failed</Tag>;
  if (status === "pending_push") return <Tag tone="warn">Waiting to sync</Tag>;
  if (status === "pushed") return <Tag tone="ok">Synced</Tag>;
  return null;
}
