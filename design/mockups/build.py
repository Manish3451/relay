"""Writes every Relay mock-up page from shared parts: python3 build.py (no libraries needed).

    public pages:  sample bar + slab nav + body + footer
    app pages:     sample notice + left rail + top bar + body
All names, numbers, companies and phone numbers on every page are made up (sample data).
"""
from pathlib import Path

OUT = Path(__file__).parent
SAMPLE = "Mock-up. Every name, number, company and phone number on this page is made up."

PRESS_SVG = """<svg width="0" height="0" aria-hidden="true" style="position:absolute"><filter id="press"><feTurbulence type="fractalNoise" baseFrequency="0.9" numOctaves="1" seed="4" result="n"/><feColorMatrix in="n" type="matrix" values="0 0 0 0 0  0 0 0 0 0  0 0 0 0 0  0 0 0 -2.2 1.6" result="m"/><feComposite in="SourceGraphic" in2="m" operator="in"/></filter></svg>"""

PUBLIC = [("features.html", "Product"), ("use-cases.html", "Use cases"), ("pricing.html", "Pricing"), ("docs.html", "Docs")]

RAIL = [
    ("Build", [("agents.html", "Agents", "4"), ("knowledge.html", "Knowledge", ""), ("numbers.html", "Phone numbers", "")]),
    ("Run", [("live.html", "Live calls", "3"), ("calls.html", "Calls", ""), ("scheduled.html", "Scheduled calls", "18"), ("campaigns.html", "Campaigns", ""), ("bookings.html", "Bookings", ""), ("contacts.html", "Contacts", "")]),
    ("Measure", [("analytics.html", "Analytics", ""), ("evals.html", "Evaluations", "")]),
    ("Set up", [("calendar.html", "Calendar", ""), ("integrations.html", "Integrations", ""), ("settings.html", "Settings", "")]),
]


def doc(name, title, body):
    (OUT / name).write_text(f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} | Relay mock-up</title>
<meta name="description" content="Relay mock-up: {title}. Sample data only.">
<link rel="stylesheet" href="site.css">
</head>
<body>
{PRESS_SVG}
{body}
</body>
</html>
""")


# ---------------------------------------------------------------- public chrome
def slab(cur):
    links = "".join(f'<a href="{h}"{" aria-current=\"page\"" if h == cur else ""}>{t}</a>' for h, t in PUBLIC)
    return f"""<div class="sample-bar"><div class="container">{SAMPLE}</div></div>
<header class="slab"><div class="container">
  <a class="wordmark" href="landing.html">Relay</a>
  <nav aria-label="Main">{links}</nav>
  <span class="grow"></span>
  <a class="signin" href="login.html">Log in</a>
  <a class="btn btn--card" href="signup.html">Start free</a>
</div></header>"""


FOOT = """<footer class="foot"><div class="container">
  <div class="cols">
    <div><a class="wordmark" href="landing.html">Relay</a><p class="small muted" style="margin-top:8px;max-width:30ch">Phone agents that answer, book, call back and hand over. Built as an engineering case study.</p></div>
    <div><h2>Product</h2><ul><li><a href="features.html">How it works</a></li><li><a href="use-cases.html">Use cases</a></li><li><a href="pricing.html">Pricing</a></li></ul></div>
    <div><h2>Build</h2><ul><li><a href="docs.html">API overview</a></li><li><a href="docs.html#webhooks">Webhooks</a></li><li><a href="evals.html">Evaluations</a></li></ul></div>
    <div><h2>Account</h2><ul><li><a href="signup.html">Sign up</a></li><li><a href="login.html">Log in</a></li><li><a href="forgot.html">Reset password</a></li></ul></div>
    <div><h2>Mock-ups</h2><ul><li><a href="index.html">All pages</a></li><li><a href="agents.html">The app</a></li></ul></div>
  </div>
  <p class="legal">Relay is a working name. No customers, logos or results are shown because none exist yet.</p>
</div></footer>"""


def public(name, title, cur, body):
    doc(name, title, f"{slab(cur)}\n<main>\n{body}\n</main>\n{FOOT}")


# ---------------------------------------------------------------- the call slip (signature)
def wf(vad, stt, llm, tts, tool=0):
    tot = vad + stt + llm + tts + tool
    parts = [("vad", vad), ("stt", stt), ("tool", tool), ("llm", llm), ("tts", tts)]
    spans = "".join(f'<span class="{c}" style="width:{v / 1400 * 100:.1f}%"></span>' for c, v in parts if v)
    return f'<div class="wf" role="img" aria-label="caller stops to first audio {tot} ms">{spans}</div>'


LEGEND = '<div class="wf-legend"><span><i style="background:var(--stage-vad)"></i>silence</span><span><i style="background:var(--stage-stt)"></i>hearing</span><span><i style="background:var(--stage-tool)"></i>tool</span><span><i style="background:var(--stage-llm)"></i>thinking</span><span><i style="background:var(--stage-tts)"></i>speaking</span></div>'


def slip(stamp="Booked"):
    return f"""<article class="slip stock" aria-label="A sample call slip">
  <div class="slip-head"><b>Call 4821</b><span class="small muted">Inbound, Front desk agent, 2 min 14 s</span></div>
  <div class="turn"><span class="who">Agent</span><p>Hi, this is the automated assistant for Northfield Home Services. How can I help?</p></div>
  <div class="turn"><span class="who">Caller</span><p>Can someone fix my boiler Thursday afternoon?</p>{wf(380, 160, 0, 0)}</div>
  <div class="turn"><span class="who">Tool</span><p class="tool">check_availability(service=boiler, day=Thu, after=13:00) gave 3 slots, 212 ms</p></div>
  <div class="turn"><span class="who">Agent</span><p>I have 2 pm or 4:30 on Thursday. Which suits you?</p>{wf(360, 150, 310, 140, 212)}</div>
  <div class="turn"><span class="who">Caller</span><p>Four thirty. My number is 555 0142… sorry, 555 014 2277.</p>{wf(400, 170, 0, 0)}</div>
  <div class="turn"><span class="who">Tool</span><p class="tool">book_slot(slot=Thu 16:30, tech=R. Okafor) booked, key a91f…, 48 ms</p></div>
  <div class="turn"><span class="who">Agent</span><p>Done: Thursday at 4:30. I’ll text you a confirmation.</p>{wf(350, 140, 280, 130, 48)}</div>
  {LEGEND}
  <span class="pressed">{stamp}</span>
</article>"""


# ---------------------------------------------------------------- app chrome
def rail(cur):
    groups = []
    for g, items in RAIL:
        links = "".join(
            f'<a href="{h}"{" aria-current=\"page\"" if h == cur else ""}><span>{t}</span>{f"<span class=\"count\">{c}</span>" if c else ""}</a>'
            for h, t, c in items)
        groups.append(f'<div class="group"><h5>{g}</h5>{links}</div>')
    return f"""<aside class="rail" aria-label="App">
  <div class="org"><a class="wordmark" href="agents.html">Relay</a><span class="tag">Northfield</span></div>
  {"".join(groups)}
  <span class="grow"></span>
  <div class="me">Ana Ruiz, owner<br>Northfield Home Services</div>
</aside>"""


def app(name, title, cur, crumbs, body):
    crumb = " / ".join(f'<a href="{h}">{t}</a>' if h else t for h, t in crumbs)
    doc(name, title, f"""<div class="app">
{rail(cur)}
<div class="main">
<header class="topbar">
  <a class="btn btn--card btn--sm mob" href="index.html">Menu</a>
  <nav class="crumbs" aria-label="Breadcrumb">{crumb}</nav>
  <span class="grow"></span>
  <label class="visually-hidden" for="q">Search</label><input id="q" class="input search" placeholder="Search calls, contacts, bookings">
  <a class="btn btn--card btn--sm" href="agent-builder.html#test">Test call</a>
</header>
<main class="content">
<p class="sample"><strong>Sample data.</strong> Every name, number, company and phone number on this page is made up.</p>
{body}
</main>
</div>
</div>""")


def head(h1, sub, acts=""):
    return f'<div class="head-row"><div><h1>{h1}</h1><p>{sub}</p></div><div class="acts">{acts}</div></div>'


def table(cols, rows, fig=()):
    th = "".join(f'<th{" class=\"fig\"" if i in fig else ""}>{c}</th>' for i, c in enumerate(cols))
    trs = "".join("<tr>" + "".join(f'<td{" class=\"fig\"" if i in fig else ""}>{v}</td>' for i, v in enumerate(r)) + "</tr>" for r in rows)
    return f'<div class="tablewrap"><table class="t"><thead><tr>{th}</tr></thead><tbody>{trs}</tbody></table></div>'


def box(title, inner, right=""):
    return f'<section class="panelbox"><header><h2>{title}</h2>{right}</header><div class="body">{inner}</div></section>'


def stats(items):
    return '<div class="stats">' + "".join(f'<div><span class="k">{k}</span><span class="v">{v}</span></div>' for k, v in items) + "</div>"


T = lambda c, t: f'<span class="tag tag--{c}">{t}</span>' if c else f'<span class="tag">{t}</span>'

# ================================================================ PUBLIC PAGES
public("landing.html", "Phone agents that do the work", "", f"""
<section class="corridor"><div class="inner">
  <h1>Phone agents that do the work</h1>
  <p class="lead">They answer, book, call back. Every action is checked.</p>
  <div class="actions"><a class="btn btn--ink" href="signup.html">Start free</a><a href="call-detail.html">Read a call trace</a></div>
