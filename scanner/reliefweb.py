"""Optional ReliefWeb API v2 adapter.

ReliefWeb API v2 requires a pre-approved `appname` registered at
https://apidoc.reliefweb.int/. When RELIEFWEB_APPNAME is unset, this adapter
makes zero HTTP calls and reports an explicit `not_configured` coverage entry.
"""
from __future__ import annotations

import os
from datetime import timedelta

from .common import Budget, Http, clean_text, now_utc, parse_iso

API_BASE = "https://api.reliefweb.int/v2/jobs"


def _row_from_item(item: dict) -> dict | None:
    fields = item.get("fields") or {}
    jid = str(item.get("id") or "")
    title = (fields.get("title") or "").strip()
    if not jid or not title:
        return None
    sources = fields.get("source") or []
    company = sources[0].get("name", "") if sources else ""
    cities = fields.get("city") or []
    countries = fields.get("country") or []
    city_name = cities[0].get("name", "") if cities else ""
    country_name = countries[0].get("name", "India") if countries else "India"
    location = ", ".join(x for x in (city_name, country_name) if x)
    created = (fields.get("date") or {}).get("created")
    url = fields.get("url_alias") or fields.get("url") or f"https://reliefweb.int/job/{jid}"
    body = clean_text(fields.get("body") or fields.get("body-html") or "")
    return {
        "platform": "reliefweb",
        "job_id": jid,
        "title": title,
        "company": company,
        "location": location,
        "url": url,
        "posted_iso": created,
        "description": body[:8000],
    }


def scan(http: Http | None, window_hours: int, budget: Budget | None = None):
    """Fetch recent India jobs from ReliefWeb API v2 if RELIEFWEB_APPNAME is set."""
    appname = os.environ.get("RELIEFWEB_APPNAME", "").strip()
    if not appname:
        return [], {
            "source": "reliefweb",
            "status": "not_configured",
            "state": "not_configured",
            "returned": 0,
            "note": "Set repository variable RELIEFWEB_APPNAME after registering a free appname at apidoc.reliefweb.int",
        }
    if budget and budget.spent:
        return [], {
            "source": "reliefweb",
            "status": "skipped_budget",
            "state": "skipped_budget",
            "returned": 0,
        }
    cutoff = (now_utc() - timedelta(hours=window_hours)).strftime("%Y-%m-%dT%H:%M:%S+00:00")
    payload = {
        "limit": 100,
        "sort": ["date.created:desc"],
        "filter": {
            "operator": "AND",
            "conditions": [
                {"field": "country.name", "value": "India"},
                {"field": "date.created", "value": {"from": cutoff}},
            ],
        },
        "fields": {
            "include": ["title", "source.name", "city.name", "country.name", "date.created", "url", "url_alias", "body"]
        },
    }
    try:
        resp = http.post(f"{API_BASE}?appname={appname}", json=payload, headers={"Accept": "application/json"}, retries=1)
    except Exception as exc:
        return [], {
            "source": "reliefweb",
            "status": "error",
            "state": "error",
            "returned": 0,
            "error": f"{type(exc).__name__}: {exc}"[:160],
        }
    if resp.status_code != 200:
        return [], {
            "source": "reliefweb",
            "status": f"http_{resp.status_code}",
            "state": f"http_{resp.status_code}",
            "returned": 0,
        }
    try:
        data = resp.json().get("data") or []
    except ValueError:
        return [], {
            "source": "reliefweb",
            "status": "unexpected_response",
            "state": "unexpected_response",
            "returned": 0,
        }
    rows = []
    for item in data:
        row = _row_from_item(item)
        if row:
            rows.append(row)
    return rows, {
        "source": "reliefweb",
        "status": "ok",
        "state": "ok",
        "returned": len(rows),
        "window_hours": window_hours,
    }


def posted_from_row(row: dict):
    stamp = parse_iso(row.get("posted_iso"))
    if stamp:
        return stamp, stamp, stamp, "hour"
    return None
