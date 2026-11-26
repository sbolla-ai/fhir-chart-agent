"""Clinical status rules. These decide what is current; the model never does.

A FHIR record being present doesn't mean it's true or current. Conditions resolve, medications stop,
allergies get entered in error or refuted. Getting these wrong is the most common way a chart summary
misleads a clinician.
"""
from __future__ import annotations

import re
from datetime import date

ACTIVE_CONDITION = {"active", "recurrence", "relapse"}
BAD_VERIFICATION = {"entered-in-error", "refuted"}
ABNORMAL = {"H", "L", "HH", "LL", "A", "AA"}


def code(cc: dict | None) -> str | None:
    return ((cc or {}).get("coding") or [{}])[0].get("code")


def text(cc: dict | None) -> str:
    cc = cc or {}
    return cc.get("text") or ((cc.get("coding") or [{}])[0].get("display")) or ""


def ref(r: dict) -> str:
    return f"{r['resourceType']}/{r['id']}"


def is_current(r: dict) -> bool:
    t = r["resourceType"]
    if t == "Condition":
        return code(r.get("clinicalStatus")) in ACTIVE_CONDITION and code(r.get("verificationStatus")) not in BAD_VERIFICATION
    if t == "MedicationRequest":
        return r.get("status") == "active"
    if t == "AllergyIntolerance":
        return code(r.get("clinicalStatus")) in (None, "active") and code(r.get("verificationStatus")) not in BAD_VERIFICATION
    if t == "Observation":
        return r.get("status") in ("final", "amended", "corrected")
    return True


def is_abnormal(obs: dict) -> bool:
    return any(code(i) in ABNORMAL for i in obs.get("interpretation", []))


def label(r: dict) -> str:
    """Short human-readable label used in deterministic lines and for claim checks."""
    t = r["resourceType"]
    if t == "Condition":
        return text(r.get("code"))
    if t == "MedicationRequest":
        dose = (r.get("dosageInstruction") or [{}])[0].get("text", "")
        return f"{text(r.get('medicationCodeableConcept'))}" + (f", {dose}" if dose else "")
    if t == "AllergyIntolerance":
        reaction = text(((r.get("reaction") or [{}])[0].get("manifestation") or [{}])[0]) if r.get("reaction") else ""
        crit = r.get("criticality")
        return text(r.get("code")) + (f" ({reaction})" if reaction else "") + (f", {crit} criticality" if crit else "")
    if t == "Observation":
        q = r.get("valueQuantity", {})
        flag = text((r.get("interpretation") or [{}])[0])
        return f"{text(r.get('code'))} {fmt(q.get('value'))} {q.get('unit', '')} on {r.get('effectiveDateTime', '')[:10]}" + (f" ({flag})" if flag else "")
    return t


def fmt(v) -> str:
    return ("%g" % v) if isinstance(v, (int, float)) else str(v)


def salient_terms(r: dict) -> list[str]:
    """Words a line must mention to plausibly be about this resource (e.g. 'metformin', 'potassium')."""
    t = r["resourceType"]
    source = {"Condition": text(r.get("code")), "MedicationRequest": text(r.get("medicationCodeableConcept")),
              "AllergyIntolerance": text(r.get("code")), "Observation": text(r.get("code"))}.get(t, "")
    words = [w.lower() for w in re.findall(r"[A-Za-z][A-Za-z0-9-]{2,}", source)]
    stop = {"oral", "tablet", "capsule", "mg", "mcg", "release", "extended", "delayed", "type", "disease", "stage", "sodium", "essential", "primary"}
    keep = [w for w in words if w not in stop]
    return keep[:2] or words[:1]


def numbers_in(r: dict) -> set[str]:
    nums = set()
    if r["resourceType"] == "Observation":
        v = r.get("valueQuantity", {}).get("value")
        if v is not None:
            nums.add(fmt(v))
    for s in (label(r),):
        nums |= {fmt(float(n)) for n in re.findall(r"\d+(?:\.\d+)?", s)}
    return nums


# ---------------------------------------------------------------- care gaps
def care_gaps(chart: dict, visit_date: str) -> list[dict]:
    """Deterministic, explainable rules. Each gap cites the resources that triggered it."""
    gaps = []
    conds = [c for c in chart["Condition"] if is_current(c)]
    diabetic = [c for c in conds if "diabetes" in text(c.get("code")).lower()]
    if diabetic:
        a1cs = sorted((o for o in chart["Observation"] if code(o.get("code")) == "4548-4" and is_current(o)), key=lambda o: o.get("effectiveDateTime", ""))
        last = a1cs[-1] if a1cs else None
        days = (date.fromisoformat(visit_date) - date.fromisoformat(last["effectiveDateTime"][:10])).days if last else None
        if last is None or days > 180:
            refs = [ref(diabetic[0])] + ([ref(last)] if last else [])
            when = f"last result {last['effectiveDateTime'][:10]}, {days} days ago" if last else "no result on file"
            gaps.append({"id": "hba1c_overdue", "text": f"HbA1c overdue for diabetes monitoring ({when}).", "refs": refs})
    return gaps
