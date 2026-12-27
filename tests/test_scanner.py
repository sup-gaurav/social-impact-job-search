"""Offline unit and pipeline tests: zero network calls.

Run with: py -m unittest discover -s tests -v  (or python on Linux CI).
"""
import json
import os
import re
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
_tmp = tempfile.mkdtemp(prefix="sijs-test-")
os.environ["SIJS_DATA_DIR"] = os.path.join(_tmp, "data")
os.environ["SIJS_STATE_DIR"] = os.path.join(_tmp, "state")

from scanner import ats, common, linkedin, naukri, pipeline, reliefweb  # noqa: E402
from scanner.scoring import Scorer  # noqa: E402

FIX = ROOT / "tests" / "fixtures"
SCORING = common.load_json(common.CONFIG / "scoring.json")
EMPLOYERS = common.load_json(common.CONFIG / "employers.json")
SEARCH = common.load_json(common.CONFIG / "search.json")
SCORER = Scorer(SCORING, EMPLOYERS)
T0 = datetime(2026, 12, 20, 7, 30, tzinfo=timezone.utc)

RICH_GOV_JD = (
    "Lead a state government PMU for rural development and livelihoods across 13 districts. "
    "Drive scheme convergence across departments (SDG 1, 8, 10), brief IAS officers and ministries, "
    "oversee SHG and FPO market linkages, women entrepreneurship, skill development, and NSDC/SRLM "
    "coordination. Design MEL and MIS dashboards using Power BI and GenAI/LLM analytics. "
    "Support RFP proposals, bid management, and CSR partnerships. " * 2
)

RICH_HEALTH_JD = (
    "Lead public health systems strengthening and primary healthcare programs in India. "
    "Coordinate with MoHFW and state government departments, drive telemedicine and mobile medical unit "
    "rollout, manage partnerships, donor relations, grant management, MEL frameworks, KPI tracking, "
    "and capacity building. Recruit doctors, nurses, and lab technicians for field delivery units. " * 2
)


def score(title, company, location="New Delhi, Delhi, India", age=5, **extra):
    return SCORER.score(
        {"title": title, "company": company, "location": location, "assume_india": False, **extra},
        age,
    )


class ConfigIntegrityTests(unittest.TestCase):
    def test_valid_configs_and_unique_employer_ids(self):
        self.assertEqual(len(EMPLOYERS["employers"]), 120)
        ids = [e["id"] for e in EMPLOYERS["employers"]]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(len(EMPLOYERS["categories"]), 6)
        ids = [q["id"] for q in SEARCH["linkedin"]["skill_queries"]]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(len(SEARCH["manual_platforms"]), 9)

    def test_shard_bounds_cover_all_employers_and_queries(self):
        yml = (ROOT / ".github" / "workflows" / "scan.yml").read_text(encoding="utf-8")
        bounds = re.findall(r"bounds:\s*'(\d+)\s+(\d+)\s+(\d+)\s+(\d+)'", yml)
        self.assertEqual(len(bounds), 4)
        emp_ranges = [(int(a), int(b)) for a, b, _, _ in bounds]
        sk_ranges = [(int(c), int(d)) for _, _, c, d in bounds]
        # Verify contiguous with zero gaps or overlaps
        self.assertEqual(emp_ranges[0][0], 0)
        self.assertEqual(emp_ranges[-1][1], len(EMPLOYERS["employers"]))
        for (_, prev_end), (cur_start, _) in zip(emp_ranges, emp_ranges[1:]):
            self.assertEqual(prev_end, cur_start)
        self.assertEqual(sk_ranges[0][0], 0)
        # one search per query, or per location for queries that list locations
        self.assertEqual(sk_ranges[-1][1], sum(len(q.get("locations") or [1]) for q in SEARCH["linkedin"]["skill_queries"]))
        for (_, prev_end), (cur_start, _) in zip(sk_ranges, sk_ranges[1:]):
            self.assertEqual(prev_end, cur_start)

    def test_scan_yml_does_not_propagate_prior_guard_between_shards(self):
        yml = (ROOT / ".github" / "workflows" / "scan.yml").read_text(encoding="utf-8")
        self.assertNotIn("prior_guard:", yml)


