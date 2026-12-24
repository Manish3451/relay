"""Logins, org creation, roles and team rules."""

from __future__ import annotations

import time
import uuid

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec

from app.auth.supabase import SupabaseVerifier
from tests.conftest import dev_headers

URL = "https://example.supabase.co"


class _StaticJwks:
    """Stands in for PyJWKClient: returns our locally generated public key."""

    def __init__(self, public_key):
        self.public_key = public_key

    def get_signing_key_from_jwt(self, token):
        return type("K", (), {"key": self.public_key})()


def _token(key, alg="ES256", **over) -> str:
    claims = {"sub": str(uuid.uuid4()), "email": "ana@example.com", "aud": "authenticated",
              "iss": URL + "/auth/v1", "exp": int(time.time()) + 3600} | over
    return jwt.encode(claims, key, algorithm=alg)


@pytest.fixture
def ec_key():
    return ec.generate_private_key(ec.SECP256R1())


def test_supabase_es256_token_is_accepted(ec_key) -> None:
    v = SupabaseVerifier(URL, jwks=_StaticJwks(ec_key.public_key()))
    user = v.verify(_token(ec_key))
    assert user is not None and user.email == "ana@example.com"


@pytest.mark.parametrize("over", [{"exp": int(time.time()) - 10}, {"aud": "anon"}, {"iss": "https://evil/auth/v1"}])
def test_supabase_bad_claims_are_refused(ec_key, over) -> None:
    v = SupabaseVerifier(URL, jwks=_StaticJwks(ec_key.public_key()))
    assert v.verify(_token(ec_key, **over)) is None


def test_supabase_wrong_key_is_refused(ec_key) -> None:
    other = ec.generate_private_key(ec.SECP256R1())
    v = SupabaseVerifier(URL, jwks=_StaticJwks(other.public_key()))
    assert v.verify(_token(ec_key)) is None


def test_supabase_hs256_secret() -> None:
    secret = "s" * 40
    v = SupabaseVerifier(URL, jwt_secret=secret, jwks=_StaticJwks(None))
    assert v.verify(_token(secret, alg="HS256")) is not None
    assert v.verify(_token("x" * 40, alg="HS256")) is None
    assert SupabaseVerifier(URL, jwks=_StaticJwks(None)).verify(_token(secret, alg="HS256")) is None


def test_garbage_token_is_refused(ec_key) -> None:
    v = SupabaseVerifier(URL, jwks=_StaticJwks(ec_key.public_key()))
    assert v.verify("not-a-jwt") is None and v.verify(None) is None


async def test_health_and_config(client) -> None:
    h = (await client.get("/api/health")).json()
    assert h["ok"] and h["providers"]["llm"] == "rules"
    c = (await client.get("/api/config")).json()
    assert c["auth_mode"] == "dev"


async def test_no_org_yet(client) -> None:
    r = await client.get("/v1/orgs/current")
    assert r.status_code == 403 and r.json()["error"]["code"] == "no_org"
    me = (await client.get("/v1/me")).json()
    assert me["memberships"] == [] and me["user"]["email"] == "dev@relay.local"


async def test_create_org_makes_owner_and_calendar(client, org_headers) -> None:
    me = (await client.get("/v1/me")).json()
    assert me["memberships"][0]["role"] == "owner"
    org = (await client.get("/v1/orgs/current", headers=org_headers)).json()
    assert org["time_zone"] == "America/New_York"
    r = await client.patch("/v1/orgs/current", headers=org_headers, json={"name": "Renamed"})
    assert r.json()["name"] == "Renamed"
    bad = await client.patch("/v1/orgs/current", headers=org_headers, json={"time_zone": "Mars/Base"})
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "invalid"


async def test_slugs_stay_unique(client) -> None:
    a = (await client.post("/v1/orgs", json={"name": "Same Name"})).json()
    b = (await client.post("/v1/orgs", json={"name": "Same Name"})).json()
    assert a["slug"] != b["slug"]


async def test_not_a_member_of_that_org(client, org_headers) -> None:
    r = await client.get("/v1/orgs/current", headers=dev_headers("eve@example.com", org_headers["X-Org-Id"]))
    assert r.status_code == 403 and r.json()["error"]["code"] == "forbidden"


async def test_invite_then_viewer_can_only_read(client, org_headers) -> None:
    r = await client.post("/v1/team/invites", headers=org_headers, json={"email": "Vic@Example.com", "role": "viewer"})
    assert r.status_code == 201
    vic = dev_headers("vic@example.com", org_headers["X-Org-Id"])
    me = (await client.get("/v1/me", headers=vic)).json()  # first sign-in accepts the invite
    assert me["memberships"][0]["role"] == "viewer"
    assert (await client.get("/v1/orgs/current", headers=vic)).status_code == 200
    r = await client.patch("/v1/orgs/current", headers=vic, json={"name": "nope"})
    assert r.status_code == 403
    team = (await client.get("/v1/team", headers=org_headers)).json()
    assert {m["role"] for m in team["members"]} == {"owner", "viewer"} and team["invites"] == []


async def test_last_owner_cannot_leave_or_be_demoted(client, org_headers) -> None:
    me = (await client.get("/v1/me")).json()
    uid = me["user"]["id"]
    r = await client.patch(f"/v1/team/members/{uid}", headers=org_headers, json={"role": "admin"})
    assert r.status_code == 409
    r = await client.delete(f"/v1/team/members/{uid}", headers=org_headers)
    assert r.status_code == 409


async def test_member_cannot_invite(client, org_headers) -> None:
    await client.post("/v1/team/invites", headers=org_headers, json={"email": "mo@example.com", "role": "member"})
    mo = dev_headers("mo@example.com", org_headers["X-Org-Id"])
    await client.get("/v1/me", headers=mo)
    r = await client.post("/v1/team/invites", headers=mo, json={"email": "x@example.com", "role": "member"})
    assert r.status_code == 403