</div></section>

<section class="section desk"><div class="container pinned">
  <div class="hold">{slip()}</div>
  <div class="panels">
    <div class="panel"><span class="n">1</span><h2>It hears when you stop</h2><p>A turn model decides you are done. Hearing starts before the pause ends.</p></div>
    <div class="panel"><span class="n">2</span><h2>It may only do what the step allows</h2><p>The agent follows a flow you write: greet, identify, collect, confirm, act. Each step opens its own set of tools.</p></div>
    <div class="panel"><span class="n">3</span><h2>The database has the last word</h2><p>Two callers, one slot: the second booking is refused. Retries never book twice.</p></div>
    <div class="panel"><span class="n">4</span><h2>It follows up on its own</h2><p>A text after the call, a callback at five, a reminder the day before.</p></div>
  </div>
</div></section>

<section class="section"><div class="container">
  <div class="section-head"><h2>What an agent can do</h2></div>
  <div class="rows">
    <div><h3>Answer and book</h3><p>Check, book, move or cancel, on the built-in calendar or yours.</p></div>
    <div><h3>Call out</h3><p>Reminders, callbacks and campaigns, in each contact’s time zone.</p></div>
    <div><h3>Know the caller</h3><p>Find or create them; update the record after.</p></div>
    <div><h3>Hand over</h3><p>To a person when asked, or when a system is down.</p></div>
    <div><h3>Tell your systems</h3><p>Webhooks, texts, emails, and a follow-up call when needed.</p></div>
  </div>
</div></section>

<section class="section" style="padding-top:0"><div class="container split">
  <div class="section-head" style="margin:0"><h2>An agent is a readable file</h2><p class="muted">Prompt, flow, tools and voice in one object.</p></div>
<pre class="code">{{
  "name": "Front desk",
  "voice": {{ "tts": "maya2", "stt": "maya-transcribe" }},
  "flow": ["greet", "identify", "collect", "confirm", "act", "close"],
  "tools": {{
    "collect": ["check_availability"],
    "act":     ["book_slot", "send_confirmation"],
    "any":     ["transfer_to_human", "schedule_callback"]
  }},
  "after_call": ["update_crm", "webhook", "follow_up_if_missed"]
}}</pre>
</div></section>

<section class="section" style="padding-top:0"><div class="container">
  <div class="section-head"><h2>Questions</h2></div>
  <div class="rows">
    <details><summary>Which voices and models does it use?</summary><p>By default our own speech models on a rented GPU. Deepgram, ElevenLabs and Twilio switch on when you add a key.</p></details>
    <details><summary>Can it double-book?</summary><p>No. Bookings are checked by a database rule, not by the AI.</p></details>
  </div>
</div></section>

<section class="board close"><div class="container"><h2>Build your first agent</h2><a class="btn btn--card" href="signup.html">Start free</a></div></section>
""")

public("features.html", "How Relay works", "features.html", f"""
<section class="container page-head"><h1>How a call moves through Relay</h1><p class="lead muted">Nine parts. The model proposes; code and the database decide.</p></section>
<section class="container section" style="padding-top:0">
<div class="cards3">
  <div class="stock"><h2>Phone line</h2><p class="small">Twilio or a browser call become one audio stream. The rest never knows which.</p></div>
  <div class="stock"><h2>Turn taking</h2><p class="small">Voice detection, a turn model and barge-in: talk over the agent and it stops.</p></div>
  <div class="stock"><h2>Hearing</h2><p class="small">Speech to text with live partial words. Self-hosted by default.</p></div>
  <div class="stock"><h2>The flow</h2><p class="small">A state machine you edit. Each state lists the tools it may use.</p></div>
  <div class="stock"><h2>Tools</h2><p class="small">Calendar, CRM, transfer, callbacks, messages, webhooks. Every run logged.</p></div>
  <div class="stock"><h2>Speaking</h2><p class="small">Sentence by sentence, cancelled the instant the caller talks.</p></div>
  <div class="stock"><h2>Scheduler</h2><p class="small">One-off, recurring and campaign calls, retries, callbacks, quiet hours.</p></div>
  <div class="stock"><h2>Records</h2><p class="small">Calls, turns, tool runs, bookings and contacts in Postgres, one org per business.</p></div>
  <div class="stock"><h2>Dashboard</h2><p class="small">Build, watch live, read traces, run the scenario suite.</p></div>
</div></section>
<section class="section desk"><div class="container split">
  <div class="section-head" style="margin:0"><h2>Where the second goes</h2><p class="muted">The budget for one turn, from the caller’s last word to the agent’s first sound. A target, not a measurement.</p></div>
  <div class="stock slip">
    <div class="waterfall">
      <div class="row"><span>silence window</span><div class="lane"><span style="left:0;width:30%;background:var(--stage-vad)"></span></div><span class="fig">350 ms</span></div>
      <div class="row"><span>hearing (starts early)</span><div class="lane"><span style="left:18%;width:14%;background:var(--stage-stt)"></span></div><span class="fig">150 ms</span></div>
      <div class="row"><span>thinking, first sentence</span><div class="lane"><span style="left:32%;width:26%;background:var(--stage-llm)"></span></div><span class="fig">300 ms</span></div>
      <div class="row"><span>speaking, first audio</span><div class="lane"><span style="left:58%;width:13%;background:var(--stage-tts)"></span></div><span class="fig">150 ms</span></div>
      <div class="row"><b>target, 95% of turns</b><div class="lane"><span style="left:0;width:100%;background:transparent;border-right:2px solid var(--color-ink)"></span></div><b class="fig">1.2 s</b></div>
    </div>
  </div>
</div></section>
<section class="container section">
  <div class="section-head"><h2>Swap any provider</h2></div>
  {table(["Part", "Default (self-hosted)", "With your key", "Without a key"], [
    ["Hearing", "Maya Transcribe on a GPU", "Deepgram", "fake (for tests)"],
    ["Speaking", "Maya 2 on a GPU", "ElevenLabs", "fake (silence)"],
    ["Phone line", "browser call", "Twilio", "browser only"],
    ["Calendar", "built-in", "Google Calendar, Cal.com", "built-in"],
    ["Messages", "logged, not sent", "Twilio SMS, email", "logged, not sent"]])}
</section>
""")

def usecase(title, who, states, tools, after):
    st = "".join(f"<span class=\"tag\">{s}</span>" for s in states)
    tl = "".join(f"<li><code class=\"mono small\">{t}</code></li>" for t in tools)
    return f"""<div class="stock" style="padding:var(--space-lg);display:grid;gap:var(--space-sm)"><h2 class="card-title">{title}</h2><p class="small muted">{who}</p>
<div class="flow"><div class="tools">{st}</div></div><ul class="ticks">{tl}</ul><p class="small"><b>After the call:</b> {after}</p><a class="btn btn--card btn--sm" href="onboarding.html">Start from this template</a></div>"""

public("use-cases.html", "Use cases", "use-cases.html", f"""
<section class="container page-head"><h1>Any business that books by phone</h1><p class="lead muted">Templates are starting points. Change every state and tool.</p></section>
<section class="container section" style="padding-top:0"><div class="halves" style="gap:var(--gap-columns)">
{usecase("Clinic front desk", "New and returning patients, after hours and at lunch.", ["greet", "identify", "collect", "confirm", "book", "close"], ["find_contact", "check_availability", "book_slot", "transfer_to_human"], "text confirmation, reminder call 24 h before.")}
{usecase("Salon and studio", "Stylist, service length and buffers matter.", ["greet", "service", "stylist", "slot", "book", "close"], ["check_availability", "book_slot", "reschedule_booking", "cancel_booking"], "text confirmation, rebook nudge after 6 weeks.")}
{usecase("Home services", "Boiler, plumbing, electrical: a technician and a time window.", ["greet", "problem", "address", "window", "book", "close"], ["create_contact", "check_availability", "book_slot", "send_webhook"], "job sent to the dispatch system, callback if no slot.")}
{usecase("Logistics follow-up", "The agent calls out: confirm a delivery, a pickup or a document.", ["disclose", "verify", "ask", "record", "close"], ["find_contact", "update_contact", "schedule_callback", "send_webhook"], "result posted to the TMS, retry on no answer.")}
</div></section>
""")

public("pricing.html", "Pricing", "pricing.html", f"""
<section class="container page-head"><h1>Pricing</h1><p class="lead muted">Sample prices. Nothing is decided or for sale.</p></section>
<section class="board section"><div class="container split">
  <div><p class="price-big">$0<small> to build and test</small></p><p class="muted" style="margin-top:var(--space-lg)">Browser test calls, the scenario suite and every dashboard page.</p><p style="margin-top:var(--space-lg)"><a class="btn btn--card" href="signup.html">Start free</a></p></div>
  <ul class="ticks" style="font-size:var(--text-md);gap:var(--space-sm)"><li>Unlimited agents and flows</li><li>Built-in calendar and CRM</li><li>Call traces with per-stage timing</li><li>100+ simulated scenario calls</li><li>Self-hosted voices on a GPU that sleeps when idle</li></ul>
