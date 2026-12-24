// How numbers, times and phones are written everywhere in the UI (one place, so pages agree).
import type { CampaignWindow } from "../api/types";

export function fmtMs(ms: number | null | undefined): string {
  if (ms == null) return "n/a";
  return ms >= 1000 ? `${(ms / 1000).toFixed(2)} s` : `${Math.round(ms)} ms`;
}

export function fmtDuration(ms: number | null | undefined): string {
  if (ms == null) return "n/a";
  const s = Math.round(ms / 1000);
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

export function fmtOffset(ms: number): string {
  return fmtDuration(ms);
}

export function fmtPct(rate: number | null | undefined, digits = 0): string {
  if (rate == null || Number.isNaN(rate)) return "n/a";
  return `${(rate * 100).toFixed(digits)}%`;
}

export function fmtInt(n: number | null | undefined): string {
  return n == null ? "n/a" : n.toLocaleString("en-US");
}

const sameDay = (a: Date, b: Date) =>
  a.getFullYear() === b.getFullYear() && a.getMonth() === b.getMonth() && a.getDate() === b.getDate();

/** "Today 10:42", "Yesterday 17:20", "Mon 4 Jan, 09:00" in the given (or the browser's) time zone. */
export function fmtWhen(iso: string | null | undefined, timeZone?: string): string {
  if (!iso) return "n/a";
  const d = new Date(iso);
  const time = d.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", timeZone });
  if (!timeZone) {
    const now = new Date();
    const yesterday = new Date(now.getTime() - 86_400_000);
    if (sameDay(d, now)) return `Today ${time}`;
    if (sameDay(d, yesterday)) return `Yesterday ${time}`;
  }
  const day = d.toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short", timeZone });
  return `${day}, ${time}`;
}

export function fmtDate(iso: string | null | undefined): string {
  if (!iso) return "n/a";
  return new Date(iso).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
}

/** +15550142277 → +1 555 014 2277 (US / Canada); other countries keep E.164 with a space after the code. */
export function fmtPhone(e164: string | null | undefined): string {
  if (!e164) return "";
  const us = /^\+1(\d{3})(\d{3})(\d{4})$/.exec(e164);
  if (us) return `+1 ${us[1]} ${us[2]} ${us[3]}`;
  return e164;
}

export function titleCase(s: string): string {
  const t = s.replace(/_/g, " ");
  return t.charAt(0).toUpperCase() + t.slice(1);
}

/** A datetime-local input value ("2027-01-08T10:00") for an ISO instant, in the browser's zone. */
export function toLocalInput(iso: string): string {
  const d = new Date(iso);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

export function fromLocalInput(value: string): string {
  return new Date(value).toISOString();
}

export function isoDate(d: Date): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

export function addDays(d: Date, n: number): Date {
  const out = new Date(d);
  out.setDate(out.getDate() + n);
  return out;
}

/** Monday 00:00 (local) of the week containing d. */
export function startOfWeek(d: Date): Date {
  const out = new Date(d.getFullYear(), d.getMonth(), d.getDate());
  const dow = (out.getDay() + 6) % 7;
  out.setDate(out.getDate() - dow);
  return out;
}

export const TIME_ZONES: string[] =
  typeof Intl.supportedValuesOf === "function" ? Intl.supportedValuesOf("timeZone") : ["UTC", "America/New_York"];

export function browserTimeZone(): string {
  return Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
}

/** {days: ["tue","wed"], start: "10:00", end: "17:00"} → "Tue, Wed, 10:00 to 17:00" */
export function windowText(w: CampaignWindow): string {
  const days = w.days.map((d) => d.charAt(0).toUpperCase() + d.slice(1)).join(", ");
  return `${days || "no days"}, ${w.start} to ${w.end}`;
}
