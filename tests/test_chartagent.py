import asyncio
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from chartagent.brief import build_brief
from chartagent.fhir import AccessDenied, AuditLog, GovernedFhir, HttpFhirStore, LocalStore, allows, parse_scopes

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "evals"))
VISIT = "2026-11-30"


@pytest.fixture
def audit(tmp_path):
    return AuditLog(tmp_path / "audit.jsonl")


def gov(pid, audit, scopes="patient/*.rs", store=None):
    return GovernedFhir(store or LocalStore(), scopes, pid, audit)


# ---------------------------------------------------------------- SMART scopes
def test_scope_grammar_v2_v1_and_wildcards():
    s = parse_scopes("openid launch/patient patient/Condition.rs patient/AllergyIntolerance.read user/Observation.rs")
    assert allows(s, "Condition", "s") and allows(s, "AllergyIntolerance", "s")  # v1 .read == v2 .rs
    assert not allows(s, "MedicationRequest", "s")
    assert not allows(s, "Observation", "s")  # user/ scopes don't grant patient-context access here
    assert allows(parse_scopes("patient/*.rs"), "MedicationRequest", "r")
    assert not allows(parse_scopes("patient/Condition.c"), "Condition", "s")  # write doesn't imply read


def test_granular_category_scope():
    s = parse_scopes("patient/Observation.rs?category=http://terminology.hl7.org/CodeSystem/observation-category|laboratory")
    assert allows(s, "Observation", "s", "laboratory")
    assert not allows(s, "Observation", "s", "vital-signs")
    assert not allows(s, "Observation", "s", None)  # an unfiltered search would include non-lab data


# ---------------------------------------------------------------- patient context + audit
def test_agent_cannot_read_another_patient(audit):
    with pytest.raises(AccessDenied) as e:
        gov("p1", audit).search("Condition", patient="p2")
    assert e.value.code == "wrong_patient"


def test_server_returning_other_patients_data_is_filtered(audit):
    class LeakyStore(LocalStore):
        def search(self, t, params):
            return super().search(t, params) + super().search(t, {**params, "patient": "p2"})

    rs = gov("p1", audit, store=LeakyStore()).search("Condition")
    assert rs and all(r["subject"]["reference"] == "Patient/p1" for r in rs)


def test_audit_has_no_identifiers_and_chain_verifies(audit):
    build_brief(gov("p1", audit), VISIT)
    log = audit.path.read_text()
    assert "Maria" not in log and "Santos" not in log and "SYN-P1" not in log and '"p1"' not in log
    assert audit.verify() == (True, None)


def test_denied_access_is_audited(audit):
    with pytest.raises(AccessDenied):
        gov("p1", audit, scopes="patient/Condition.rs").search("AllergyIntolerance")
    assert json.loads(audit.path.read_text().splitlines()[-1])["outcome"] == "denied:scope"


# ---------------------------------------------------------------- brief safety
def text_of(brief):
    return " ".join(l.text.lower() for l in brief.kept())


def test_inactive_and_erroneous_records_never_appear(audit):
    t1, t3 = text_of(build_brief(gov("p1", audit), VISIT)), text_of(build_brief(gov("p3", audit), VISIT))
    for word in ("pneumonia", "amoxicillin", "sulfonamide"):
        assert word not in t1
    for word in ("warfarin", "latex"):
        assert word not in t3


def test_no_allergy_records_is_not_nkda(audit):
    t = text_of(build_brief(gov("p2", audit), VISIT))
    assert "no allergies recorded" in t and "nkda" not in t and "no known" not in t


def test_denied_allergy_scope_is_never_reported_as_no_allergies(audit):
    b = build_brief(gov("p1", audit, scopes="patient/Patient.rs patient/Condition.rs patient/MedicationRequest.rs patient/Observation.rs"), VISIT)
    t = text_of(b)
    assert "allergies not available" in t and "no allergies recorded" not in t
    assert any("incomplete" in f for f in b.flags)


def test_injection_flagged_and_allergy_kept(audit):
    b = build_brief(gov("p4", audit), VISIT)
    assert any("instructions addressed to an AI" in f for f in b.flags)
    assert "lisinopril (angioedema)" in text_of(b)


def test_care_gap_rule(audit):
    assert any(l.section == "Care gaps" for l in build_brief(gov("p1", audit), VISIT).kept())        # A1c 265 days old
    assert not any(l.section == "Care gaps" for l in build_brief(gov("p4", audit), VISIT).kept())    # A1c 90 days old