class TimeTests(unittest.TestCase):
    def test_relative_bounds_and_window_tightening(self):
        self.assertEqual(common.relative_bounds("3 hours ago"), (3.0, 4.0, "hour"))
        self.assertEqual(common.relative_bounds("Just now"), (0.0, 1.0, "hour"))
        self.assertEqual(common.relative_bounds("1 day ago"), (24.0, 48.0, "day"))
        posted, earliest, latest, precision = common.posted_estimate(T0, common.relative_bounds("1 day ago"), 30)
        self.assertEqual((earliest, latest, posted, precision), (T0 - timedelta(hours=30), T0 - timedelta(hours=24), T0 - timedelta(hours=27), "day"))


class LinkedInTests(unittest.TestCase):
    def test_parse_cards_and_detail(self):
        cards = linkedin.parse_cards((FIX / "linkedin_search.html").read_text(encoding="utf-8"))
        self.assertEqual([c["job_id"] for c in cards], ["5570000001", "5570000002"])
        self.assertEqual(cards[0]["company"], "PwC India")
        detail = linkedin.parse_detail((FIX / "linkedin_detail.html").read_text(encoding="utf-8"))
        self.assertIn("PMU", detail["description"])
        self.assertEqual(detail["applicants_n"], 24)
        self.assertTrue(detail["reposted"])


