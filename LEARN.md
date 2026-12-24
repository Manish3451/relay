# Learn this (Milestone 0: planning a voice agent platform)

Time: about 3 hours (1 h reading PLAN.md + mockups, 1 h papers, 1 h videos/blogs).

## Concepts (ranked by importance)

1. **The voice loop and its latency budget.** A turn is VAD silence → STT → LLM first sentence → TTS first audio.
   Each stage gets a slice of a ~1 s budget; the silence window is usually the biggest slice. See PLAN.md § 1.
2. **The model proposes, code decides.** The LLM picks a tool and fills in what it heard; code checks the state
   allows that tool, fills in ids, and the database refuses anything unsafe. This is how you stop hallucinated actions.
3. **Idempotency.** Doing the same request twice has the same effect as once. A unique `idempotency_key` column
   turns a network retry into "here is the booking you already made", not a second booking.
4. **Exclusion constraints in Postgres.** `EXCLUDE USING gist (... with &&)` says "no two rows may overlap".
   No double booking, even if two calls book at the same millisecond.
5. **Multi-tenancy with row level security (RLS).** Every row has `org_id`; a Postgres policy hides other orgs' rows,
   so a bug in the API still cannot leak data.
6. **Ports and adapters.** The core talks to an interface (STT, TTS, LLM, telephony); each provider is a small
   class behind it. Swapping Maya for Deepgram is one adapter and a setting, then a re-run of the eval.

## Papers
- *ReAct: Synergizing Reasoning and Acting in Language Models*, Yao et al. (2022). Read the abstract and Figure 1:
  the think → act → observe loop our orchestrator runs.
- *τ-bench: A Benchmark for Tool-Agent-User Interaction in Real-World Domains*, Yao et al. (Sierra, 2024). Read the
  abstract, Figure 1 and the pass^k idea: it scores the database at the end, which is exactly our eval design.

## Blogs
- Stripe engineering blog, "Designing robust and predictable APIs with idempotency" (Brandur Leach): idempotency keys.
- Supabase docs, "Row Level Security": policies with `auth.uid()`.
- Pipecat docs (Daily): the pipeline model for voice agents and the Smart Turn model we already use from Earshot.

## Videos
- Hussein Nasser (YouTube) on database isolation and locking: why "check then insert" is not safe without a constraint.
- Any talk from the Pipecat / Daily team on voice-agent latency (search "Pipecat voice AI latency").

## Insights you would not easily find
- The cheapest latency win is not a faster model; it is starting STT before the turn ends (early STT) and saying
  a short "Okay." from cache while the real answer is made. Earshot measured this (see its README).
- A tool-call log is not only for debugging: it is the ground truth for "tool-call accuracy" in the eval.
- Simulated callers are great for *behaviour* metrics, useless for *latency* metrics. Latency must come from real calls.

## Roadmap steps covered
learning/ROADMAP.md: agents + tool calling, databases (constraints, transactions), auth.

## Check yourself
1. Two callers ask for 3 pm at the same moment. Which line of SQL in PLAN.md § 4 stops a double booking?
2. The book tool times out and the agent retries it. Why does the caller still get one booking?
3. Tiny exercise: draw the state machine for a "cancel my appointment" flow (3-4 states) and list which tools each state may use.
