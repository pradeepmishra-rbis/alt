"""API integration: real tokens, real routes, real database."""

import hashlib
import json
import uuid
from decimal import Decimal

import jwt
import pytest
from conftest import bearer

from aitp import demo_idp
from aitp.api.main import RateLimiter, app
from aitp.config import get_settings


def subscription(who, **changes):
    return {
        "investor_id": str(who.id),
        "investor_account": who.accounts[0]["number"],
        "fund_code": "NGP4",
        "commitment": "100000",
        "agreement_signed": True,
        **changes,
    }


def create(api, who, user="priya", **changes):
    response = api(user, "POST", "/transactions", json=subscription(who, **changes))
    assert response.status_code == 201, response.text
    return response.json()


def test_full_lifecycle_through_the_api(api, flow):
    who = flow.new_investor()
    row = create(api, who)
    path = f"/transactions/{row['id']}"
    assert api("priya", "POST", f"{path}/submit").status_code == 202
    flow.run()
    detail = api("marcus", "GET", path).json()
    assert detail["state"] == "APPROVAL_PENDING" and "approve" in detail["actions"]
    assert "approve" not in api("priya", "GET", path).json()["actions"]
    assert api("marcus", "POST", f"{path}/decision", json={"approve": True}).json()["code"] == "step_up_required"
    assert api("marcus", "POST", f"{path}/decision", otp=True, json={"approve": True}).status_code == 202
    flow.run()
    assert api("tomas", "POST", f"{path}/instruct", otp=True).status_code == 202
    flow.run()
    flow.sponsor.answer()
    flow.run()
    flow.reconcile()
    detail = api("grace", "GET", path).json()
    assert detail["state"] == "RECONCILED" and len(detail["journals"]) >= 3
    assert detail["messages"][0]["handled_by"]
    assert api("owen", "GET", f"{path}/audit").json()["intact"] is True
    report = api("owen", "GET", "/controls/report").json()
    assert all(c["passed"] for c in report["checks"]), report
    board = api("marcus", "GET", "/dashboard").json()
    assert board["kpis"]["settled_count"] >= 1 and 0 < board["kpis"]["stp_rate"] <= 1


def test_a_decision_before_the_approval_request_exists_can_be_retried(api, flow):
    path = f"/transactions/{create(api, flow.new_investor())['id']}/decision"
    early = api("marcus", "POST", path, otp=True, json={"approve": True})
    assert early.status_code == 409 and early.json()["code"] == "approval_not_requested"
    unknown = f"/transactions/{uuid.uuid4()}/decision"
    assert api("marcus", "POST", unknown, otp=True, json={"approve": True}).status_code == 404


def test_state_cannot_be_set_directly(api, flow):
    row = create(api, flow.new_investor())
    path = f"/transactions/{row['id']}"
    for method in ("PUT", "PATCH", "DELETE"):
        assert api("marcus", method, path, json={"state": "SETTLED"}).status_code == 405
    assert api("tomas", "POST", f"{path}/instruct", otp=True).status_code == 409
    assert api("marcus", "POST", f"{path}/settle", json={"reason": "please"}).status_code == 422
    assert flow.get(row["id"])["state"] == "DRAFT"


def test_no_route_edits_a_journal():
    unsafe = {(m, r) for r, item in app.openapi()["paths"].items() for m in item if m in ("put", "patch", "delete")}
    assert unsafe == set()


def test_repeating_a_request_with_the_same_key_creates_one_transaction(api, flow):
    who, key = flow.new_investor(), uuid.uuid4().hex
    first = api("priya", "POST", "/transactions", key=key, json=subscription(who)).json()
    again = api("priya", "POST", "/transactions", key=key, json=subscription(who)).json()
    assert first["id"] == again["id"]
    changed = api("priya", "POST", "/transactions", key=key, json=subscription(who, commitment="200000"))
    assert changed.json()["code"] == "idempotency_key_reused"
    missing = api.client.post(
        "/api/v1/transactions",
        json=subscription(who),
        headers={"authorization": f"Bearer {bearer('priya')}"},
    )
    assert missing.json()["details"]["fields"][0]["field"] == "Idempotency-Key"


# Authorization

STAFF_ONLY = [
    "/dashboard",
    "/alerts",
    "/ledger/journals",
    "/ledger/trial-balance",
    "/reconciliation",
    "/operations",
    "/controls/report",
    "/assistant/questions",
]


