"""chartagent CLI.

    chartagent brief p1                         deterministic brief from synthetic data
    chartagent brief p1 --llm                   model-written brief (verified + safety floor)
    chartagent brief <id> --fhir-base https://r4.smarthealthit.org
    chartagent serve                            MCP server (stdio); see server.py for env vars
"""
from __future__ import annotations

import argparse
import json
import tempfile
from pathlib import Path

from .brief import build_brief
from .fhir import AuditLog, GovernedFhir, HttpFhirStore, LocalStore


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="chartagent")
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("brief")
    b.add_argument("patient")
    b.add_argument("--visit-date", default="2026-11-30")
    b.add_argument("--scopes", default="patient/*.rs")
    b.add_argument("--fhir-base")
    b.add_argument("--llm", action="store_true")
    b.add_argument("--provider", default="anthropic")
    b.add_argument("--model")
    b.add_argument("--json", action="store_true")
    sub.add_parser("serve")
    args = ap.parse_args(argv)

    if args.cmd == "serve":
        from .server import create_server

        create_server().run(transport="stdio")
        return 0
    store = HttpFhirStore(args.fhir_base) if args.fhir_base else LocalStore()
    provider = None
    if args.llm:
        from .providers import get_provider

        provider = get_provider(args.provider, args.model)
    with tempfile.TemporaryDirectory() as tmp:
        fhir = GovernedFhir(store, args.scopes, args.patient, AuditLog(Path(tmp) / "audit.jsonl"))
        brief = build_brief(fhir, args.visit_date, provider)
    print(json.dumps(brief.to_dict(), indent=2) if args.json else brief.render())
    if brief.removed:
        print("\nRemoved by verification:\n" + "\n".join(f"  x {l.text}  -> {l.reason}" for l in brief.removed))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