class ScoringTests(unittest.TestCase):
    def test_tier1_bullseye_roles(self):
        pwc = score("PMU Lead — Rural Development & Livelihoods", "PwC India", "New Delhi, Delhi, India", age=6, description=RICH_GOV_JD, applicants_n=12)
        self.assertIsNone(pwc["excluded"])
        self.assertGreaterEqual(pwc["score"]["total"], 90)
        self.assertEqual(pwc["band"], "Tier 1")
        self.assertEqual(pwc["city"], "Delhi NCR")

        pwc_ddn = score("PMU Lead — Rural Development & Livelihoods", "PwC India", "Dehradun, Uttarakhand, India", age=6, description=RICH_GOV_JD, applicants_n=12)
        self.assertEqual(pwc_ddn["city"], "Dehradun")
        self.assertEqual(pwc_ddn["score"]["location"], 5)
        self.assertEqual(pwc_ddn["band"], "Tier 1")

        path_job = score("Program Manager — Public Health Systems", "PATH", "New Delhi, Delhi, India", age=4, description=RICH_HEALTH_JD, applicants_n=10)
        self.assertIsNone(path_job["excluded"])
        self.assertGreaterEqual(path_job["score"]["total"], 90)
        self.assertEqual(path_job["band"], "Tier 1")

        gates = score("Program Manager — Public Health Systems", "Gates Foundation", "New Delhi, Delhi, India", age=4, description=RICH_HEALTH_JD, applicants_n=10)
        self.assertIsNone(gates["excluded"])
        self.assertEqual(gates["band"], "Tier 1")

        dalberg = score("Senior Manager — Social Impact & Skilling", "Dalberg Advisors", "Mumbai, Maharashtra, India", age=6, description=RICH_GOV_JD, applicants_n=15)
        self.assertIsNone(dalberg["excluded"])
        self.assertGreaterEqual(dalberg["score"]["total"], 90)
        self.assertEqual(dalberg["band"], "Tier 1")

    def test_seniority_caps_and_tier2_tier3(self):
        sa = score("Senior Associate — Government & Public Sector (PMU)", "PwC India", "New Delhi, Delhi, India", age=6, description=RICH_GOV_JD, applicants_n=15)
        self.assertIsNone(sa["excluded"])
        self.assertEqual(sa["band"], "Tier 2")
        self.assertLessEqual(sa["score"]["total"], 89)

        cons = score("Consultant — Livelihoods", "Sattva Consulting", "Bengaluru, Karnataka, India", age=6, description=RICH_GOV_JD, applicants_n=20)
        self.assertIsNone(cons["excluded"])
        self.assertEqual(cons["band"], "Tier 3")
        self.assertLessEqual(cons["score"]["total"], 74)

        unknown_assoc = score("Associate — Social Impact", "Unknown Small Co", "New Delhi, Delhi, India", age=6, description=RICH_GOV_JD)
        self.assertEqual(unknown_assoc["excluded"], "junior_grade")

    def test_programme_roles_at_unlisted_ngos_are_kept(self):
        jd = "Manage our community development projects with the state government. Track budgets, partnerships and reporting. " * 3
        for title in ("Program Manager", "Project Manager", "Operations Manager", "Consultant - Education"):
            with self.subTest(title=title):
                self.assertIsNone(score(title, "Aikyam Foundation", description=jd)["excluded"])
        by_industry = score("Program Manager", "Rainbow Works", description=jd, industries="Non-profit Organizations")
        self.assertIsNone(by_industry["excluded"])
        self.assertTrue(by_industry["dev_sector"])
        self.assertEqual(score("Consultant - Education", "Aikyam Foundation", description="Requires 1-2 years of experience.\n" + jd)["excluded"], "junior_grade")

    def test_transferable_titles_need_context_at_corporates(self):
        self.assertEqual(score("Transformation Lead", "Acme Corp")["excluded"], "pending_description")
        gov = score("Transformation Lead", "Acme Corp", description=RICH_GOV_JD)
        self.assertIsNone(gov["excluded"])
        boiler = ("Run the delivery roadmap. Education: Bachelor's degree. We hire regardless of race, gender or religion. "
                  "A strong foundation in delivery and a will to excel in teams. " * 3)
        self.assertEqual(score("Program Manager", "Acme Corp", description=boiler)["excluded"], "irrelevant")
        self.assertEqual(SCORER.skills(boiler)[1]["core"], [])

    def test_corporate_lane_is_capped_at_tier3(self):
        jd = ("Own the transformation office: change management, stakeholder management, KPI governance framework, budget planning, "
              "process improvement and cross-functional teams. " * 3)
        job = score("Transformation Manager", "Acme Corp", age=4, description=jd, applicants_n=5)
        self.assertIsNone(job["excluded"])
        self.assertEqual(job["band"], "Tier 3")
        self.assertEqual(score("Transformation Manager", "Acme Corp", age=4, description=jd + " Jira and AWS.")["excluded"], "irrelevant")

    def test_lookalike_titles_do_not_count_as_domain(self):
        for title in ("Business Development Manager", "Data Governance Lead", "Software Development Manager"):
            with self.subTest(title=title):
                self.assertFalse(SCORER.has_domain_marker(title))
        for title in ("Rural Development Manager", "Governance Consultant", "Business Development Manager - Government"):
            with self.subTest(title=title):
                self.assertTrue(SCORER.has_domain_marker(title))

    def test_employer_careers_page_name_and_families(self):
        self.assertEqual(SCORER.match_employer("UNDP Careers")["id"], "undp")
        self.assertIsNone(SCORER.match_employer("Careers"))
        self.assertEqual(SCORER.family("Manager - CSR"), "csr_partnerships")
        self.assertEqual(SCORER.family("PMU Lead"), "gov_consulting")
        self.assertEqual(SCORER.family("Transformation Lead"), "transformation_strategy")

    def test_or_equivalent_degree_is_an_accepted_alternative(self):
        for line in ("Essential: Master's degree or MBA.", "MBA or equivalent required.", "Required: MBA / Master's in any field."):
            with self.subTest(line=line):
                self.assertFalse(SCORER.check_required_degree(line))
        self.assertTrue(SCORER.check_required_degree("Essential: Post Graduate Diploma or MBA."))

    def test_generic_title_rescue_and_big4_guardrails(self):
        bad_jd = (
            "Lead SAP BPC implementation for statutory audit and direct tax compliance engagements. "
            "Experience in transfer pricing, ERP rollouts, and software development lifecycle required. " * 2
        )
        bad = score("Manager", "PwC India", "Gurugram, Haryana, India", age=6, description=bad_jd, applicants_n=10)
        self.assertEqual(bad["excluded"], "irrelevant")
        self.assertIsNone(bad["score"])

        good = score("Manager", "PwC India", "Gurugram, Haryana, India", age=6, description=RICH_GOV_JD, applicants_n=10)
        self.assertIsNone(good["excluded"])
        self.assertIsNotNone(good["score"])
        self.assertGreaterEqual(good["score"]["total"], 75)

    def test_nuanced_exclusion_edge_cases(self):
        # Program manager JD mentioning recruiting doctors/nurses must be KEPT
        mmu = score("Lead Project Manager — Mobile Medical Units", "PATH", "Ranchi, Jharkhand, India", age=6, description=RICH_HEALTH_JD, applicants_n=15)
        self.assertIsNone(mmu["excluded"])

        # Clinical job titles must be EXCLUDED
        self.assertEqual(score("Medical Officer (MBBS)", "PATH", "New Delhi, Delhi, India")["excluded"], "clinical_medical")
        self.assertEqual(score("Staff Nurse", "PATH", "New Delhi, Delhi, India")["excluded"], "clinical_medical")

        # Fellowship Program Manager KEPT; entry-level Fellow and Intern EXCLUDED
        fpm = score("Fellowship Program Manager", "Piramal Foundation", "New Delhi, Delhi, India", age=6, description=RICH_GOV_JD, applicants_n=15)
        self.assertIsNone(fpm["excluded"])
        self.assertEqual(score("Gandhi Fellow", "Piramal Foundation", "New Delhi, Delhi, India")["excluded"], "junior")
        self.assertEqual(score("Research Intern", "J-PAL South Asia", "New Delhi, Delhi, India")["excluded"], "junior")

        # Geography: Nairobi excluded even when assume_india=True; Remote (India) gets 5 pts
        foreign = score("Program Manager — Livelihoods", "TechnoServe", "Nairobi, Kenya", assume_india=True, description=RICH_GOV_JD)
        self.assertEqual(foreign["excluded"], "non_india")
        remote = score("Program Manager — Livelihoods", "TechnoServe", "Remote (India)", assume_india=True, description=RICH_GOV_JD)
        self.assertIsNone(remote["excluded"])
        self.assertEqual(remote["score"]["location"], 5)

    def test_required_degree_exclusion(self):
        # Should EXCLUDE when PGDM / MBA / BSc / BCA is essential / must-have without accepted alternatives.
        must_exclude = [
            "Essential qualification: MBA / PGDM required.\n" + RICH_GOV_JD,
            "Mandatory: PGDM from a premier institute.\n" + RICH_GOV_JD,
            "Essential Qualification: B.Sc / BCA.\n" + RICH_GOV_JD,
            "Must-Have Qualifications:\n- MBA or PGDM\n" + RICH_GOV_JD,
        ]
        for jd in must_exclude:
            with self.subTest(jd=jd[:50]):
                job = score("PMU Lead — Rural Development", "PwC India", description=jd, applicants_n=10)
                self.assertEqual(job["excluded"], "required_degree")

        # Should KEEP when preferred/optional, alternatives accepted, or program context.
        must_keep = [
            "MBA / PGDM preferred.\n" + RICH_GOV_JD,
            "Preferred Qualifications:\n- MBA\nResponsibilities:\n" + RICH_GOV_JD,
            "Essential: Master's in Sociology, Public Policy, or MBA/PGDM.\n" + RICH_GOV_JD,
            "Manage a PGDM leadership programme for rural women.\n" + RICH_GOV_JD,
        ]
        for jd in must_keep:
            with self.subTest(jd=jd[:50]):
                job = score("PMU Lead — Rural Development", "PwC India", description=jd, applicants_n=10)
                self.assertIsNone(job["excluded"], f"Unexpectedly excluded for JD: {jd[:60]}")

    def test_experience_over_9_years_exclusion(self):
        # Should EXCLUDE when minimum required experience > 9 years.
        must_exclude = [
            "10+ years of experience in government advisory.\n" + RICH_GOV_JD,
            "Requires 10-15 years of relevant experience.\n" + RICH_GOV_JD,
            "Minimum 12 years experience (including 5 years in PMU).\n" + RICH_GOV_JD,
            "More than 9 years of experience in livelihoods.\n" + RICH_GOV_JD,
            "Over 9 years of experience in public health.\n" + RICH_GOV_JD,
            "Experience: 10+ years\n" + RICH_GOV_JD,
        ]
        for jd in must_exclude:
            with self.subTest(jd=jd[:50]):
                job = score("PMU Lead — Rural Development", "PwC India", description=jd, applicants_n=10)
                self.assertEqual(job["excluded"], "experience_over_limit")

        # Should KEEP when minimum required <= 9 years, degree-tiered, or org history.
        must_keep = [
            "8+ years of experience in government advisory.\n" + RICH_GOV_JD,
            "9+ years of experience in livelihoods.\n" + RICH_GOV_JD,
            "8-12 years of experience in public sector consulting.\n" + RICH_GOV_JD,
            "7-10 years experience in program management.\n" + RICH_GOV_JD,
            "Requires 7 years with a Master's or 10 years with a Bachelor's of experience.\n" + RICH_GOV_JD,
            "With over 25 years of history, our foundation drives impact. Requires 7+ years of experience.\n" + RICH_GOV_JD,
        ]
        for jd in must_keep:
            with self.subTest(jd=jd[:50]):
                job = score("PMU Lead — Rural Development", "PwC India", description=jd, applicants_n=10)
                self.assertIsNone(job["excluded"], f"Unexpectedly excluded for JD: {jd[:60]}")


