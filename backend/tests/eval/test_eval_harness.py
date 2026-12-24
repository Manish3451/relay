"""The harness end to end on real Postgres (one scenario per family), and the /v1/evals API.

These tests check the harness itself: every family runs, scratch orgs are cleaned up, the database's own rules
hold. Whether the agent passes a scenario is the eval's job (EVAL.md), not a unit test's, except where the result
comes from code that must never fail: the compliance guard and the no-double-booking rule.
"""

from __future__ import annotations

from sqlalchemy import func, select

from app.db.models import Org
from app.db.session import system_session
from app.evals.service import wait_all
from eval.harness import run_scenario, run_suite
from eval.scenarios import FAMILIES, all_scenarios, one_per_family


async def _orgs() -> int:
    async with system_session() as s:
        return int(await s.scalar(select(func.count()).select_from(Org)) or 0)


async def test_every_family_runs_and_leaves_nothing_behind(db: None) -> None:
    suite = await run_suite(one_per_family())
    assert {r.scenario.family for r in suite.runs} == set(FAMILIES)
    assert suite.metrics["double_bookings"] == 0
    assert all(r.transcript for r in suite.runs)
    assert await _orgs() == 0  # every scratch org was dropped
    by_id = {r.scenario.family: r for r in suite.runs}
    for family in ("outbound_dnc", "outbound_hours", "wrong_number"):
        assert by_id[family].score.passed, (family, by_id[family].score.reasons)


async def test_dnc_and_no_consent_contacts_are_never_dialled(db: None) -> None:
    for sc in all_scenarios(["outbound_dnc"])[:3]:
        run = await run_scenario(sc)
        assert run.score.checks["not_dialled"], run.score.reasons
        assert run.score.checks["blocked"], run.score.reasons


async def test_api_runs_the_suite_and_stores_results(client, org_headers) -> None:
    r = await client.get("/v1/evals/scenarios", headers=org_headers)
    assert r.status_code == 200 and r.json()["total"] == 150

    r = await client.post("/v1/evals/run", json={"families": ["wrong_number", "outbound_dnc"]}, headers=org_headers)
    assert r.status_code == 202, r.text
    run_id = r.json()["id"]
    expected = len(all_scenarios(["wrong_number", "outbound_dnc"]))  # scheduler families included: org-scoped tick
    assert r.json()["scenario_count"] == expected
    await wait_all()

    r = await client.get(f"/v1/evals/{run_id}", headers=org_headers)
    body = r.json()
    assert body["status"] == "done" and len(body["results"]) == expected
    assert any(res["family"] == "outbound_dnc" for res in body["results"])
    assert body["metrics"]["double_bookings"] == 0 and body["metrics"]["simulated"] is True
    first = body["results"][0]["scenario_id"]
    detail = await client.get(f"/v1/evals/{run_id}/results/{first}", headers=org_headers)
    assert detail.status_code == 200 and detail.json()["transcript"]
    assert (await client.get("/v1/evals", headers=org_headers)).json()[0]["id"] == run_id


async def test_api_refuses_paid_brain_and_unknown_family(client, org_headers) -> None:
    r = await client.post("/v1/evals/run", json={"brain": "openrouter"}, headers=org_headers)
    assert r.status_code == 409 and r.json()["error"]["code"] == "paid_provider_off"
    r = await client.post("/v1/evals/run", json={"families": ["nope"]}, headers=org_headers)
    assert r.status_code == 422
