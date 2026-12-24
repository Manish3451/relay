"""Run the SIMULATED scenario suite from the terminal and print the metrics table.

    cd backend
    DATABASE_URL=postgresql+psycopg://relay:relay@localhost:55432/relay_test_eval \\
        uv run python -m eval.run                       # all 150 scenarios, offline rule brain (free)
    uv run python -m eval.run --family callback         # one family
    uv run python -m eval.run --failures                # also print each failing scenario's reasons

Use a database that holds nothing else: the scheduler families run the real scheduler tick, which works on every
org at the scenarios' fixed clock (4 January 2027). The run refuses the main `relay` database unless --any-db.

Writes eval/results/<UTC timestamp>.json. Exit code 1 if any double booking was found (that must never happen).
`--brain openrouter` is a PAID run: refused unless LLM_PROVIDER=openrouter, a key, and --allow-paid.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy.engine import make_url

from app.core.config import get_settings
from app.db.session import get_engine
from eval.harness import run_suite
from eval.metrics import family_table, table
from eval.scenarios import FAMILIES, all_scenarios

RESULTS = Path(__file__).parent / "results"


def _args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Relay SIMULATED scenario suite")
    p.add_argument("--family", action="append", choices=sorted(FAMILIES), help="only these families (repeatable)")
    p.add_argument("--brain", default="rules", choices=["rules", "openrouter"])
    p.add_argument("--allow-paid", action="store_true", help="needed for --brain openrouter (costs money)")
    p.add_argument("--failures", action="store_true", help="print every failing scenario with its reasons")
    p.add_argument("--seed", default="relay-eval", help="another seed = new combinations from the same templates")
    p.add_argument("--any-db", action="store_true", help="allow running against the main relay database")
    return p.parse_args()


async def _main(args: argparse.Namespace) -> int:
    settings = get_settings()
    if args.brain != "rules":
        if not (args.allow_paid and settings.llm_provider == "openrouter" and settings.llm_api_key):
            print("Refused: --brain openrouter is a paid run. It needs LLM_PROVIDER=openrouter, LLM_API_KEY and "
                  "--allow-paid (and the user's OK).", file=sys.stderr)
            return 2
        print("The LLM brain is not wired into the eval harness yet; nothing was run.", file=sys.stderr)
        return 2
    db = make_url(settings.database_url).database
    if db == "relay" and not args.any_db:
        print("Refused: DATABASE_URL points at the main 'relay' database. Use a database for evals only "
              "(e.g. relay_test_eval) or pass --any-db.", file=sys.stderr)
        return 2

    scenarios = all_scenarios(args.family, seed=args.seed)
    started = datetime.now(UTC)
    done = 0

    async def progress(run) -> None:
        nonlocal done
        done += 1
        mark = "." if run.score.passed else "F"
        print(mark, end="" if done % 50 else "\n", flush=True)

    suite = await run_suite(scenarios, brain=args.brain, on_result=progress)
    await get_engine().dispose()
    m = suite.metrics
    print(f"\n\nRelay eval: SIMULATED calls, offline rule brain, fake speech (text). {len(suite.runs)} scenarios, "
          f"seed {args.seed}, {started:%Y-%m-%d %H:%M} UTC, {(datetime.now(UTC) - started).total_seconds():.0f} s\n")
    print(table(m))
    print()
    print(family_table(m))
    if args.failures:
        print("\nFailing scenarios:")
        for r in suite.runs:
            if not r.score.passed:
                print(f"  {r.scenario.id}: {' | '.join(r.score.reasons)}")

    RESULTS.mkdir(exist_ok=True)
    out = RESULTS / f"{started:%Y%m%dT%H%M%SZ}.json"
    out.write_text(json.dumps({
        "simulated": True, "brain": args.brain, "seed": args.seed, "started_at": started.isoformat(),
        "scenario_count": len(suite.runs),
        "metrics": m,
        "results": [{"id": r.scenario.id, "family": r.scenario.family, "passed": r.score.passed,
                     "checks": r.score.checks, "reasons": r.score.reasons, "ms": r.ms, "transcript": r.transcript}
                    for r in suite.runs],
    }, indent=1, default=str))
    print(f"\nwrote {out.relative_to(Path.cwd()) if out.is_relative_to(Path.cwd()) else out}")
    return 1 if m["double_bookings"] else 0


def main() -> None:
    sys.exit(asyncio.run(_main(_args())))


if __name__ == "__main__":
    main()