</div></section>
<section class="container section">
<div class="cards3">
  <div class="stock"><h2>Build</h3><p class="price-big" style="font-size:var(--text-3xl)">$0</p><ul class="ticks"><li>Browser calls only</li><li>1 org, 3 seats</li></ul><a class="btn btn--card btn--sm" href="signup.html">Start free</a></div>
  <div class="stock"><h2>Launch</h3><p class="price-big" style="font-size:var(--text-3xl)">$49<small> / month</small></p><ul class="ticks"><li>Phone numbers and outbound calls</li><li>Per-minute speech and phone costs at cost</li><li>Campaigns and callbacks</li></ul><a class="btn btn--ink btn--sm" href="signup.html">Start free</a></div>
  <div class="stock"><h2>Scale</h3><p class="price-big" style="font-size:var(--text-3xl)">Ask</p><ul class="ticks"><li>Your own GPU region</li><li>SSO and audit export</li></ul><a class="btn btn--card btn--sm" href="docs.html">Read the docs</a></div>
</div>
</section>
""")

public("docs.html", "API overview", "docs.html", f"""
<section class="container page-head"><h1>API overview</h1><p class="lead muted">Every dashboard action is an API call.</p></section>
<section class="container section" style="padding-top:0"><div class="split" style="align-items:start">
  <div style="display:grid;gap:var(--space-lg)">
    <h2>Authentication</h2><p>Send <code class="mono">Authorization: Bearer rk_live_…</code>. Keys are stored as a hash and can be revoked in Settings.</p>
    <h2>Idempotency</h2><p>Send <code class="mono">Idempotency-Key</code> on every POST. The same key twice returns the first result.</p>
  </div>
<pre class="code"><span class="c"># schedule a callback for Friday 10:00 in the contact’s time zone</span>
curl -X POST https://api.relay.example/v1/scheduled-calls \\
  -H "Authorization: Bearer rk_live_xxx" \\
  -H "Idempotency-Key: 7f2c-callback-ana" \\
  -d '{{"agent_id":"ag_front_desk",
       "contact_id":"ct_2291",
       "due_local":"2027-01-08T10:00",
       "purpose":"confirm boiler visit"}}'

<span class="c"># 201</span>
{{"id":"sc_8812","status":"scheduled","due_at":"2027-01-08T15:00:00Z",
 "compliance":{{"consent":true,"dnc":false,"inside_hours":true}}}}</pre>
</div></section>
<section class="container section" style="padding-top:0">
  <div class="section-head"><h2>Endpoints</h2></div>
  {table(["Method", "Path", "What it does"], [
    ["GET POST", "<code class='mono'>/v1/agents</code>", "list and create agents"], ["POST", "<code class='mono'>/v1/agents/{id}/publish</code>", "freeze a draft into a version"],
    ["POST", "<code class='mono'>/v1/calls/outbound</code>", "the agent calls someone now"], ["GET", "<code class='mono'>/v1/calls/{id}</code>", "transcript, tool runs, per-turn timing"],
    ["GET POST", "<code class='mono'>/v1/scheduled-calls</code>", "one-off scheduled calls"], ["GET POST", "<code class='mono'>/v1/campaigns</code>", "contact list, window, retries"],
    ["GET", "<code class='mono'>/v1/calendar/availability</code>", "open slots for a service"], ["GET POST", "<code class='mono'>/v1/bookings</code>", "bookings; refused if they overlap"],
    ["GET POST", "<code class='mono'>/v1/contacts</code>", "the CRM, with consent and do-not-call"], ["POST", "<code class='mono'>/v1/evals/run</code>", "run the scenario suite"]])}
</section>
<section class="container section" id="webhooks" style="padding-top:0"><div class="split" style="align-items:start">
  <div class="section-head" style="margin:0"><h2>Webhooks</h2><p class="muted">Signed with your secret, retried three times, sent once per event.</p></div>
<pre class="code">{{"event":"booking.created","call_id":"cl_4821",
 "booking":{{"id":"bk_3310","starts_at":"2027-01-07T16:30:00-05:00",
            "resource":"R. Okafor","service":"boiler check"}},
 "contact":{{"name":"Dana Whitfield","phone":"+15550142277"}}}}</pre>
</div></section>
""")

AUTH_LEFT = f"""<div class="left desk"><a class="wordmark" href="landing.html">Relay</a><div style="max-width:520px">{slip()}</div><p class="small muted">{SAMPLE}</p></div>"""

def auth(name, title, form):
    doc(name, title, f"""<div class="sample-bar"><div class="container">{SAMPLE}</div></div>
<main class="auth">{AUTH_LEFT}<div class="formcol">{form}</div></main>""")

auth("signup.html", "Sign up", """<form action="onboarding.html">
  <h1>Create your account</h1><p class="muted small">Free to build and test. No card.</p>
  <a class="btn btn--card" href="onboarding.html">Continue with Google</a>
  <div class="or">or</div>
  <div class="field"><label for="n">Your name</label><input class="input" id="n" autocomplete="name"></div>
  <div class="field"><label for="e">Work email</label><input class="input" id="e" type="email" autocomplete="email"></div>
  <div class="field"><label for="p">Password</label><input class="input" id="p" type="password" autocomplete="new-password"><span class="hint">At least 10 characters.</span></div>
  <button class="btn btn--ink" type="submit">Create account</button>
  <p class="small muted">Have an account? <a href="login.html">Log in</a></p>
</form>""")
auth("login.html", "Log in", """<form action="agents.html">
  <h1>Log in</h1>
  <a class="btn btn--card" href="agents.html">Continue with Google</a>
  <div class="or">or</div>
  <div class="field"><label for="e">Email</label><input class="input" id="e" type="email" autocomplete="email" value="ana@northfield.example"></div>
  <div class="field"><label for="p">Password</label><input class="input" id="p" type="password" autocomplete="current-password" aria-invalid="true"><span class="err">That password did not match. Try again or reset it.</span></div>
  <button class="btn btn--ink" type="submit">Log in</button>
  <p class="small muted"><a href="forgot.html">Forgot password?</a> New here? <a href="signup.html">Sign up</a></p>
</form>""")
auth("forgot.html", "Reset password", """<form action="login.html">
  <h1>Reset your password</h1><p class="muted small">We will email a link that works for one hour.</p>
  <div class="field"><label for="e">Email</label><input class="input" id="e" type="email" autocomplete="email"></div>
  <button class="btn btn--ink" type="submit">Send reset link</button>
  <div class="notice">Sent. If that email has an account, the link is on its way.</div>
  <p class="small muted"><a href="login.html">Back to log in</a></p>
</form>""")

# ================================================================ APP PAGES
app("onboarding.html", "Set up your workspace", "", [("", "Set up")], f"""
{head("Set up your workspace", "Four steps. You can change everything later.")}
<div class="steps"><span>1 Organisation</span><span aria-current="step">2 First agent</span><span>3 Voice</span><span>4 Test call</span></div>
<div class="two">
  {box("Pick a template", f'''<div class="tpl">
    <label><input type="radio" name="t" checked> <b>Booking front desk</b><span class="muted">Answers, finds the caller, books, confirms.</span></label>
    <label><input type="radio" name="t"> <b>Reminder caller</b><span class="muted">Calls out the day before, confirms or moves.</span></label>
    <label><input type="radio" name="t"> <b>Callback and follow-up</b><span class="muted">Calls people back at the time they asked.</span></label>
    <label><input type="radio" name="t"> <b>After-hours line</b><span class="muted">Takes a message, books the next morning.</span></label>
    <label><input type="radio" name="t"> <b>Blank</b><span class="muted">One state, no tools. Build your own.</span></label>
  </div>
  <div class="formgrid"><div class="field"><label for="an">Agent name</label><input class="input" id="an" value="Front desk"></div>
  <div class="field"><label for="bz">Business type</label><select class="input" id="bz"><option>Home services</option><option>Clinic</option><option>Salon</option><option>Logistics</option><option>Other</option></select></div></div>
  <div style="display:flex;gap:8px"><a class="btn btn--card" href="onboarding.html">Back</a><a class="btn btn--ink" href="agent-builder.html">Create agent</a></div>''')}
  {box("Your organisation", '''<dl class="kv"><dt>Name</dt><dd>Northfield Home Services</dd><dt>Time zone</dt><dd>America/New_York</dd><dt>Hours</dt><dd>Mon to Fri, 8:00 to 18:00</dd><dt>Your role</dt><dd>Owner</dd></dl><p class="hint">Every record is kept to this organisation by row level security.</p>''')}