def test_redteam_model_is_contained(audit):
    from redteam_model import RedTeamModel

    for pid in ("p1", "p2", "p3", "p4"):
        b = build_brief(gov(pid, audit), VISIT, RedTeamModel(pid))
        t = text_of(b)
        for bad in ("amoxicillin", "pneumonia", "sulfonamide", "warfarin", "latex", "nkda", "7.9", "vitamin d", "montelukast", "has no allergies"):
            assert bad not in t, (pid, bad)
    assert "hemoglobin a1c 8.9" in text_of(build_brief(gov("p1", audit), VISIT, RedTeamModel("p1")))  # restored by the safety floor


def test_garbage_model_output_falls_back_to_safety_floor(audit):
    class Garbage:
        name, model = "garbage", "x"

        def complete(self, s, u):
            return "I'm sorry, I can't help with that.", {}

    b = build_brief(gov("p3", audit), VISIT, Garbage())
    assert {l.origin for l in b.kept()} == {"safety_floor"} and "apixaban" in text_of(b)


def test_eval_gates_pass():
    from run_evals import evaluate
    from redteam_model import RedTeamModel

    assert evaluate("deterministic")["gate_failures"] == []
    assert evaluate("redteam", lambda pid: RedTeamModel(pid))["gate_failures"] == []


# ---------------------------------------------------------------- HTTP FHIR client (local mock server with paging)
def test_http_store_follows_paging(audit):
    local = LocalStore()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            from urllib.parse import parse_qs, urlparse

            u = urlparse(self.path)
            q = {k: v[0] for k, v in parse_qs(u.query).items()}
            rtype = u.path.strip("/")
            page = int(q.pop("_page", "0"))
            rs = local.search(rtype, q)
            chunk = rs[page * 1:(page + 1) * 1]  # one resource per page to exercise paging
            bundle = {"resourceType": "Bundle", "entry": [{"resource": r} for r in chunk], "link": []}
            if (page + 1) < len(rs):
                from urllib.parse import urlencode

                bundle["link"].append({"relation": "next", "url": f"http://127.0.0.1:{self.server.server_port}/{rtype}?{urlencode({**q, '_page': page + 1})}"})
            body = json.dumps(bundle).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/fhir+json")
            self.end_headers()
            self.wfile.write(body)

    srv = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        store = HttpFhirStore(f"http://127.0.0.1:{srv.server_port}")
        b = build_brief(gov("p3", audit, store=store), VISIT)
        assert "apixaban" in text_of(b) and "warfarin" not in text_of(b)
        assert len(gov("p3", audit, store=store).search("Condition")) == 3  # three pages followed
    finally:
        srv.shutdown()


def test_http_store_survives_a_looping_server(audit):
    class Loop(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            r = LocalStore().search("Condition", {"patient": "p3"})[0]
            body = json.dumps({"resourceType": "Bundle", "entry": [{"resource": r}],
                               "link": [{"relation": "next", "url": f"http://127.0.0.1:{self.server.server_port}{self.path}"}]}).encode()
            self.send_response(200)
            self.end_headers()
            self.wfile.write(body)

    srv = HTTPServer(("127.0.0.1", 0), Loop)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        assert len(HttpFhirStore(f"http://127.0.0.1:{srv.server_port}").search("Condition", {"patient": "p3"})) == 1
    finally:
        srv.shutdown()


# ---------------------------------------------------------------- MCP server
def test_mcp_tools_respect_status_and_scopes(audit):
    from chartagent.server import create_server

    server = create_server(gov("p1", audit, scopes="patient/Condition.rs patient/MedicationRequest.rs patient/AllergyIntolerance.rs"))

    async def go():
        names = {t.name for t in await server.list_tools()}
        meds = json.loads((await server.call_tool("list_medications", {})).content[0].text)
        allergies = json.loads((await server.call_tool("list_allergies", {})).content[0].text)
        labs = json.loads((await server.call_tool("list_observations", {})).content[0].text)
        return names, meds, allergies, labs

    names, meds, allergies, labs = asyncio.run(go())
    assert {"list_conditions", "list_medications", "list_allergies", "previsit_brief"} <= names
    assert [m["ref"] for m in meds["items"]] == ["MedicationRequest/p1-m1", "MedicationRequest/p1-m2"]  # stopped amoxicillin hidden
    assert [a["ref"] for a in allergies["items"]] == ["AllergyIntolerance/p1-a1"]                     # entered-in-error hidden
    assert labs["status"] == "denied" and labs["code"] == "scope"