class ReliefWebTests(unittest.TestCase):
    def test_unset_appname_does_not_call_http(self):
        class FailHttp:
            def post(self, *a, **k):
                raise AssertionError("HTTP must not be called when RELIEFWEB_APPNAME is unset")

        with patch.dict(os.environ, {"RELIEFWEB_APPNAME": ""}, clear=False):
            rows, status = reliefweb.scan(FailHttp(), 30)
        self.assertEqual(rows, [])
        self.assertEqual(status["state"], "not_configured")
        self.assertEqual(status["source"], "reliefweb")


class ZeroCreditRiskLeakageTests(unittest.TestCase):
    def test_no_credit_risk_residue_in_configs_or_site(self):
        forbidden = (r"ifrs\s*9", r"\bbasel\b", r"credit-risk-job-search", r"crjs-publish", r"crjs\.")
        targets = list((ROOT / "config").glob("*.json")) + [
            ROOT / "site" / "index.html",
            ROOT / "site" / "app.js",
            ROOT / "site" / "styles.css",
        ]
        for path in targets:
            text = path.read_text(encoding="utf-8").lower()
            for pat in forbidden:
                self.assertIsNone(re.search(pat, text), f"Forbidden pattern {pat!r} found in {path}")


class PipelineTests(unittest.TestCase):
    def setUp(self):
        from scanner import digest
        self.path_patch = patch.multiple(pipeline, DATA=Path(_tmp) / "data", ARCHIVE=Path(_tmp) / "state" / "archive.json")
        self.digest_patch = patch.object(digest, "DATA", Path(_tmp) / "data")
        self.path_patch.start()
        self.digest_patch.start()
        self.addCleanup(self.path_patch.stop)
        self.addCleanup(self.digest_patch.stop)
        for name in ("data", "state"):
            folder = Path(_tmp) / name
            if folder.exists():
                for f in folder.iterdir():
                    f.unlink()

    def test_dedup_generic_rescue_and_rescore_roundtrip(self):
        card_pmu = {
            "job_id": "101",
            "title": "PMU Lead — Rural Development & Livelihoods",
            "company": "PwC India",
            "company_slug": "pwc-india",
            "location": "New Delhi, Delhi, India",
            "posted_text": "3 hours ago",
            "posted_date": None,
            "badge": "",
            "url": "https://www.linkedin.com/jobs/view/101",
        }
        card_mgr_good = dict(card_pmu, job_id="102", title="Manager")
        card_mgr_unknown = dict(card_pmu, job_id="103", title="Senior Manager", company="Acme Corp")
        card_pm_ngo = dict(card_pmu, job_id="104", title="Program Manager", company="Aikyam Foundation")

        def fake_search(http, keywords, location, seconds, max_pages, budget, company_ids=None):
            if "PwC India" in keywords:
                return [card_pmu, card_mgr_good], {"state": "ok", "pages": 1, "returned": 2, "capped": False}
            if '"PMU" AND' in keywords:
                return [card_mgr_unknown, card_pm_ngo], {"state": "ok", "pages": 1, "returned": 2, "capped": False}
            return [], {"state": "ok", "pages": 1, "returned": 0, "capped": False}

        def fake_detail(http, jid):
            return {"description": RICH_GOV_JD, "applicants_n": 15, "applicants_text": "15 applicants"}

        with (
            patch.object(linkedin, "search", side_effect=fake_search),
            patch.object(linkedin, "fetch_detail", side_effect=fake_detail),
            patch.object(linkedin, "resolve_company_ids", return_value=[]),
            patch.object(ats, "scan_employer", return_value=([], {"state": "ok", "returned": 0})),
            patch.object(naukri, "canary", return_value=([], {"state": "interaction_required"})),
            patch.dict(os.environ, {"RELIEFWEB_APPNAME": ""}, clear=False),
            patch.object(sys, "argv", ["pipeline", "--max-queries", "2", "--no-secondary"]),
        ):
            pipeline.main()

        data = Path(os.environ["SIJS_DATA_DIR"])
        jobs = json.loads((data / "jobs.json").read_text(encoding="utf-8"))["jobs"]
        titles = {j["title"] for j in jobs}
        self.assertIn("PMU Lead — Rural Development & Livelihoods", titles)
        self.assertIn("Manager", titles)  # Phase 1 generic title rescued
        self.assertIn("Program Manager", titles)  # skill search, NGO outside the target list
        self.assertNotIn("Senior Manager", titles)  # bare grade at an unknown corporate is skipped before reading
        status = json.loads((data / "status.json").read_text(encoding="utf-8"))
        self.assertIn("Senior Manager · Acme Corp", status["skipped_titles"])
        self.assertEqual(status["sources"]["reliefweb"]["state"], "not_configured")

        # Offline rescore must preserve status counters and rescued generic role
        with patch.object(sys, "argv", ["pipeline", "--rescore"]):
            pipeline.main()
        rescored_jobs = json.loads((data / "jobs.json").read_text(encoding="utf-8"))["jobs"]
        self.assertEqual({j["title"] for j in rescored_jobs}, titles)

    def test_compact_and_rescore_preserves_qualification_exclusions(self):
        deg_card = {
            "job_id": "201",
            "title": "PMU Lead — Rural Development",
            "company": "PwC India",
            "company_slug": "pwc-india",
            "location": "New Delhi, Delhi, India",
            "posted_text": "3 hours ago",
            "posted_date": None,
            "badge": "",
            "url": "https://www.linkedin.com/jobs/view/201",
        }
        exp_card = dict(deg_card, job_id="202", title="Program Manager — Public Health")
        ok_card = dict(deg_card, job_id="203", title="Senior Manager — Livelihoods")

        def fake_search(http, keywords, location, seconds, max_pages, budget, company_ids=None):
            if "PwC India" in keywords:
                return [deg_card, exp_card, ok_card], {"state": "ok", "pages": 1, "returned": 3, "capped": False}
            return [], {"state": "ok", "pages": 1, "returned": 0, "capped": False}

        def fake_detail(http, jid):
            if jid == "201":
                return {"description": "Essential qualification: MBA required.\n" + RICH_GOV_JD, "applicants_n": 10}
            if jid == "202":
                return {"description": "12+ years of experience required in public health.\n" + RICH_HEALTH_JD, "applicants_n": 10}
            return {"description": "7+ years of experience required.\n" + RICH_GOV_JD, "applicants_n": 10}

        with (
            patch.object(linkedin, "search", side_effect=fake_search),
            patch.object(linkedin, "fetch_detail", side_effect=fake_detail),
            patch.object(linkedin, "resolve_company_ids", return_value=[]),
            patch.object(ats, "scan_employer", return_value=([], {"state": "ok", "returned": 0})),
            patch.object(naukri, "canary", return_value=([], {"state": "interaction_required"})),
            patch.dict(os.environ, {"RELIEFWEB_APPNAME": ""}, clear=False),
            patch.object(sys, "argv", ["pipeline", "--max-queries", "1", "--no-secondary"]),
        ):
            pipeline.main()

        with patch.object(sys, "argv", ["pipeline", "--rescore"]):
            pipeline.main()

        data = Path(os.environ["SIJS_DATA_DIR"])
        by_title = {j["title"]: j for j in json.loads((data / "jobs.json").read_text(encoding="utf-8"))["jobs"]}
        self.assertEqual(by_title["PMU Lead — Rural Development"]["excluded"], "required_degree")
        self.assertEqual(by_title["Program Manager — Public Health"]["excluded"], "experience_over_limit")
        self.assertIsNone(by_title["Senior Manager — Livelihoods"]["excluded"])

    def test_outdated_keyword_hits_are_read_again_once(self):
        now = common.iso(common.now_utc())
        src = {"platform": "linkedin", "job_id": "301", "url": "u", "via": ["S01"], "posted_at": now, "precision": "hour"}
        base = {"title": "Program Manager", "company": "Aikyam Foundation", "location": "Delhi, India", "assume_india": True,
                "first_seen": now, "last_seen": now, "skill_hits": {"core": ["Education"]}}
        archive = {"jobs": {"a": {**base, "id": "a", "sources": {"linkedin:301": src}},
                            "b": {**base, "id": "b", "title": "Java Developer", "sources": {"linkedin:302": dict(src, job_id="302")}}}}
        common.save_json(pipeline.ARCHIVE, archive)
        calls = []

        def fake_detail(http, jid):
            calls.append(jid)
            return {"description": RICH_GOV_JD, "industries": "Non-profit Organizations"}

        args = type("Args", (), {"max_details": 10})()
        with patch.object(linkedin, "fetch_detail", side_effect=fake_detail):
            scan = pipeline.Scan(args)
            for _ in range(2):
                scan.enrich(common.Budget(30))
                scan.compact()
        self.assertEqual(calls, ["301"])
        self.assertIn("Livelihoods", scan.archive["jobs"]["a"]["skill_hits"]["core"])

    def test_company_filter_takes_all_roles_at_development_employers(self):
        args = type("Args", (), {})()
        scan = pipeline.Scan(args)
        by_id = {e["id"]: e for e in EMPLOYERS["employers"]}
        self.assertEqual(scan.filtered_keywords(by_id["room-to-read"]), "")
        self.assertIn("public sector", scan.filtered_keywords(by_id["pwc-india"]))

    def test_digest_limits_one_family(self):
        from scanner.digest import diversify
        ranked = [{"family": "csr", "n": i} for i in range(6)] + [{"family": "health", "n": 6}, {"family": "mel", "n": 7}]
        self.assertEqual([j["n"] for j in diversify(ranked, 5, 3)], [0, 1, 2, 6, 7])
        self.assertEqual(len(diversify(ranked[:6], 5, 3)), 5)

    def test_read_shards_preserves_fresh_aggregator_guard(self):
        with tempfile.TemporaryDirectory() as td:
            shard_path = Path(td) / "shard-1.json"
            shard_path.write_text(
                json.dumps({
                    "schema": 1,
                    "guard": {"aborted": True, "cooled": True, "strikes": 5, "events": 12},
                    "started": "2026-12-20T10:00:00Z",
                    "requests": 42,
                    "queries": [{"id": "C01", "state": "ok"}],
                    "observations": [],
                }),
                encoding="utf-8",
            )
            with patch.object(sys, "argv", ["pipeline", "--rescore"]):
                parser_args = type("Args", (), {
                    "init": False, "rescore": False, "warm_company_ids": False, "max_queries": 0,
                    "max_details": 0, "no_secondary": True, "linkedin_minutes": 10, "detail_minutes": 5,
                    "ats_minutes": 5, "employer_start": 0, "employer_end": None, "skill_start": 0,
                    "skill_end": None, "linkedin_shard_out": None, "linkedin_shards_in": td,
                })()
                scan = pipeline.Scan(parser_args)
                scan.read_shards(td)
            self.assertFalse(scan.guard.aborted)
            self.assertTrue(scan.shard_aborted)
            self.assertEqual(scan.shard_throttle_events, 12)
            self.assertEqual(scan.li_http.requests, 42)


if __name__ == "__main__":
    unittest.main()