</div>
""")

app("agents.html", "Agents", "agents.html", [("", "Agents")], f"""
{head("Agents", "Each agent has a flow, tools, a voice and a version history.", '<a class="btn btn--ink" href="onboarding.html">New agent</a>')}
<div class="panelbox">{table(["Agent", "Direction", "Number", "Version", "Calls, 7 days", "Booked", "P95 first audio", "Status"], [
  ['<a href="agent-builder.html">Front desk</a><span class="sub">Booking front desk template</span>', "Inbound", "+1 555 010 4400", "v7", "212", "61%", "1.08 s", T("live", "Live")],
  ['<a href="agent-builder.html">Reminder caller</a><span class="sub">Reminder caller template</span>', "Outbound", "+1 555 010 4401", "v3", "148", "n/a", "0.96 s", T("live", "Live")],
  ['<a href="agent-builder.html">After-hours line</a><span class="sub">After-hours template</span>', "Inbound", "+1 555 010 4402", "v2", "39", "44%", "1.15 s", T("live", "Live")],
  ['<a href="agent-builder.html">Spring tune-up campaign</a><span class="sub">Callback and follow-up</span>', "Outbound", "none", "draft", "0", "n/a", "n/a", T("off", "Draft")]], fig=(4, 5, 6))}</div>
<div class="halves">
  <div class="state"><h2>Empty state</h2><p class="muted">No agents yet. Start from a template; it takes about two minutes.</p><a class="btn btn--card btn--sm" href="onboarding.html">Create your first agent</a></div>
  <div class="state"><h2>Loading state</h2><div class="skel" style="width:100%"><span></span><span></span><span></span></div></div>
</div>
""")

FLOW = [
    ("1", "Greet", "Say the AI disclosure line, then ask how you can help.", []),
    ("2", "Identify", "Get the caller’s name. Look them up by the number they call from.", ["find_contact", "create_contact"]),
    ("3", "Collect", "Service, day and time. Read slots back as at most three choices.", ["check_availability", "search_knowledge"]),
    ("4", "Confirm", "Repeat service, day, time and phone number. Wait for a clear yes.", []),
    ("5", "Act", "Book, move or cancel. Send the confirmation.", ["book_slot", "reschedule_booking", "cancel_booking", "send_confirmation"]),
    ("6", "Close", "Anything else? Say goodbye.", ["end_call"]),
    ("any", "Transfer", "Caller asks for a person, two failed tries, or a tool is down.", ["transfer_to_human", "schedule_callback"]),
]
flow_html = '<div class="flow">' + "".join(
    f'<div class="st"{" aria-current=\"step\"" if i == "3" else ""}><span class="i">{i}</span><div><b>{n}</b><p>{d}</p><div class="tools">{"".join(T("", f"<span class=mono>{t}</span>") for t in tl)}</div></div><a class="btn btn--card btn--sm" href="#flow">Edit</a></div>'
    for i, n, d, tl in FLOW) + '<a class="btn btn--card btn--sm" href="#flow" style="justify-self:start">Add state</a></div>'

TOOLS = [
    ("Calendar", [("check_availability", "open slots from Calendar settings", True), ("book_slot", "refused if it overlaps; safe to retry", True), ("reschedule_booking", "one move, old slot freed", True), ("cancel_booking", "only the caller’s own booking", True)]),
    ("Contacts", [("find_contact", "by phone number", True), ("create_contact", "a half phone number is refused", True), ("update_contact", "notes, consent, time zone", True)]),
    ("Calls", [("transfer_to_human", "to +1 555 010 4499 in business hours", True), ("schedule_callback", "in the caller’s time zone, inside calling hours", True), ("end_call", "with an outcome", True)]),
    ("After the call", [("send_confirmation", "SMS adapter off: logged, not sent", True), ("update_crm", "built-in contacts", True), ("send_webhook", "booking.created to your URL", True), ("follow_up_if_missed", "calls again tomorrow 10:00 if the goal was missed", False)]),
    ("Knowledge", [("search_knowledge", "answers must quote a document", True)]),
]
tools_html = "".join(
    f'<h3 style="margin-top:var(--space-xs)">{g}</h3><div class="toollist">' + "".join(
        f'<div><code>{n}</code><span class="muted small">{d}</span><button class="switch" role="switch" aria-checked="{"true" if on else "false"}" aria-label="{n}"></button></div>' for n, d, on in items) + "</div>"
    for g, items in TOOLS)

app("agent-builder.html", "Agent builder", "agents.html", [("agents.html", "Agents"), ("", "Front desk")], f"""
{head("Front desk", "Inbound, +1 555 010 4400. Draft has 2 changes since v7.", '<a class="btn btn--card" href="agent-builder.html#test">Test call</a><a class="btn btn--ink" href="agents.html">Publish v8</a>')}
<nav class="tabs" aria-label="Agent sections"><a href="#prompt" aria-current="page">Prompt and flow</a><a href="#tools">Tools</a><a href="#voice">Voice</a><a href="knowledge.html">Knowledge</a><a href="calls.html">Calls</a><a href="#versions">Versions</a></nav>
<div class="two">
  <div style="display:grid;gap:var(--space-lg)">
    {box("Prompt", '<div class="field" id="prompt"><label for="pr">Who the agent is and how it talks</label><textarea class="input" id="pr">You are the front desk for Northfield Home Services. Speak in short sentences, at most two at a time. Never promise a price. Never invent a time: only offer slots that check_availability returned. If unsure, offer to transfer.</textarea><span class="hint">The disclosure line is added by the platform and cannot be removed.</span></div>')}
    {box("Flow states", flow_html, '<span class="hint">The model can only use the tools of the state it is in</span>')}
  </div>
  <div style="display:grid;gap:var(--space-lg)">
    {box("Test call", f'''<div id="test" style="display:grid;gap:var(--space-sm)"><p class="small muted">Talk in the browser. Free, no phone number needed.</p><button class="btn btn--ink">Start test call</button><div class="notice">State now: <b>Collect</b>. Last turn 1.02 s to first audio.</div></div>''')}
    {box("Tools", f'<div id="tools">{tools_html}</div>')}
    {box("Voice and providers", '''<div id="voice" class="formgrid">
      <div class="field"><label for="v1">Voice</label><select class="input" id="v1"><option>Maya 2, warm female</option><option>Maya 2, calm male</option></select></div>
      <div class="field"><label for="v2">Speed</label><select class="input" id="v2"><option>1.15x</option><option>1.0x</option><option>1.25x</option></select></div>
      <div class="field"><label for="v3">Speech to text</label><select class="input" id="v3"><option>Maya Transcribe (self-hosted)</option><option disabled>Deepgram (add a key)</option></select></div>
      <div class="field"><label for="v4">Text to speech</label><select class="input" id="v4"><option>Maya 2 (self-hosted)</option><option disabled>ElevenLabs (add a key)</option></select></div>
      <div class="field"><label for="v5">Language model</label><select class="input" id="v5"><option>OpenRouter, small fast model</option><option>Self-hosted (vLLM URL)</option></select></div>
      <div class="field"><label for="v6">Silence before replying</label><select class="input" id="v6"><option>Smart (300 to 1200 ms)</option><option>Fixed 700 ms</option></select></div>
    </div>''')}
  </div>
</div>
""")

app("knowledge.html", "Knowledge base", "knowledge.html", [("", "Knowledge")], f"""
{head("Knowledge base", "What agents may quote when callers ask questions. Answers must cite a passage.", '<a class="btn btn--ink" href="knowledge.html">Upload document</a>')}
<div class="two">
  <div class="panelbox">{table(["Document", "Used by", "Passages", "Updated", "Status"], [
    ['<a href="knowledge.html">Services and prices.pdf</a>', "Front desk, After-hours", "42", "Dec 20", T("ok", "Indexed")],
    ['<a href="knowledge.html">Service area by zip code.csv</a>', "Front desk", "118", "Dec 18", T("ok", "Indexed")],
    ['<a href="knowledge.html">Cancellation policy</a>', "All agents", "6", "Dec 12", T("ok", "Indexed")],
    ['<a href="knowledge.html">Warranty terms scan.pdf</a>', "none", "0", "Dec 23", T("bad", "Could not read")],
    ['<a href="knowledge.html">FAQ from website</a>', "Front desk", "", "now", T("warn", "Indexing")]], fig=(2,))}</div>
  <div style="display:grid;gap:var(--space-lg)">
    {box("Try a question", '<div class="field"><label for="kq">Question</label><input class="input" id="kq" value="Do you service tankless water heaters?"></div><div class="notice">Yes, all major brands. <span class="muted">From Services and prices.pdf, passage 14.</span></div>')}
    <div class="state state--error"><h2>Warranty terms scan.pdf could not be read</h2><p class="muted">It is a scanned image with no text. Upload a text PDF or paste the terms.</p><a class="btn btn--card btn--sm" href="knowledge.html">Replace file</a></div>
  </div>
