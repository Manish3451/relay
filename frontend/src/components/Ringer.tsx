// The browser "pretend phone" for outbound calls. When the scheduler dials a contact on a browser line
// (TELEPHONY_PROVIDER=browser), the attempt waits in GET /v1/calls/ringing until someone answers here,
// declines (counts as busy), or it times out (counts as no answer). Free: no phone company involved.
import { useCallback, useEffect, useState } from "react";

import { callsApi } from "../api/calls";
import { ApiError } from "../api/client";
import type { Ringing } from "../api/types";
import { fmtPhone } from "../lib/format";
import { useOrg } from "../lib/org";
import { Dialog, useToast } from "./feedback";
import { LiveCall } from "./LiveCall";

const POLL_MS = 4000;

export function Ringer() {
  const { org } = useOrg();
  const toast = useToast();
  const [ringing, setRinging] = useState<Ringing[]>([]);
  const [answering, setAnswering] = useState<Ringing | null>(null);

  useEffect(() => {
    if (!org) return;
    let stopped = false;
    let timer = 0;
    const tick = async () => {
      if (document.visibilityState === "visible") {
        try {
          const res = await callsApi.ringing();
          if (!stopped) setRinging(res.items);
        } catch (e) {
          if (e instanceof ApiError && e.status === 404) return; // a server without the voice routes: stop asking
        }
      }
      if (!stopped) timer = window.setTimeout(tick, POLL_MS);
    };
    void tick();
    return () => {
      stopped = true;
      window.clearTimeout(timer);
    };
  }, [org]);

  const getTicket = useCallback(() => callsApi.answer(answering?.attempt_id ?? ""), [answering]);

  const decline = async (r: Ringing) => {
    try {
      await callsApi.decline(r.attempt_id);
      setRinging((list) => list.filter((x) => x.attempt_id !== r.attempt_id));
    } catch (e) {
      toast(e instanceof Error ? e.message : "Could not decline", "bad");
    }
  };

  const first = ringing.find((r) => r.attempt_id !== answering?.attempt_id);

  return (
    <>
      {first ? (
        <div className="ringer stock" role="alert">
          <div>
            <b>Relay is calling {first.contact_name || fmtPhone(first.to_number)}</b>
            <span className="small muted">
              {" "}
              {first.agent_name}
              {first.purpose ? `: ${first.purpose}` : ""}. Answer here to play the contact.
            </span>
          </div>
          <div style={{ display: "flex", gap: 8 }}>
            <button type="button" className="btn btn--ink btn--sm" onClick={() => setAnswering(first)}>
              Answer
            </button>
            <button type="button" className="btn btn--card btn--sm" onClick={() => void decline(first)}>
              Decline
            </button>
          </div>
        </div>
      ) : null}
      {answering ? (
        <Dialog
          wide
          title={`Outbound call to ${answering.contact_name || fmtPhone(answering.to_number)}`}
          onClose={() => {
            setAnswering(null);
            setRinging((list) => list.filter((x) => x.attempt_id !== answering.attempt_id));
          }}
        >
          <LiveCall getTicket={getTicket} autoStart startLabel="Answer" />
        </Dialog>
      ) : null}
    </>
  );
}
