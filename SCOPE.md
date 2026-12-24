# Scope (Milestone 0: plan + mockups, nothing built yet)

**Relay** (working name) is a voice agent platform. A business signs up, builds a phone agent, gives it a number,
and the agent answers or makes calls and actually *does* things: checks a calendar, books, looks up a customer,
hands over to a person, sends a confirmation.

- **Problem:** small and mid-size businesses miss calls (after hours, lunch, busy lines). Every missed call is a
  missed booking. Existing voice bots either only talk (no real actions) or take actions nobody checks
  (double bookings, wrong phone numbers, made-up answers).
- **Who it is for:** any business that books time or follows up by phone: clinics, salons, home-services
  companies, logistics desks. These are *templates*, not the product. The product is generic.
- **The ONE core loop:**

```
 phone rings ─► agent hears ─► understands ─► calls a tool ─► backend CHECKS the action ─► agent says the result
                                                  │                    │
                                                  │                    └─ no double booking, safe retries
                                                  └─ every tool call written to a log, every turn timed
```

  In words: **one inbound call that ends in a correct, checked booking (or a correct handover), with a full trace.**

- **Around the core loop, the agent can DO everything a front desk does** (all in the plan, built after the core loop):
  1. **Outbound calls:** the agent places calls itself: follow-ups, reminders, confirmations, callbacks.
  2. **Scheduling of calls:** one-off ("call Dana Friday 10 AM"), recurring rules ("every Monday 9 AM"),
     campaigns (a contact list + a time window + retries on no-answer/busy, in the contact's time zone, never in
     quiet hours), and callbacks the caller asks for ("call me back after 5"). A scheduler worker runs them.
  3. **Calendar for the business:** check availability, book, reschedule, cancel. Built-in calendar by default;
     Google Calendar and Cal.com adapters, off without keys. Checked by the database: no double booking, safe retries.
  4. **Actions after a call:** SMS/email confirmation (adapters, off without keys), CRM update, webhook to the
     business's system, transfer to a human, and an automatic follow-up call when the goal was not reached.
  5. **Compliance guard for outbound:** consent flag per contact, do-not-call list, calling-hours check, and an
     AI disclosure line at the start of every call. Checked in code before any outbound call is dialled.

- **Done means (a check anyone could run, at the end of the build plan, not now):**
  1. Sign up, create an org, create an agent from the "booking" template in under 5 minutes.
  2. Call it (browser test call; a real phone number only after the user approves Twilio).
  3. Ask for a slot, change your mind once, give your phone number in two pieces. The agent books the right slot.
  4. Call again and ask for the same slot: the agent says it is taken (the database refuses the second booking).
  5. The call detail page shows the transcript, every tool call with its input and result, and a latency
     waterfall (STT, LLM, TTS) for every turn.
  6. Ask "call me back after 5": a scheduled call appears, and at 5 pm (in your time zone) the agent calls you.
  7. A contact marked do-not-call is never dialled, even inside a campaign; the attempt shows "blocked: DNC".
  8. `eval` runs 100+ simulated scenario calls offline (free, scripted) and prints the metrics table.
- **Targets (TARGETS, not results; nothing is measured yet):** P95 time-to-first-audio under 1.2 s after the caller
  stops; booking accuracy 95%+ on the scenario suite; zero double bookings; tool-call accuracy 90%+;
  transfer when asked 100%.
- **Out of scope (for now):** campaigns of more than a few hundred contacts a day, predictive dialling, billing with real payments, HIPAA/PCI compliance,
  more than English + Hindi, a visual drag-and-drop flow builder (v1 is a form-based state list), SMS chat,
  a marketplace of templates, mobile apps.
- **Milestone 0 (this one):** this file, `docs/PLAN.md`, clickable mockups in `design/mockups/`, LEARN.md draft.
  No backend code, no paid calls, no deploy.
- **After that:** the build milestones in `docs/PLAN.md` § 9, each one day or less, stopping after each one to explain.