@pytest.mark.parametrize("path", STAFF_ONLY)
def test_investors_cannot_open_staff_pages(api, path):
    assert api("eleanor", "GET", path).status_code == 403


def test_every_route_needs_a_token(api):
    for route, item in app.openapi()["paths"].items():
        if not route.startswith("/api/v1"):
            continue
        for method in item:
            url = route
            for name in (
                "transaction_id",
                "break_id",
                "investor_id",
                "position_id",
                "document_id",
                "request_id",
                "run_id",
                "letter_id",
                "event_id",
            ):
                url = url.replace(f"{{{name}}}", str(uuid.uuid4()))
            url = url.replace("{code}", "NGP4").replace("{action}", "retry").replace("{number}", "1")
            assert api.client.request(method, url).status_code == 401, (method, route)


def test_an_investor_sees_only_their_own_records(api, flow):
    row = create(api, flow.new_investor())
    assert api("eleanor", "GET", f"/transactions/{row['id']}").status_code == 404
    assert api("eleanor", "POST", f"/transactions/{row['id']}/submit").status_code == 404
    people = api("eleanor", "GET", "/investors").json()
    assert [p["legal_name"] for p in people] == ["Eleanor Whitfield"]
    assert people[0]["tax_id"].startswith("•")
    for item in api("eleanor", "GET", "/transactions").json()["items"]:
        assert item["investor_id"] == demo_idp.ELEANOR


def test_an_investor_can_subscribe_and_does_not_see_staff_names(api, flow):
    mine = api("eleanor", "GET", "/investors").json()[0]
    row = api(
        "eleanor",
        "POST",
        "/transactions",
        json={
            "investor_id": mine["id"],
            "investor_account": mine["accounts"][0]["number"],
            "fund_code": "NGP4",
            "commitment": "100000",
            "agreement_signed": True,
        },
    ).json()
    assert api("eleanor", "POST", f"/transactions/{row['id']}/submit").status_code == 202
    flow.run()
    flow.approve(uuid.UUID(row["id"]))
    detail = api("eleanor", "GET", f"/transactions/{row['id']}").json()
    assert detail["state"] == "APPROVED"
    assert "marcus" not in json.dumps(detail).lower() and detail["journals"] == []


def token(**changes):
    settings = get_settings()
    import time

    now = int(time.time())
    claims = {
        "iss": settings.oidc_issuer,
        "aud": settings.oidc_audience,
        "sub": "x",
        "roles": ["finance_controller"],
        "iat": now,
        "exp": now + 60,
        **changes,
    }
    return jwt.encode(claims, demo_idp.KEY, algorithm="RS256", headers={"kid": demo_idp.KID})


@pytest.mark.parametrize(
    "changes",
    [
        {"aud": "other"},
        {"iss": "https://elsewhere.example"},
        {"exp": 1},
        {"roles": ["investor"]},
        {"roles": ["investor", "auditor"], "investor_id": "1"},
    ],
)
def test_bad_tokens_are_refused(api, changes):
    response = api.client.get("/api/v1/me", headers={"authorization": f"Bearer {token(**changes)}"})
    assert response.status_code == 401


def test_unsigned_tokens_are_refused(api):
    forged = jwt.encode({"sub": "x", "roles": ["finance_controller"], "aud": "aitp"}, "", algorithm="none")
    assert api.client.get("/api/v1/me", headers={"authorization": f"Bearer {forged}"}).status_code == 401


# Partner channel


def partner(api, method, path, **kw):
    access = demo_idp.issue("sponsor-simulator", "Sponsor", ["partner"])
    return api.client.request(method, f"/api/v1{path}", headers={"authorization": f"Bearer {access}"}, **kw)


def test_partner_can_only_use_the_partner_channel(api):
    assert partner(api, "GET", "/transactions").status_code == 403
    unknown = partner(
        api,
        "POST",
        "/partner/settlement-replies",
        json={"instruction_id": str(uuid.uuid4()), "status": "CONFIRMED", "amount": "1", "sponsor_reference": "S"},
    )
    assert unknown.status_code == 404
    assert api("marcus", "POST", "/partner/settlement-replies", json={}).status_code in (403, 422)