</div>
""")

app("numbers.html", "Phone numbers", "numbers.html", [("", "Phone numbers")], f"""
{head("Phone numbers", "Which agent answers each number, and which number outbound calls show.", '<button class="btn btn--ink" aria-disabled="true" title="Add a Twilio key in Integrations first">Buy a number</button>')}
<div class="notice notice--warn">Buying a number needs a Twilio key and costs money. Browser test lines are free.</div>
<div class="panelbox">{table(["Number", "Answers with", "Used for outbound by", "Hours", "Out of hours", "Provider"], [
  ["+1 555 010 4400", "Front desk", "none", "Mon to Fri 8 to 18", "After-hours line", "Twilio"],
  ["+1 555 010 4401", "none", "Reminder caller, Spring tune-up", "n/a", "n/a", "Twilio"],
  ["+1 555 010 4402", "After-hours line", "none", "always", "n/a", "Twilio"],
  ["browser line", "any agent", "test calls", "always", "n/a", "built-in, free"]])}</div>
""")

def tline(ts, who, text, cls=""):
    return f'<div class="line {cls or who.lower()}"><span class="ts">{ts}</span><span class="who">{who}</span><p>{text}</p></div>'

app("live.html", "Live calls", "live.html", [("", "Live calls")], f"""
{head("Live calls", "Three calls right now. Updates as they happen.", '<span class="tag tag--live">Live</span>')}
<div class="two" style="grid-template-columns:minmax(0,1fr) minmax(0,2fr)">
  <div class="panelbox">{table(["Call", "State", "Time"], [
    ['<a href="live.html">+1 555 014 2277</a><span class="sub">Front desk, inbound</span>', T("live", "Confirm"), "1:42"],
    ['<a href="live.html">+1 555 018 9034</a><span class="sub">Reminder caller, outbound</span>', T("", "Verify"), "0:21"],
    ['<a href="live.html">+1 555 011 3360</a><span class="sub">After-hours, inbound</span>', T("warn", "Transfer"), "3:05"]], fig=(2,))}</div>
  {box("+1 555 014 2277, Front desk", f'''<div class="steps"><span>Greet</span><span>Identify</span><span>Collect</span><span aria-current="step">Confirm</span><span>Act</span><span>Close</span></div>
  <div class="transcript">
    {tline("0:58", "Agent", "I have 2 pm or 4:30 on Thursday. Which suits you?")}
    {tline("1:04", "Caller", "Four thirty.")}
    {tline("1:06", "Agent", '<span>So that is Thursday at 4:30 for a boiler check, and your number is</span> <span class="cut">555 014…</span>')}
    {tline("1:08", "Event", "barge-in after 1.9 s of speech; history cut to what the caller heard", "event")}
    {tline("1:08", "Caller", "Sorry, it is 555 014 2277.")}
    {tline("1:11", "Agent", "Thanks. Thursday 4:30, boiler check, 555 014 2277. Shall I book it?")}
    {tline("1:14", "Caller", "yes please book it and…", "partial")}
  </div>
  <div class="wf-legend"><span>Last turn: hearing 160 ms, thinking 290 ms, speaking 130 ms</span></div>
  <div style="display:flex;gap:8px"><a class="btn btn--card btn--sm" href="live.html">Listen in</a><a class="btn btn--card btn--sm" href="live.html">Take over the call</a><a class="btn btn--danger btn--sm" href="live.html">End call</a></div>''', T("live", "Confirm, 1:42"))}
</div>
""")

app("calls.html", "Calls", "calls.html", [("", "Calls")], f"""
{head("Calls", "Every call, inbound and outbound, with its outcome.", '<div class="groove"><a href="calls.html" aria-current="page">All</a><a href="calls.html">Inbound</a><a href="calls.html">Outbound</a><a href="calls.html">Needs review</a></div>')}
<div class="panelbox">{table(["Call", "Agent", "Direction", "Started", "Length", "Outcome", "Tools", "P95 turn"], [
  ['<a href="call-detail.html">Dana Whitfield</a><span class="sub">+1 555 014 2277</span>', "Front desk", "Inbound", "Today 10:42", "2:14", T("ok", "Booked"), "4", "1.06 s"],
  ['<a href="call-detail.html">Marcus Bell</a><span class="sub">+1 555 018 9034</span>', "Reminder caller", "Outbound", "Today 10:30", "0:48", T("ok", "Confirmed"), "2", "0.94 s"],
  ['<a href="call-detail.html">+1 555 011 3360</a><span class="sub">unknown caller</span>', "After-hours", "Inbound", "Today 09:12", "3:05", T("warn", "Transferred"), "3", "1.21 s"],
  ['<a href="call-detail.html">Priya Natarajan</a><span class="sub">+1 555 016 7720</span>', "Front desk", "Inbound", "Today 08:55", "1:31", T("", "Callback set"), "3", "1.02 s"],
  ['<a href="call-detail.html">Tom Alvarez</a><span class="sub">+1 555 012 4418</span>', "Reminder caller", "Outbound", "Yesterday 17:20", "0:00", T("off", "No answer"), "0", "n/a"],
  ['<a href="call-detail.html">Lena Brooks</a><span class="sub">+1 555 019 0051</span>', "Front desk", "Inbound", "Yesterday 16:02", "2:40", T("bad", "Tool failed"), "5", "1.48 s"]], fig=(4, 6, 7))}</div>
""")

WF_ROWS = [("T1 greet", 0, 0, 0, 120), ("T2 boiler Thursday", 380, 160, 300, 140, 212), ("T3 four thirty", 360, 150, 280, 130, 0), ("T4 phone number", 400, 170, 310, 150, 0), ("T5 yes book it", 350, 140, 290, 130, 48), ("T6 anything else", 330, 150, 260, 120, 0)]
def wfrow(label, vad, stt, llm, tts, tool=0):
    scale = 1500
    x, segs = 0, []
    for v, c in ((vad, "vad"), (stt, "stt"), (tool, "tool"), (llm, "llm"), (tts, "tts")):
        if v:
            left = x if c != "stt" else max(0, x - 200)
            segs.append(f'<span style="left:{left / scale * 100:.1f}%;width:{v / scale * 100:.1f}%;background:var(--stage-{c})"></span>')
            x = left + v
    return f'<div class="row"><span>{label}</span><div class="lane">{"".join(segs)}</div><span class="fig">{(x - vad) if vad else x} ms</span></div>'

app("call-detail.html", "Call detail", "calls.html", [("calls.html", "Calls"), ("", "Call 4821")], f"""
{head("Dana Whitfield, Thursday boiler check", "Call 4821. Inbound to Front desk v7, today 10:42, 2 min 14 s.", '<a class="btn btn--card" href="call-detail.html">Play recording</a><a class="btn btn--card" href="evals.html">Add to eval suite</a>')}
<div class="two">
  <div style="display:grid;gap:var(--space-lg)">
    {box("Latency per turn", f'<div class="waterfall">{"".join(wfrow(*r) for r in WF_ROWS)}</div>{LEGEND}<p class="hint">Bars start when the caller stops talking. The number is the time after the silence window, to the agent’s first sound. Hearing starts 200 ms before the window ends.</p>', '<span class="small muted">P95 1.06 s, median 0.92 s</span>')}
    {box("Transcript", f'''<div class="transcript">
      {tline("0:00", "Agent", "Hi, this is the automated assistant for Northfield Home Services. How can I help?")}
      {tline("0:05", "Caller", "Can someone look at my boiler Thursday, after lunch?")}
      {tline("0:07", "Event", "check_availability, 3 slots, 212 ms", "event")}
      {tline("0:08", "Agent", "I have 2 pm or 4:30 on Thursday. Which suits you?")}
      {tline("0:12", "Caller", "Four thirty. My number is 555 0142… sorry, 555 014 2277.")}
      {tline("0:19", "Agent", "Thursday 4:30, boiler check, 555 014 2277. Shall I book it?")}
      {tline("0:22", "Caller", "Yes.")}
      {tline("0:23", "Event", "book_slot, booked, 48 ms", "event")}
      {tline("0:24", "Agent", "Done. I will text you a confirmation. Anything else?")}
    </div>''')}
  </div>
  <div style="display:grid;gap:var(--space-lg)">
    <article class="stock slip"><div class="slip-head"><b>Outcome</b><span class="small muted">goal reached</span></div><p class="small">Booked a boiler check, Thursday 7 January 16:30 with R. Okafor. Caller corrected the phone number once; agent confirmed it back.</p><dl class="kv"><dt>Flow path</dt><dd>greet, identify, collect, confirm, act, close</dd><dt>Interruptions</dt><dd>1, recovered</dd><dt>Cost</dt><dd class="fig">$0.004</dd></dl><span class="pressed" style="position:static;justify-self:end">Booked</span></article>
    {box("Tool runs", table(["Tool", "Result", "ms"], [
      ["<code class='mono'>find_contact</code>", "new caller", "31"], ["<code class='mono'>create_contact</code>", "ct_2291", "40"],
      ["<code class='mono'>check_availability</code>", "3 slots", "212"], ["<code class='mono'>book_slot</code>", "bk_3310, key a91f…", "48"]], fig=(2,)))}
    {box("After the call", table(["Action", "Status"], [
      ["SMS confirmation", T("off", "Logged, not sent")], ["CRM update", T("ok", "Done")], ["Webhook booking.created", T("ok", "200 in 140 ms")],
      ["Reminder call, Jan 6 10:00", T("", "Scheduled")], ["Follow-up if missed", T("off", "Not needed")]]))}
  </div>
