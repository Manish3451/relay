# Relay (working name)

**Problem:** businesses miss phone calls, and voice bots that do answer often take wrong actions nobody checks.
**What it does:** a platform where any business builds a phone agent that answers, books, looks up customers and
hands over to a person, with every action checked by the backend and every turn traced.
**Demo:** none yet. Milestone 0 is plan + mockups only.

## Where things are
- `SCOPE.md`: the one core loop and what "done" means.
- `docs/PLAN.md`: architecture, 8 modules, Earshot reuse, DB schema, API, auth model, build milestones.
- `design/mockups/index.html`: clickable mockups of every page (open it in a browser). All data in them is made up.
- `design/mockups/shots/`: PNG screenshots of each page.
- `LEARN.md`: concepts and resources for this milestone.

## Results
None yet. Every number in the docs is a target; every number in the mockups is sample data.

## Rebuild the mockups
`cd design/mockups && python3 build.py` (writes every page from shared parts). Screenshots were taken with the
headless Chromium that Playwright already cached on this Mac, at 1440 px wide.
Fonts: no web fonts are loaded; pages use General Sans / Geist Mono if installed, otherwise the system sans and mono.