def test_partner_file_checksum_totals_and_duplicates(api):
    body = json.dumps(
        [
            {
                "source": "BANK",
                "external_id": f"B-{uuid.uuid4().hex[:6]}",
                "transaction_ref": "none",
                "fund_code": "NGP4",
                "amount": "10.00",
                "value_date": "2026-01-05",
            }
        ]
    ).encode()
    good = {"sha256": hashlib.sha256(body).hexdigest(), "record_count": 1, "amount_total": "10.00"}

    def send(**changes):
        return partner(
            api, "POST", "/partner/files", data={**good, **changes}, files={"file": ("s.json", body)}
        ).json()["status"]

    assert send(sha256="0" * 64) == "REJECTED"
    assert send(amount_total="11") == "REJECTED"
    assert send() == "LOADED"
    assert send() == "DUPLICATE"


# Service behaviour


def test_errors_share_one_shape_and_hide_internals(api, monkeypatch):
    bad = api("priya", "POST", "/transactions", json={"commitment": "-5"}).json()
    assert bad["code"] == "invalid_request" and bad["correlation_id"]
    assert {"field": "commitment", "problem": "Input should be greater than 0"} in bad["details"]["fields"]
    from aitp import readmodels

    def boom(_):
        raise RuntimeError("password=secret")

    monkeypatch.setattr(readmodels, "dashboard", boom)
    broken = api("marcus", "GET", "/dashboard")
    assert broken.status_code == 500 and "secret" not in broken.text


def test_security_headers_health_and_metrics(api):
    response = api("marcus", "GET", "/me")
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["cache-control"] == "no-store"
    assert api.client.get("/health").json() == {"status": "ok"}
    assert api.client.get("/ready").status_code == 200
    assert "aitp_http_seconds" in api.client.get("/metrics").text


def test_one_correlation_id_follows_a_transaction_across_requests(api, flow):
    row = create(api, flow.new_investor())
    api.client.post(
        f"/api/v1/transactions/{row['id']}/submit",
        headers={
            "authorization": f"Bearer {bearer('priya')}",
            "idempotency-key": uuid.uuid4().hex,
            "x-correlation-id": "trace-me-12345",
        },
    )
    flow.run()
    flow.approve(uuid.UUID(row["id"]))
    messages = api("marcus", "GET", f"/transactions/{row['id']}").json()["messages"]
    assert "TransactionApproved" in {m["event_type"] for m in messages}
    assert {m["correlation_id"] for m in messages} == {"trace-me-12345"}


def test_rate_limit(monkeypatch):
    monkeypatch.setattr(get_settings(), "rate_limit_per_minute", 3)
    limiter = RateLimiter()
    assert [limiter.allows("1.1.1.1|a") for _ in range(4)] == [True, True, True, False]
    assert limiter.allows("1.1.1.1|b")
    allowed = sum(limiter.allows(f"2.2.2.2|{n}") for n in range(50))
    assert allowed == 30  # a new token each time still meets the address limit


def test_upload_reads_fields_and_download_is_safe(api, flow):
    who = flow.new_investor()
    saved = api(
        "priya",
        "POST",
        "/documents",
        data={"kind": "SUBSCRIPTION_AGREEMENT", "title": "A", "investor_id": str(who.id)},
        files={"file": ('a"b.txt', b"Investor name: Ana\nSignature:")},
    ).json()
    found = api("priya", "GET", "/documents").json()
    fields = next(d for d in found if d["id"] == saved["id"])["versions"][0]["extracted"]
    assert "Signature" in fields["missing"]
    got = api("priya", "GET", f"/documents/{saved['id']}/content")
    assert got.headers["content-disposition"].startswith("attachment") and got.content.startswith(b"Investor")
    assert api("eleanor", "GET", f"/documents/{saved['id']}/content").status_code == 404
    exe = api(
        "priya",
        "POST",
        "/documents",
        data={"kind": "K1", "title": "x", "investor_id": str(who.id)},
        files={"file": ("x.exe", b"MZ")},
    )
    assert exe.json()["code"] == "unsupported_type"


def test_capital_call_through_the_api(api, flow):
    who = flow.new_investor()
    flow.settled(who)
    held = next(p for p in api("tomas", "GET", "/positions").json() if p["investor_id"] == str(who.id))
    body = {"kind": "CAPITAL_CALL", "amount": "10000"}
    assert api("tomas", "POST", f"/positions/{held['id']}/activity", otp=True, json=body).status_code == 202
    flow.run()
    after = next(p for p in api("tomas", "GET", "/positions").json() if p["id"] == held["id"])
    assert Decimal(str(after["funded"])) - Decimal(str(held["funded"])) == 10000


def test_architecture_facts_come_from_code(api):
    facts = api("marcus", "GET", "/architecture").json()
    assert len(facts["transitions"]) == 32 and len(facts["tools"]) == 16 and len(facts["rules"]) == 10