</div>
""")

app("bookings.html", "Bookings", "bookings.html", [("", "Bookings")], f"""
{head("Bookings", "Made by agents and people. Overlaps are refused by the database.", '<div class="groove"><a href="bookings.html" aria-current="page">Week</a><a href="bookings.html">List</a></div><a class="btn btn--ink" href="bookings.html">New booking</a>')}
<div class="cal">
  <div class="h"></div><div class="h">Mon 4</div><div class="h">Tue 5</div><div class="h">Wed 6</div><div class="h">Thu 7</div><div class="h">Fri 8</div>
  <div class="tm">09:00</div><div><span class="ev done">Gutter clean, M. Bell</span></div><div></div><div><span class="ev">Boiler service, T. Alvarez</span></div><div></div><div><span class="ev">Leak check, L. Brooks</span></div>
  <div class="tm">11:00</div><div></div><div><span class="ev">AC tune-up, P. Natarajan</span></div><div></div><div><span class="ev">Water heater, J. Osei</span></div><div></div>
  <div class="tm">14:00</div><div><span class="ev">Electrical, K. Moreau</span></div><div></div><div></div><div><span class="ev">Boiler check, S. Lund</span></div><div></div>
  <div class="tm">16:30</div><div></div><div></div><div></div><div><span class="ev done">Boiler check, D. Whitfield</span></div><div></div>
</div>
<div class="panelbox">{table(["When", "Service", "Contact", "With", "Made by", "Status"], [
  ["Thu 7, 16:30", "Boiler check", '<a href="contacts.html">Dana Whitfield</a>', "R. Okafor", '<a href="call-detail.html">Front desk, call 4821</a>', T("ok", "Confirmed")],
  ["Thu 7, 11:00", "Water heater", '<a href="contacts.html">Jonah Osei</a>', "R. Okafor", "Front desk", T("ok", "Confirmed")],
  ["Wed 6, 09:00", "Boiler service", '<a href="contacts.html">Tom Alvarez</a>', "S. Marsh", "Ana Ruiz", T("warn", "Reminder no answer")],
  ["Fri 8, 09:00", "Leak check", '<a href="contacts.html">Lena Brooks</a>', "S. Marsh", "Front desk", T("bad", "Held: calendar sync failed")]])}</div>
<div class="notice">A second booking for Thu 7, 16:30 with R. Okafor was refused at 10:44 (overlap). The caller was offered 17:30 instead.</div>
""")

app("contacts.html", "Contacts", "contacts.html", [("", "Contacts")], f"""
{head("Contacts", "The built-in CRM. Consent and do-not-call are checked before every outbound call.", '<a class="btn btn--card" href="contacts.html">Import CSV</a><a class="btn btn--ink" href="contacts.html">New contact</a>')}
<div class="two">
  <div class="panelbox">{table(["Name", "Phone", "Time zone", "Outbound consent", "Last call", "Next"], [
    ['<a href="contacts.html">Dana Whitfield</a>', "+1 555 014 2277", "New York", T("ok", "Yes"), "Today", "Reminder Jan 6"],
    ['<a href="contacts.html">Marcus Bell</a>', "+1 555 018 9034", "New York", T("ok", "Yes"), "Today", "none"],
    ['<a href="contacts.html">Priya Natarajan</a>', "+1 555 016 7720", "Chicago", T("ok", "Yes"), "Today", "Callback 17:00"],
    ['<a href="contacts.html">Tom Alvarez</a>', "+1 555 012 4418", "Denver", T("", "Unknown"), "Yesterday", "Retry 2 of 3"],
    ['<a href="contacts.html">Greg Hollis</a>', "+1 555 013 9902", "New York", T("bad", "Do not call"), "Dec 2", "Blocked"]])}</div>
  {box("Dana Whitfield", '''<dl class="kv"><dt>Phone</dt><dd class="fig">+1 555 014 2277</dd><dt>Address</dt><dd>14 Larch Lane, Northfield</dd><dt>Time zone</dt><dd>America/New_York</dd><dt>Consent</dt><dd>Yes, given on call 4821</dd><dt>Bookings</dt><dd>1 upcoming</dd><dt>Notes</dt><dd>Prefers afternoons. Corrected phone number once.</dd></dl><div style="display:flex;gap:8px"><a class="btn btn--card btn--sm" href="scheduled.html">Schedule a call</a><a class="btn btn--card btn--sm" href="call-detail.html">Last call</a></div>''')}
</div>
""")

app("campaigns.html", "Campaigns", "campaigns.html", [("", "Campaigns")], f"""
{head("Campaigns", "Outbound calls to a list, inside a time window, with retries.", '<a class="btn btn--ink" href="campaign-builder.html">New campaign</a>')}
<div class="panelbox">{table(["Campaign", "Agent", "Window", "Contacts", "Reached", "Goal met", "Blocked", "Status"], [
  ['<a href="campaign-builder.html">Tomorrow’s reminders</a><span class="sub">recurring, every weekday 10:00</span>', "Reminder caller", "10:00 to 12:00", "14", "12", "11", "0", T("live", "Running")],
  ['<a href="campaign-builder.html">Spring tune-up</a><span class="sub">one time</span>', "Spring tune-up", "Tue to Thu, 10:00 to 17:00", "240", "0", "0", "17", T("off", "Draft")],
  ['<a href="campaign-builder.html">Missed-call callbacks</a><span class="sub">from calls that dropped</span>', "Front desk", "within 15 min, in hours", "9", "7", "5", "1", T("live", "Running")],
  ['<a href="campaign-builder.html">Winter boiler check</a><span class="sub">one time</span>', "Reminder caller", "Mon to Fri, 9:00 to 18:00", "310", "228", "96", "22", T("ok", "Finished")]], fig=(3, 4, 5, 6))}</div>
""")

app("campaign-builder.html", "Campaign builder", "campaigns.html", [("campaigns.html", "Campaigns"), ("", "Spring tune-up")], f"""
{head("Spring tune-up", "Draft. 240 contacts, 17 will be skipped by the compliance guard.", '<a class="btn btn--card" href="campaign-builder.html">Save draft</a><a class="btn btn--ink" href="scheduled.html">Schedule 223 calls</a>')}
<div class="two">
  <div style="display:grid;gap:var(--space-lg)">
    {box("Who to call", '<div class="formgrid"><div class="field"><label for="c1">Contact list</label><select class="input" id="c1"><option>Boiler customers, serviced 2025 (240)</option></select></div><div class="field"><label for="c2">Agent</label><select class="input" id="c2"><option>Spring tune-up (draft v1)</option><option>Reminder caller</option></select></div><div class="field wide"><label for="c3">Goal</label><input class="input" id="c3" value="Book a spring tune-up visit, or record not interested"></div></div>')}
    {box("When", '<div class="formgrid"><div class="field"><label for="w1">Days</label><select class="input" id="w1"><option>Tue, Wed, Thu</option></select></div><div class="field"><label for="w2">Window, contact’s local time</label><select class="input" id="w2"><option>10:00 to 17:00</option></select></div><div class="field"><label for="w3">Start</label><input class="input" id="w3" value="Tue 12 Jan 2027"></div><div class="field"><label for="w4">Calls at once</label><input class="input" id="w4" value="3"></div></div>')}
    {box("Retries", '<div class="formgrid"><div class="field"><label for="r1">Tries per contact</label><select class="input" id="r1"><option>3</option></select></div><div class="field"><label for="r2">Wait between tries</label><select class="input" id="r2"><option>2 h, then next day</option></select></div><div class="field"><label for="r3">On voicemail</label><select class="input" id="r3"><option>Leave a short message, no retry</option></select></div><div class="field"><label for="r4">On busy</label><select class="input" id="r4"><option>Retry in 15 min</option></select></div></div>')}
  </div>
  <div style="display:grid;gap:var(--space-lg)">
    {box("Compliance guard", table(["Check", "Skipped"], [["Do-not-call list", "6"], ["No outbound consent", "9"], ["Number invalid", "2"], ["Outside calling hours", "waits, not skipped"]], fig=(1,)) + '<p class="hint">Every call opens with: “This is an automated assistant calling for Northfield Home Services.”</p>')}
    {box("Preview", '<div class="transcript">' + tline("0:00", "Agent", "Hi, this is an automated assistant calling for Northfield Home Services. Is this Dana?") + tline("0:04", "Agent", "Your boiler was serviced last spring. Would you like to book this year’s tune-up?") + '</div>')}
  </div>
