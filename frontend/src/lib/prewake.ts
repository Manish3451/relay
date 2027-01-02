// Wake the speech GPU the moment anyone opens Relay, before they log in.
//
//   page load ─► POST /v1/speech/prewake (no login, answers at once)
//             ─► the server starts waking the GPU in the background (~76 s cold start)
//   …they read the page, log in, open an agent… ─► the GPU is already warm when they press Call
//
// At most once per 5 minutes per tab (sessionStorage). The server has its own cooldown and daily cap
// (backend/app/api/v1/voice.py prewake), so a reload loop or a stranger can't keep the GPU awake all day.
const KEY = "relay-prewake";
const EVERY_MS = 5 * 60_000;

export function prewake(): void {
  try {
    const last = Number(sessionStorage.getItem(KEY) ?? 0);
    if (Date.now() - last < EVERY_MS) return;
    sessionStorage.setItem(KEY, String(Date.now()));
  } catch {
    // private mode without storage: still send it, the server throttles
  }
  void fetch("/v1/speech/prewake", { method: "POST", keepalive: true }).catch(() => undefined);
}
