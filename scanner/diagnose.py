"""Source diagnostics: checks LinkedIn query forms, configured ATS boards, and ReliefWeb status.

Run locally (`py -m scanner.diagnose`) or from GitHub Actions (workflow: Source diagnostics).
"""
from __future__ import annotations

import sys

from . import ats, linkedin, reliefweb
from .common import CONFIG, Budget, Http, Throttled, load_json
from .scoring import Scorer


def main():
    employers_cfg = load_json(CONFIG / "employers.json")
    search_cfg = load_json(CONFIG / "search.json")
    scoring_cfg = load_json(CONFIG / "scoring.json")
    scorer = Scorer(scoring_cfg, employers_cfg)
    http = Http(min_gap=1.4, max_gap=2.4, timeout=20)
    emps = employers_cfg["employers"]

    print(f"== Employer universe: {len(emps)} employers, {sum(1 for e in emps if e.get('ats'))} with ATS adapters")

    print("\n== ReliefWeb API v2")
    _, rw_status = reliefweb.scan(http, 30, Budget(15))
    print(f"   status={rw_status['state']} note={rw_status.get('note', rw_status.get('error', ''))}")

    print("\n== Configured ATS boards")
    ats_ok = ats_fail = 0
    terms = search_cfg["ats"]["search_terms"][:4]
    settings = {"max_pages": 1, "max_details_per_employer": 0}
    print(f"{'Employer':32} {'Type':12} {'Status':14} {'Returned':>8}")
    print("-" * 70)
    for emp in emps:
        cfg = emp.get("ats")
        if not cfg:
            continue
        rows, st = ats.scan_employer(Http(min_gap=0.4, max_gap=0.8, timeout=20), emp, terms, settings, Budget(30))
        ok = st["state"] == "ok"
        ats_ok += int(ok)
        ats_fail += int(not ok)
        print(f"{emp['name'][:32]:32} {cfg['type']:12} {st['state']:14} {len(rows):>8}")
    null_count = sum(1 for e in emps if not e.get("ats"))
    print(f"\nATS summary: {ats_ok} HTTP 200 OK, {ats_fail} failed, {null_count} null (covered via LinkedIn + careers_url)")

    print("\n== Sample LinkedIn Phase 1 boolean queries (30h, India, 1 page)")
    li_terms = search_cfg["linkedin"]["company_terms"]
    sample_ids = ("pwc-india", "dalberg-advisors", "path", "gates-foundation")
    emp_by_id = {e["id"]: e for e in emps}
    for eid in sample_ids:
        emp = emp_by_id.get(eid)
        if not emp:
            continue
        kw = linkedin.company_keywords(emp["query"], li_terms)
        try:
            cards, st = linkedin.search(http, kw, "India", 108000, 1, Budget(20))
            rel = sum(1 for c in cards if linkedin.title_passes_prefilter(c["title"], scoring_cfg, is_phase1=True))
            print(f"   {emp['name'][:26]:26} state={st['state']:10} cards={len(cards):2} prefilter_pass={rel:2}")
        except Throttled as exc:
            print(f"   {emp['name'][:26]:26} throttled: {exc}")
        except ConnectionError as exc:
            print(f"   {emp['name'][:26]:26} error: {exc}")

    print("\n== Sample LinkedIn Phase 2 skill queries (30h, India, 1 page)")
    for q in search_cfg["linkedin"]["skill_queries"][:4]:
        try:
            cards, st = linkedin.search(http, q["keywords"], "India", 108000, 1, Budget(20))
            rel = sum(1 for c in cards if scorer.role_fit(c["title"])[0] is not None)
            print(f"   {q['id']} {q['label'][:36]:36} state={st['state']:10} cards={len(cards):2} role_fit={rel:2}")
        except Throttled as exc:
            print(f"   {q['id']} throttled: {exc}")
        except ConnectionError as exc:
            print(f"   {q['id']} error: {exc}")

    print(f"\nDiagnostic HTTP requests made: {http.requests}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