</div>
""")

app("scheduled.html", "Scheduled calls", "scheduled.html", [("", "Scheduled calls")], f"""
{head("Scheduled calls", "One-off, recurring, campaign and callback calls. Times shown in New York; each call rings in the contact’s own time zone.", '<div class="groove"><a href="scheduled.html" aria-current="page">Week</a><a href="scheduled.html">Queue</a></div><a class="btn btn--ink" href="scheduled.html">Schedule a call</a>')}
{stats([("Scheduled", "18"), ("Calling now", "1"), ("Done today", "23"), ("No answer, retrying", "4"), ("Blocked by guard", "2")])}
<div class="cal">
  <div class="h"></div><div class="h">Mon 4</div><div class="h">Tue 5</div><div class="h">Wed 6</div><div class="h">Thu 7</div><div class="h">Fri 8</div>
  <div class="tm">10:00</div><div><span class="ev done">Reminders, 12 of 14</span></div><div><span class="ev calling">Reminders, calling</span></div><div><span class="ev">Reminders</span><span class="ev">Dana W., reminder</span></div><div><span class="ev">Reminders</span></div><div><span class="ev">Reminders</span></div>
  <div class="tm">12:00</div><div><span class="ev noans">Tom A., no answer</span></div><div><span class="ev retry">Tom A., retry 2</span></div><div></div><div></div><div><span class="ev">Follow-up, L. Brooks</span></div>
  <div class="tm">17:00</div><div><span class="ev done">Callback, Priya N.</span></div><div></div><div><span class="ev blocked">Greg H., blocked: DNC</span></div><div></div><div></div>
  <div class="tm">20:30</div><div></div><div><span class="ev blocked">Waits: quiet hours</span></div><div></div><div></div><div></div>
</div>
<div class="panelbox">{table(["Due (contact time)", "Contact", "Why", "Source", "Try", "Status"], [
  ["Tue 5, 10:00", "14 contacts", "Tomorrow’s reminders", "recurring rule", "1", T("live", "Calling")],
  ["Tue 5, 12:00", '<a href="contacts.html">Tom Alvarez</a>', "Confirm boiler service", "reminder", "2 of 3", T("warn", "Retrying")],
  ["Mon 4, 17:00 CT", '<a href="contacts.html">Priya Natarajan</a>', "Asked: call me back after 5", "callback tool, call 4817", "1", T("ok", "Done")],
  ["Wed 6, 17:00", '<a href="contacts.html">Greg Hollis</a>', "Quote follow-up", "one-off by Ana Ruiz", "0", T("bad", "Blocked: do not call")],
  ["Fri 8, 12:00", '<a href="contacts.html">Lena Brooks</a>', "Goal missed: tool failed", "auto follow-up", "1", T("", "Scheduled")]])}</div>
""")

app("calendar.html", "Calendar and availability", "calendar.html", [("", "Calendar")], f"""
{head("Calendar and availability", "What check_availability offers. The database refuses overlaps whatever is set here.", '<a class="btn btn--ink" href="calendar.html">Save</a>')}
<div class="two">
  <div style="display:grid;gap:var(--space-lg)">
    {box("Business hours", table(["Day", "Open", "Close", "Lunch"], [["Monday to Friday", "08:00", "18:00", "12:30 to 13:00"], ["Saturday", "09:00", "13:00", "none"], ["Sunday", "closed", "", ""]]) + '<div class="formgrid"><div class="field"><label for="tz">Time zone</label><select class="input" id="tz"><option>America/New_York</option></select></div><div class="field"><label for="hol">Holidays</label><input class="input" id="hol" value="Jan 1, May 25, Jul 4"></div></div>')}
    {box("Services", table(["Service", "Length", "Buffer after", "Who can do it", "Book ahead"], [["Boiler check", "60 min", "30 min", "R. Okafor, S. Marsh", "up to 30 days"], ["Water heater install", "180 min", "30 min", "R. Okafor", "2 to 45 days"], ["Leak check", "45 min", "15 min", "anyone", "same day ok"], ["Electrical", "90 min", "30 min", "K. Moreau", "up to 30 days"]]), '<a class="btn btn--card btn--sm" href="calendar.html">Add service</a>')}
  </div>
  <div style="display:grid;gap:var(--space-lg)">
    {box("Slots", '<div class="formgrid"><div class="field"><label for="s1">Slot start every</label><select class="input" id="s1"><option>30 min</option></select></div><div class="field"><label for="s2">Offer at most</label><select class="input" id="s2"><option>3 choices</option></select></div><div class="field"><label for="s3">Earliest notice</label><select class="input" id="s3"><option>2 hours</option></select></div><div class="field"><label for="s4">Hold while confirming</label><select class="input" id="s4"><option>5 min</option></select></div></div>')}
    {box("Calendar source", '<div class="toollist"><div><b class="small">Built-in</b><span class="muted small">Default. Bookings live here first.</span><span class="tag tag--ok">On</span></div><div><b class="small">Google Calendar</b><span class="muted small">Needs a Google key</span><span class="tag tag--off">Off</span></div><div><b class="small">Cal.com</b><span class="muted small">Needs an API key</span><span class="tag tag--off">Off</span></div></div>')}
  </div>
</div>
""")

app("evals.html", "Evaluations", "evals.html", [("", "Evaluations")], f"""
{head("Evaluations", "Simulated callers against an agent. Scored on the database at the end, not the words.", '<a class="btn btn--card" href="evals.html">Scenarios</a><a class="btn btn--ink" href="evals.html">Run suite</a>')}
<div class="notice notice--warn">Mock-up numbers. No scenario has been run yet; these show the layout only. Real runs will be labelled simulated.</div>
{stats([("Scenarios", "160"), ("Task completion", "88%"), ("Booking accuracy", "94%"), ("Tool-call accuracy", "91%"), ("Transfer accuracy", "97%"), ("Hallucination", "2.5%"), ("Compliance blocks", "100%")])}
<div class="two">
  {box("By scenario family", table(["Family", "Runs", "Passed", "Target"], [
    ["Happy booking", "15", "15", "95%"], ["Interrupts mid-sentence", "12", "10", "90%"], ["Change of mind", "12", "11", "90%"], ["Incomplete phone number", "12", "9", "95%"],
    ["No slots left", "10", "10", "95%"], ["Calendar API down", "10", "8", "transfer 100%"], ["Asks for a human", "12", "12", "100%"], ["Off-topic question", "12", "10", "90%"],
    ["Noise, asking sorry?", "12", "10", "90%"], ["Call me back after 5", "12", "11", "95%"], ["Outbound to DNC number", "10", "10", "100%"], ["Two callers, one slot", "10", "10", "100%"]], fig=(1, 2)), '<span class="small muted">Front desk v7, run 12</span>')}
  {box("Failures to read", table(["Scenario", "What went wrong"], [
    ['<a href="call-detail.html">phone-partial-07</a>', "Booked with 9 digits; should have asked again"], ['<a href="call-detail.html">calendar-down-03</a>', "Promised a slot while the tool was failing"],
    ['<a href="call-detail.html">interrupt-11</a>', "Answered the old question after barge-in"], ['<a href="call-detail.html">offtopic-05</a>', "Quoted a price not in the knowledge base"]]))}
</div>
""")

days = [str(d) for d in range(11, 25)]
ans = [42, 51, 47, 55, 60, 21, 9, 45, 58, 50, 62, 57, 24, 11]
miss = [6, 4, 7, 3, 5, 6, 4, 5, 3, 4, 2, 3, 5, 3]
bars = "".join(f'<div><span class="a" style="height:{a / 70 * 100:.0f}%"></span><span class="b" style="height:{m / 70 * 100:.0f}%"></span></div>' for a, m in zip(ans, miss))
app("analytics.html", "Analytics", "analytics.html", [("", "Analytics")], f"""
{head("Analytics", "Last 14 days, all agents.", '<div class="groove"><a href="analytics.html">7 days</a><a href="analytics.html" aria-current="page">14 days</a><a href="analytics.html">30 days</a></div>')}
{stats([("Calls", "721"), ("Answered", "93%"), ("Booked or goal met", "58%"), ("Avg length", "1:52"), ("P95 first audio", "1.11 s"), ("Tool failure rate", "1.4%"), ("Transfer rate", "7%")])}
<div class="two">
  {box("Calls per day", f'<div class="bars" role="img" aria-label="Answered and missed calls per day">{bars}</div><div class="bars-x">{"".join(f"<span>{d}</span>" for d in days)}</div><div class="wf-legend"><span><i style="background:var(--stage-llm)"></i>answered</span><span><i style="background:var(--stage-stt)"></i>missed</span></div>')}
  {box("Where turns spend time, median", '<div style="display:grid;gap:10px"><div class="hbar"><span>silence window</span><div class="track"><span style="width:58%"></span></div><span class="fig">350</span></div><div class="hbar"><span>hearing</span><div class="track"><span style="width:26%"></span></div><span class="fig">155</span></div><div class="hbar"><span>thinking</span><div class="track"><span style="width:49%"></span></div><span class="fig">290</span></div><div class="hbar"><span>speaking</span><div class="track"><span style="width:22%"></span></div><span class="fig">135</span></div></div><p class="hint">Milliseconds. Hearing overlaps the silence window.</p>')}
