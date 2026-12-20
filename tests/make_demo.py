"""Build a SYNTHETIC dataset for local UI checks. Never published: every listing here is invented.
Usage: python tests/make_demo.py <out_dir>"""
import os
import random
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
out = Path(sys.argv[1])
shutil.rmtree(out, ignore_errors=True)
shutil.copytree(ROOT / "site", out)
os.environ["SIJS_DATA_DIR"] = str(out / "data")
os.environ["SIJS_STATE_DIR"] = str(out / "_state")
sys.path.insert(0, str(ROOT))
from scanner import ats, linkedin, naukri, pipeline, reliefweb  # noqa: E402

random.seed(7)
RICH = (
    "Lead a state government PMU for rural development, livelihoods, skill development, and women entrepreneurship. "
    "Drive scheme convergence across ministries, brief IAS officials, manage SHG and FPO market linkages, and build "
    "MEL and MIS dashboards using Power BI and GenAI. Support RFP proposals, bid management, and CSR partnerships.\n" * 2
)
ROLES = [
    ("PMU Lead — Rural Development & Livelihoods", "PwC India", "New Delhi, Delhi, India", "3 hours ago", RICH),
    ("Program Manager — Public Health Systems", "PATH", "Dehradun, Uttarakhand, India", "5 hours ago", RICH),
    ("Senior Manager — Social Impact & Skilling", "Dalberg Advisors", "Mumbai, Maharashtra, India", "8 hours ago", RICH),
    ("Senior Associate — Government & Public Sector (PMU)", "PwC India", "Gurugram, Haryana, India", "6 hours ago", RICH),
    ("Consultant — Livelihoods", "Sattva Consulting", "Bengaluru, Karnataka, India", "10 hours ago", RICH),
    ("Fellowship Program Manager", "Piramal Foundation", "New Delhi, Delhi, India", "12 hours ago", RICH),
    ("CSR Manager — Education & Rural Development", "SBI Foundation", "Mumbai, Maharashtra, India", "1 day ago", RICH),
]


def card(i, r):
    return {
        "job_id": str(9000 + i),
        "title": r[0],
        "company": r[1],
        "company_slug": r[1].lower().replace(" ", "-"),
        "location": r[2],
        "posted_text": r[3],
        "posted_date": None,
        "badge": "Be an early applicant" if i % 2 == 0 else "",
        "url": f"https://www.linkedin.com/jobs/view/{9000 + i}",
    }


CARDS = [card(i, r) for i, r in enumerate(ROLES)]
DESC = {c["job_id"]: ROLES[i][4] for i, c in enumerate(CARDS)}


def fake_search(http, keywords, location, seconds, max_pages, budget, company_ids=None):
    if "PMU" in keywords:
        return [dict(c) for c in CARDS], {"state": "ok", "pages": 1, "returned": len(CARDS), "capped": False}
    return [], {"state": "ok", "pages": 1, "returned": 0, "capped": False}


def fake_detail(http, job_id):
    desc = DESC.get(str(job_id), "")
    n = random.choice([12, 24, 65])
    return {
        "description": desc,
        "applicants_n": n,
        "applicants_text": "Be among the first 25 applicants" if n <= 24 else f"{n} applicants",
        "seniority_level": "Mid-Senior level",
        "employment_type": "Full-time",
        "apply_url": f"https://careers.example.com/job/{job_id}",
    }


linkedin.search, linkedin.fetch_detail = fake_search, fake_detail
ats.scan_employer = lambda *a, **k: ([], {"state": "ok", "returned": 0})
reliefweb.scan = lambda *a, **k: ([], {"source": "reliefweb", "status": "not_configured", "state": "not_configured", "returned": 0})
naukri.canary = lambda http: ([], {"state": "interaction_required", "http": 406})
os.environ["SCAN_TRIGGER"] = "demo"
sys.argv = ["pipeline", "--max-details", "20", "--no-secondary"]
pipeline.main()
print("demo written to", out)