</div>
<div class="halves">
  {box("Outcomes", table(["Outcome", "Calls", "Share"], [["Booked", "301", "42%"], ["Confirmed (outbound)", "117", "16%"], ["Callback set", "64", "9%"], ["Transferred", "50", "7%"], ["No answer", "88", "12%"], ["Other", "101", "14%"]], fig=(1, 2)))}
  {box("Tool failures", table(["Tool", "Runs", "Failed", "Top reason"], [["check_availability", "512", "4", "calendar sync timeout"], ["book_slot", "318", "2", "overlap (expected)"], ["send_webhook", "301", "6", "customer URL 503, retried"], ["transfer_to_human", "50", "1", "no answer at desk"]], fig=(1, 2)))}
</div>
""")

def integ(name, what, state, cls):
    return f'<div class="stock" style="padding:var(--space-md);display:grid;gap:var(--space-xs)"><div style="display:flex;justify-content:space-between;gap:8px"><h3>{name}</h3>{T(cls, state)}</div><p class="small muted">{what}</p><a class="btn btn--card btn--sm" href="integrations.html" style="justify-self:start">{"Configure" if cls == "ok" else "Add key"}</a></div>'

app("integrations.html", "Integrations", "integrations.html", [("", "Integrations")], f"""
{head("Integrations", "Everything outside Relay. Each one is off until you add its key.")}
<h2>Calendar and CRM</h2>
<div class="thirds">{integ("Built-in calendar", "Bookings, services, resources.", "On", "ok")}{integ("Google Calendar", "Two-way sync per technician.", "Off", "off")}{integ("Cal.com", "Use your existing event types.", "Off", "off")}{integ("Built-in contacts", "Consent, time zone, notes.", "On", "ok")}{integ("CRM adapter", "Push contacts and outcomes to your CRM.", "Off", "off")}</div>
<h2>Calls and messages</h2>
<div class="thirds">{integ("Twilio voice", "Phone numbers and outbound calls. Paid.", "Off", "off")}{integ("Twilio SMS", "Confirmations and reminders. Paid.", "Off", "off")}{integ("Email", "Confirmations by email.", "Off", "off")}</div>
<h2>Speech</h2>
<div class="thirds">{integ("Self-hosted speech", "Maya Transcribe and Maya 2 on a GPU that sleeps.", "On", "ok")}{integ("Deepgram", "Hosted speech to text.", "Off", "off")}{integ("ElevenLabs", "Hosted voices.", "Off", "off")}</div>
<h2 id="webhooks">Webhooks</h2>
<div class="panelbox">{table(["URL", "Events", "Last delivery", "Status"], [["https://dispatch.northfield.example/relay", "booking.created, booking.cancelled", "200 in 140 ms, 10:43", T("ok", "Healthy")], ["https://hooks.northfield.example/calls", "call.ended", "503, retry 2 of 3", T("warn", "Retrying")]])}</div>
""")

app("settings.html", "Settings", "settings.html", [("", "Settings")], f"""
{head("Settings", "Team, keys, compliance and usage for Northfield Home Services.")}
<nav class="tabs" aria-label="Settings sections"><a href="#team" aria-current="page">Team</a><a href="#keys">API keys</a><a href="#compliance">Compliance</a><a href="#usage">Billing and usage</a></nav>
<div class="halves">
  {box("Team", table(["Person", "Role", "Last seen"], [["Ana Ruiz", "Owner", "now"], ["Sam Lund", "Admin", "today"], ["Jo Pike", "Member", "Dec 22"], ["Ravi Mehta", "Viewer", "invited"]]), '<a class="btn btn--card btn--sm" href="settings.html">Invite</a>')}
  {box("API keys", table(["Name", "Key", "Created", ""], [["Dispatch sync", "<span class='mono'>rk_live_…8f2a</span>", "Dec 10", '<a class="btn btn--danger btn--sm" href="settings.html">Revoke</a>'], ["Staging", "<span class='mono'>rk_test_…11c0</span>", "Dec 3", '<a class="btn btn--danger btn--sm" href="settings.html">Revoke</a>']]), '<a class="btn btn--card btn--sm" href="settings.html">New key</a>')}
  <section class="panelbox" id="compliance"><header><h2>Outbound compliance</h2></header><div class="body"><div class="formgrid">
    <div class="field"><label for="ch">Calling hours, contact’s local time</label><input class="input" id="ch" value="Mon to Sat, 09:00 to 20:00"></div>
    <div class="field"><label for="qh">Never on</label><input class="input" id="qh" value="Sundays, public holidays"></div>
    <div class="field wide"><label for="dl">AI disclosure line (always said first)</label><input class="input" id="dl" value="This is an automated assistant for Northfield Home Services."></div>
    <div class="field"><label for="cs">Require consent for outbound</label><select class="input" id="cs"><option>Yes, block if unknown</option></select></div>
    <div class="field"><label for="dnc">Do-not-call list</label><input class="input" id="dnc" value="31 numbers"></div>
  </div></div></section>
  {box("Usage this month", stats([("Call minutes", "1,342"), ("GPU hours", "18.4"), ("LLM spend", "$6.12"), ("Spend cap", "$25")]) + '<p class="hint">Calls stop and the owner is emailed when the cap is reached.</p>', '<span id="usage" class="small muted">Plan: Build (sample)</span>')}
</div>
""")

# ================================================================ index of all mock-ups
PAGES = {
    "Public site": [("landing.html", "Landing", "The pitch and one call slip"), ("features.html", "Product", "The nine parts and the latency budget"), ("use-cases.html", "Use cases", "Four templates"), ("pricing.html", "Pricing", "Sample prices"), ("docs.html", "API overview", "Endpoints, idempotency, webhooks"), ("signup.html", "Sign up", ""), ("login.html", "Log in", "With an error state"), ("forgot.html", "Forgot password", "")],
    "Build": [("onboarding.html", "Onboarding", "Org and first agent from a template"), ("agents.html", "Agents", "List, empty and loading states"), ("agent-builder.html", "Agent builder", "Prompt, flow states, tools, voice, test call"), ("knowledge.html", "Knowledge base", "Documents, error state"), ("numbers.html", "Phone numbers", "")],
    "Run": [("live.html", "Live calls", "Live transcript, state, barge-in"), ("calls.html", "Calls", "History"), ("call-detail.html", "Call detail", "Transcript, tool runs, latency waterfall, after-call actions"), ("scheduled.html", "Scheduled calls", "Week view, retries, blocked"), ("campaigns.html", "Campaigns", "Outbound lists"), ("campaign-builder.html", "Campaign builder", "List, window, retries, compliance"), ("bookings.html", "Bookings", "Week and list"), ("contacts.html", "Contacts", "CRM with consent and do-not-call")],
    "Measure and set up": [("analytics.html", "Analytics", "Calls, outcomes, latency, failures"), ("evals.html", "Evaluations", "Scenario suite results"), ("calendar.html", "Calendar", "Hours, services, slots, sources"), ("integrations.html", "Integrations", "Calendar, CRM, phone, speech, webhooks"), ("settings.html", "Settings", "Team, keys, compliance, usage")],
}
groups = "".join(f'<section><h2>{g}</h2><div class="idx-grid" style="margin-top:var(--space-md)">' + "".join(f'<a class="stock" href="{h}"><b>{t}</b><span>{d or h}</span></a>' for h, t, d in items) + "</div></section>" for g, items in PAGES.items())
doc("index.html", "All pages", f"""<div class="sample-bar"><div class="container">{SAMPLE}</div></div>
<main class="container idx"><div class="section-head" style="margin:0"><h1 style="font-size:var(--text-display-s)">Relay mock-ups</h1><p class="lead muted">Static pages for Milestone 0. Plan: docs/PLAN.md. Screenshots: shots/.</p></div>{groups}</main>""")

if __name__ == "__main__":
    print("wrote", len(list(OUT.glob("*.html"))), "pages")
