"""Scoring, tiering, generic-title rescue, and exclusion rules.

Every threshold, weight, keyword bucket, and exclusion pattern comes from
config/scoring.json so the dashboard Logic tab displays the exact rules used.
"""
from __future__ import annotations

import hashlib
import json
import re

from .common import norm, norm_company

_CAREERS_SUFFIX = re.compile(r"\b(?:careers?|jobs|hiring|recruitment|official)\b")


def _rx(pattern: str):
    return re.compile(pattern, re.I)


class Scorer:
    def __init__(self, scoring: dict, employers: dict):
        self.cfg = scoring
        self.employers = {e["id"]: e for e in employers["employers"]}
        self.single, self.multi = {}, []
        for emp in employers["employers"]:
            target = self.employers[emp["same_as"]] if emp.get("same_as") else emp
            for alias in emp["aliases"]:
                key = norm(alias)
                if " " in key:
                    self.multi.append((re.compile(r"\b" + re.escape(key) + r"\b"), target))
                else:
                    self.single[key] = target

        role = scoring["role"]
        self.role_classes = [(name, role[name], [_rx(p) for p in role[name]["patterns"]]) for name in ("core", "strong", "adjacent")]
        self.domain_marker_rx = _rx(role["domain_marker"])
        self.marker_ignore_rx = _rx(role["marker_ignore"])
        self.transferable_rx = [_rx(p) for p in role["transferable"]["patterns"]]
        self.corporate_rx = [_rx(p) for p in role["corporate"]["patterns"]]
        self.corp_excl_rx = _rx(role["corporate"]["jd_exclusions"])
        self.families = [(f["id"], f["label"], _rx(f["pattern"])) for f in scoring["families"]]
        self.pure_play_cats = set(role.get("pure_play_categories", []))
        self.pure_play_ids = set(role.get("pure_play_consulting_ids", []))
        self.hard_anchor_rx = _rx(role["generic"]["hard_anchors"])
        self.jd_excl_rx = _rx(role["generic"]["jd_exclusions"])
        pre = scoring.get("prefilter") or {}
        self.generic_title_rx = _rx(pre["generic_title_pattern"]) if pre.get("generic_title_pattern") else None

        self.skill_groups = [
            (name, grp, [(label, _rx(pat)) for label, pat in grp["terms"].items()])
            for name, grp in scoring["skills"].items() if isinstance(grp, dict)
        ]

        sen = scoring["seniority"]
        self.levels = [(lvl, _rx(lvl["pattern"])) for lvl in sen["levels"]]
        self.overrides = [(_rx(o["pattern"]), o["level"]) for o in sen.get("overrides", [])]

        loc = scoring["location"]
        self.cities = []
        for group in ("primary", "secondary"):
            for city, pattern in loc[group]["cities"].items():
                self.cities.append((city, group, loc[group]["points"], _rx(pattern)))
        self.remote_rx = _rx(loc["remote"]["pattern"])
        self.india_rx = _rx(loc["other_india"]["pattern"])
        self.foreign_rx = _rx(loc["foreign_pattern"]) if loc.get("foreign_pattern") else None

        self.exclusions = [
            (x, _rx(x["title"]), _rx(x["unless_title"]) if x.get("unless_title") else None)
            for x in scoring["exclusions"] if x.get("title")
        ]

        emp_cfg = scoring["employer"]
        self.sector_rx = _rx(emp_cfg["sector_hint"])
        self.sector_company_rx = _rx(emp_cfg["sector_company_pattern"])
        self.sector_industry_rx = _rx(emp_cfg["sector_industries"])
        self.sector_tiers = set(emp_cfg.get("sector_tiers", []))
        self.tier1_tiers = set(emp_cfg.get("tier1_tiers", []))
        self.tier_caps = emp_cfg.get("tier_caps") or {}
        self.require_target_employer = bool(emp_cfg.get("require_target_employer", False))
        self.unlisted_sector_cap = int(emp_cfg.get("unlisted_sector_cap", 100))
        self.unlisted_other_cap = int(emp_cfg.get("unlisted_other_cap", 100))
        self.staffing_rx = _rx(emp_cfg["staffing_agency_pattern"]) if emp_cfg.get("staffing_agency_pattern") else None

        qr = scoring.get("qualification_rules") or {}
        self.max_exp_years = float(qr.get("max_min_experience_years", 9)) if qr else None
        self.junior_exp_years = float(qr.get("junior_max_experience_years", 0))
        self.min_salary_lpa = float(qr["min_salary_lpa"]) if qr.get("min_salary_lpa") is not None else None
        self.restricted_deg_rx = _rx(qr["restricted_degrees"]) if qr.get("restricted_degrees") else None
        self.essential_cue_rx = _rx(qr["essential_cues"]) if qr.get("essential_cues") else None
        self.preferred_cue_rx = _rx(qr["preferred_cues"]) if qr.get("preferred_cues") else None
        self.alt_deg_rx = _rx(qr["alternative_degrees"]) if qr.get("alternative_degrees") else None
        self.prog_ctx_ignore_rx = _rx(qr["program_context_ignore"]) if qr.get("program_context_ignore") else None
        self.tech_tools_rx = _rx(qr["technical_tools"]) if qr.get("technical_tools") else None
        self.tech_r_rx = _rx(qr["technical_r_context"]) if qr.get("technical_r_context") else None
        self.tech_bi_rx = _rx(qr["technical_bi_required"]) if qr.get("technical_bi_required") else None
        self.risk_jd_rx = _rx(qr["risk_jd_pattern"]) if qr.get("risk_jd_pattern") else None
        self.foreign_mkt_rx = _rx(qr["foreign_market_regions"]) if qr.get("foreign_market_regions") else None
        self.foreign_mkt_exp_rx = _rx(qr["foreign_market_exp_cues"]) if qr.get("foreign_market_exp_cues") else None
        self.foreign_mkt_ignore_rx = _rx(qr["foreign_market_ignore"]) if qr.get("foreign_market_ignore") else None
        self._foreign_mkt_strict_rx = _rx(r"\b(?:mandatory|must[\s-]?have|minimum\s+\d+\+?\s*(?:years?|yrs?))\b")
        self._foreign_mkt_explicit_rx = _rx(
            r"(?:mandatory|must\s+have|required|essential|minimum\s+\d+\+?\s*(?:years?|yrs?))[^.;\n]{0,35}"
            r"experience\s+(?:in|with|across)\s+(?:the\s+)?"
            r"(us|usa|united\s+states|north\s+america|canada|uk|united\s+kingdom|europe|emea|australia|middle\s+east|africa|overseas|abroad|outside\s+india)\b"
        )

        self._sal_ignore_rx = _rx(
            r"\b(?:grants?|fundrais\w*|funding|project\s+budget|program(?:me)?\s+budget|csr\s+budget|csr\s+spend|"
            r"corpus|turnover|revenue|portfolio|disburs\w*|mobiliz\w*|mobils\w*|raised|outlay|allocation|crores?|\bcr\b)\b"
        )
        self._sal_cue_rx = _rx(
            r"\b(?:salary|ctc|compensation|remuneration|package|stipend|per\s+annum|p\.?a\.?|annually|\blpa\b|l\.?p\.?a\.?|"
            r"per\s+month|p\.?m\.?|monthly|take[\s-]?home|fixed\s+pay|gross\s+salary)\b|/\s*(?:yr|year|month|mo)\b"
        )
        self._sal_lpa_range_rx = _rx(
            r"(?:₹|rs\.?|inr)?\s*(\d+(?:\.\d+)?)\s*(?:lpa|lakhs?|lacs?|l)?\s*(?:-|–|—|to)\s*"
            r"(?:₹|rs\.?|inr)?\s*(\d+(?:\.\d+)?)\s*(?:lpa|l\.?p\.?a\.?|lakhs?|lacs?|l\b)"
        )
        self._sal_lpa_single_rx = _rx(
            r"(?:₹|rs\.?|inr)?\s*(\d+(?:\.\d+)?)\s*(?:lpa|l\.?p\.?a\.?|lakhs?\s*(?:p\.?a\.?|per\s+annum|/\s*yr|/\s*year|annually)|"
            r"lacs?\s*(?:p\.?a\.?|per\s+annum|/\s*yr|/\s*year|annually)|l\s*(?:/\s*yr|/\s*year|p\.?a\.?))"
        )
        self._sal_monthly_rx = _rx(
            r"(?:₹|rs\.?|inr)?\s*(\d[\d,]*(?:\.\d+)?)\s*(k|lakhs?|lacs?)?\s*"
            r"(?:(?:-|–|—|to)\s*(?:₹|rs\.?|inr)?\s*(\d[\d,]*(?:\.\d+)?)\s*(k|lakhs?|lacs?)?\s*)?"
            r"(?:per\s+month|p\.?m\.?|/\s*month|/\s*mo\b|monthly)"
        )
        self._sal_inr_annual_rx = _rx(
            r"(?:₹|rs\.?|inr)\s*(\d[\d,]{4,})\s*(?:(?:-|–|—|to)\s*(?:₹|rs\.?|inr)?\s*(\d[\d,]{4,}))?\s*"
            r"(?:per\s+annum|p\.?a\.?|/\s*yr|/\s*year|annually)?"
        )

        self._sec_preferred_rx = _rx(r"\b(?:preferred|desirable|good[\s-]?to[\s-]?have|nice[\s-]?to[\s-]?have)\b")
        self._sec_essential_rx = _rx(r"\b(?:essential|must[\s-]?have|mandatory|qualifications?|education|eligibility|requirements?)\b")
        self._sec_exp_rx = _rx(r"\b(?:experience|qualifications?|requirements?|eligibility|who\s+you\s+are|what\s+you\s+bring|skills?)\b")
        self._sec_other_rx = _rx(r"\b(?:responsibilit|about\s+(?:the\s+)?(?:role|us|company|organization)|deliverables?|what\s+you\s+will)\b")
        self._org_history_rx = _rx(
            r"\b(?:our\s+(?:organization|firm|foundation|company|team)|we\s+have\s+been|founded|established|"
            r"three\s+decades|years?\s+of\s+(?:legacy|heritage|history|existence|presence|impact|excellence|operations))\b"
        )
        self._exp_words = {
            "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
            "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14,
            "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20,
        }
        self._exp_word_rx = _rx(
            r"\b(one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|"
            r"fifteen|sixteen|seventeen|eighteen|nineteen|twenty)\s*(?:\(\s*(\d+)\s*\))?\s*(?:\+)?\s*(?:years?|yrs?)\b"
        )
        self._exp_ctx_rx = _rx(r"\b(?:experience|exp\.?|post[\s-]?qualification|working|work\s+history|track\s+record)\b")
        self._exp_gt_rx = _rx(r"(?:more\s+than|over|above|>)\s*(\d+(?:\.\d+)?)\s*(?:\+)?\s*(?:years?|yrs?)")
        self._exp_range_rx = _rx(r"(?<!\d)(\d+)\s*(?:-|–|—|to)\s*(\d+)\s*(?:\+)?\s*(?:years?|yrs?)")
        self._exp_min_rx = _rx(
            r"(?:minimum(?:\s+of)?|min\.?|at\s+least)?\s*(?<!\d)(\d+)\s*(?:\+)?\s*(?:years?|yrs?)'?\s*"
            r"(?:or\s+more\s+)?(?:of\s+)?(?:[\w/,&-]+\s+){0,6}(?:experience|exp\b)"
        )
        self._exp_label_rx = _rx(
            r"(?:experience|exp\.?)\s*(?:of\s+|[:\-–]\s*)(?:minimum\s+(?:of\s+)?|min\.?\s+|at\s+least\s+)?(\d+)\s*(?:\+)?\s*(?:years?|yrs?)"
        )
        self._exp_bare_rx = _rx(
            r"(?:minimum(?:\s+of)?|min\.?|at\s+least)?\s*(?<!\d)(\d+)\s*(?:\+)?\s*(?:years?|yrs?)\b"
        )
        self._exp_masters_tier_rx = _rx(
            r"(?:(\d+)\s*(?:\+)?\s*(?:years?|yrs?)[^.;\n]{0,30}master'?s|master'?s[^.;\n]{0,30}(\d+)\s*(?:\+)?\s*(?:years?|yrs?))"
        )
        self._exp_bachelors_tier_rx = _rx(r"\bbachelor'?s\b")
        # Archived roles keep keyword hits, not the description. This fingerprint tells the pipeline which of
        # those hits were made with an older dictionary, so recent ones can be read again.
        evidence = [scoring["skills"], role["generic"]["hard_anchors"], role["generic"]["jd_exclusions"],
                    role["corporate"]["jd_exclusions"], qr]
        self.evidence_rev = hashlib.sha1(json.dumps(evidence, sort_keys=True).encode("utf-8")).hexdigest()[:8]

    # ------------------------------------------------------------ employer
    def match_employer(self, company: str):
        full = norm(company)
        if not full:
            return None
        plain = re.sub(r"\s+", " ", _CAREERS_SUFFIX.sub(" ", full)).strip()  # "UNDP Careers" is UNDP
        hit = self.single.get(full) or self.single.get(plain) or self.single.get(norm_company(plain))
        if hit:
            return hit
        for rx, emp in self.multi:
            if rx.search(full):
                return emp
        return None

    # ------------------------------------------------------------ location
    def locate(self, location: str, assume_india: bool):
        text = location or ""
        found = [(city, group, pts) for city, group, pts, rx in self.cities if rx.search(text)]
        if found:
            best = max(found, key=lambda f: f[2])
            return {"city": best[0], "cities": [f[0] for f in found], "group": best[1], "points": best[2], "india": True}
        loc = self.cfg["location"]
        india = bool(self.india_rx.search(text))
        if self.foreign_rx and self.foreign_rx.search(text) and not india:
            return {"city": "Outside India", "cities": [], "group": "none", "points": 0, "india": False}
        if self.remote_rx.search(text) and (india or assume_india):
            return {"city": "Remote / hybrid", "cities": ["Remote / hybrid"], "group": "remote", "points": loc["remote"]["points"], "india": True}
        if india or assume_india:
            return {"city": "Other India", "cities": ["Other India"], "group": "other", "points": loc["other_india"]["points"], "india": True}
        return {"city": "Outside India", "cities": [], "group": "none", "points": 0, "india": False}

    # ------------------------------------------------------------ pieces
    def is_pure_play(self, emp) -> bool:
        return bool(emp and (emp.get("category") in self.pure_play_cats or emp.get("id") in self.pure_play_ids))

    def is_dev_sector(self, company: str, emp=None, industries: str = "") -> bool:
        """Development, public or non-profit employer from the curated target list."""
        if self.is_pure_play(emp) or (emp and emp.get("tier") in self.sector_tiers):
            return True
        if emp or self.require_target_employer:
            return False
        return bool(self.sector_company_rx.search(company or "") or self.sector_industry_rx.search(industries or ""))

    def has_domain_marker(self, title: str) -> bool:
        """A development/public-sector word in the title, ignoring look-alikes such as 'business development'."""
        return bool(self.domain_marker_rx.search(self.marker_ignore_rx.sub(" ", title or "")))

    def role_fit(self, title: str, emp=None, sector: bool = False):
        """(class name, class config) for a title, or (None, None).

        A title naming the domain, or any listed title at a development-sector employer, is classed directly.
        Function-only titles elsewhere ("Program Manager", "Transformation Lead") are 'transferable': they pass
        only if the description supplies the context. Bare grades are 'generic' at known employers only.
        """
        low, raw = norm(title), (title or "").lower()
        sector = sector or self.is_pure_play(emp)
        if sector or self.has_domain_marker(title):
            for name, cfg, patterns in self.role_classes:
                if any(p.search(raw) or p.search(low) for p in patterns):
                    return name, cfg
        if any(p.search(raw) for p in self.transferable_rx) or self.is_corporate_title(title):
            return "transferable", self.cfg["role"]["transferable"]
        if (emp or sector) and self.is_generic_title(title, any_length=sector):
            return "generic", self.cfg["role"]["generic"]
        return None, None

    def is_corporate_title(self, title: str) -> bool:
        return any(p.search(title or "") for p in self.corporate_rx)

    def family(self, title: str) -> str:
        """Role family shown on the dashboard. First match wins; the order is in config."""
        return next((fid for fid, _, rx in self.families if rx.search(title or "")), self.families[-1][0])

    def read_priority(self, job: dict):
        """How much a listing deserves a description read; None when reading cannot change the outcome."""
        title, emp = job.get("title", ""), self.match_employer(job.get("company", ""))
        if self.require_target_employer and not emp:
            return None
        if job.get("easy_apply") is True:
            return None
        if self.title_exclusion(title, emp) or not self.locate(job.get("location", ""), job.get("assume_india", False))["india"]:
            return None
        sector = self.is_dev_sector(job.get("company", ""), emp, job.get("industries") or "")
        cls = self.role_fit(title, emp, sector)[0] or ("generic" if job.get("generic_candidate") and emp else None)
        if not cls:
            return None
        points = {"core": 30, "strong": 26, "adjacent": 20, "transferable": 14, "generic": 12}[cls]
        emp_bonus = self.cfg["employer"]["tier_points"].get(emp["tier"], 10) if emp else 0
        return points + emp_bonus + (6 if self.has_domain_marker(title) else 0)

    def skills(self, text: str):
        matched, points = {}, 0
        for name, grp, terms in self.skill_groups:
            hits = [label for label, rx in terms if rx.search(text)]
            matched[name] = hits
            points += min(grp["cap"], len(hits) * grp["each"])
        return points, matched

    def generic_evidence(self, text: str) -> dict:
        return {
            "has_anchor": bool(self.hard_anchor_rx.search(text or "")),
            "has_jd_excl": bool(self.jd_excl_rx.search(text or "")),
            "has_corp_excl": bool(self.corp_excl_rx.search(text or "")),
        }

    def check_required_degree(self, text: str) -> bool:
        """True if PGDM, MBA, BSc, or BCA is required as essential/must-have without accepted alternatives."""
        if not self.restricted_deg_rx:
            return False
        section = "other"
        for raw_line in (text or "").splitlines():
            line = raw_line.strip()
            if not line:
                continue
            low_line = line.lower()
            is_heading = len(line) <= 90 and (line.endswith(":") or len(line.split()) <= 6)
            if is_heading:
                if self._sec_preferred_rx.search(low_line):
                    section = "preferred"
                elif self._sec_essential_rx.search(low_line):
                    section = "essential"
                elif self._sec_other_rx.search(low_line):
                    section = "other"
            clauses = re.split(r";|\.\s+", line)
            for clause in clauses:
                c = clause.strip()
                if not c or not self.restricted_deg_rx.search(c):
                    continue
                has_essential = bool(self.essential_cue_rx and self.essential_cue_rx.search(c))
                if self.prog_ctx_ignore_rx and self.prog_ctx_ignore_rx.search(c) and not has_essential:
                    continue
                has_preferred = bool(self.preferred_cue_rx and self.preferred_cue_rx.search(c))
                if has_preferred or (section == "preferred" and not has_essential):
                    continue
                if self.alt_deg_rx and self.alt_deg_rx.search(c):
                    continue
                if has_essential or section == "essential":
                    return True
        return False

    def extract_experience(self, text: str) -> tuple[float | None, float | None, str | None]:
        """Return (min_years, max_years, display_label) for the binding experience requirement."""
        found: list[tuple[float, float | None, str]] = []
        section = "other"
        for raw_line in (text or "").splitlines():
            line = raw_line.strip()
            if not line:
                continue
            low_line = line.lower()
            is_heading = len(line) <= 90 and (line.endswith(":") or len(line.split()) <= 6)
            if is_heading:
                if self._sec_preferred_rx.search(low_line):
                    section = "preferred"
                elif self._sec_exp_rx.search(low_line):
                    section = "experience"
                elif self._sec_other_rx.search(low_line):
                    section = "other"
            for clause in re.split(r";|\.\s+", line):
                c = clause.strip()
                if not c or self._org_history_rx.search(c):
                    continue
                has_essential = bool(self.essential_cue_rx and self.essential_cue_rx.search(c))
                has_preferred = bool(self.preferred_cue_rx and self.preferred_cue_rx.search(c))
                if (has_preferred or section == "preferred") and not has_essential:
                    continue
                has_ctx = bool(self._exp_ctx_rx.search(c))
                in_exp_section = section == "experience"
                if not has_ctx and not in_exp_section:
                    continue

                # Handle degree-tiered alternatives like "7 years with a Master's, or 10 years with a Bachelor's".
                m_tier = self._exp_masters_tier_rx.search(c)
                if m_tier and self._exp_bachelors_tier_rx.search(c):
                    m_val = float(m_tier.group(1) or m_tier.group(2))
                    if 0 < m_val <= 30:
                        found.append((m_val, None, f"{m_val:g}+ yrs"))
                        continue

                # Convert written numbers ("twelve (12) years", "fifteen years") into numeric text.
                c_norm = self._exp_word_rx.sub(
                    lambda m: f"{m.group(2) or self._exp_words[m.group(1).lower()]} years", c
                )

                clause_vals: list[tuple[float, float | None, str]] = []
                consumed: list[tuple[int, int]] = []
                for m in self._exp_gt_rx.finditer(c_norm):
                    val = float(m.group(1))
                    if 0 < val <= 30:
                        clause_vals.append((val + 0.1, None, f">{val:g} yrs"))
                        consumed.append(m.span())
                for m in self._exp_range_rx.finditer(c_norm):
                    if any(not (m.end() <= s or m.start() >= e) for s, e in consumed):
                        continue
                    lo, hi = float(m.group(1)), float(m.group(2))
                    if 0 < lo <= hi <= 30:
                        clause_vals.append((lo, hi, f"{lo:g}–{hi:g} yrs"))
                        consumed.append(m.span())
                for rx in (self._exp_min_rx, self._exp_label_rx):
                    for m in rx.finditer(c_norm):
                        if any(not (m.end() <= s or m.start() >= e) for s, e in consumed):
                            continue
                        val = float(m.group(1))
                        if 0 < val <= 30:
                            clause_vals.append((val, None, f"{val:g}+ yrs"))
                            consumed.append(m.span())
                if not clause_vals and in_exp_section and not has_ctx:
                    for m in self._exp_bare_rx.finditer(c_norm):
                        if any(not (m.end() <= s or m.start() >= e) for s, e in consumed):
                            continue
                        val = float(m.group(1))
                        if 0 < val <= 30:
                            clause_vals.append((val, None, f"{val:g}+ yrs"))
                            consumed.append(m.span())
                if clause_vals:
                    found.extend(clause_vals)
        if not found:
            return None, None, None
        return max(found, key=lambda x: x[0])

    def min_required_experience(self, text: str) -> float | None:
        """Return the highest required minimum experience (in years), or None if unstated."""
        return self.extract_experience(text)[0]

    def check_foreign_market_experience(self, text: str) -> str | None:
        """Return matched foreign market phrase if JD requires mandatory outside-India market experience."""
        if not self.foreign_mkt_rx:
            return None
        section = "other"
        for raw_line in (text or "").splitlines():
            line = raw_line.strip()
            if not line:
                continue
            low_line = line.lower()
            is_heading = len(line) <= 90 and (line.endswith(":") or len(line.split()) <= 6)
            if is_heading:
                if self._sec_preferred_rx.search(low_line):
                    section = "preferred"
                elif self._sec_essential_rx.search(low_line):
                    section = "essential"
                elif self._sec_other_rx.search(low_line):
                    section = "other"
            for clause in re.split(r";|\.\s+", line):
                c = clause.strip()
                if not c:
                    continue
                has_essential = bool(self.essential_cue_rx and self.essential_cue_rx.search(c))
                has_preferred = bool(self.preferred_cue_rx and self.preferred_cue_rx.search(c))
                if (has_preferred or section == "preferred") and not has_essential:
                    continue
                m_explicit = self._foreign_mkt_explicit_rx.search(c)
                if m_explicit and not (self.foreign_mkt_ignore_rx and self.foreign_mkt_ignore_rx.search(c) and not self._foreign_mkt_strict_rx.search(c)):
                    return re.sub(r"\s+", " ", m_explicit.group(0).strip().lower())
                m_reg = self.foreign_mkt_rx.search(c)
                if not m_reg:
                    continue
                if self.foreign_mkt_ignore_rx and self.foreign_mkt_ignore_rx.search(c) and not self._foreign_mkt_strict_rx.search(c):
                    continue
                if self.foreign_mkt_exp_rx and self.foreign_mkt_exp_rx.search(c):
                    return re.sub(r"\s+", " ", m_reg.group(0).strip().lower())
        return None

    def max_stated_salary_lpa(self, text: str) -> float | None:
        """Return the highest stated annual compensation upper bound in INR LPA, or None if unstated."""
        found: list[float] = []
        for raw_line in (text or "").splitlines():
            for clause in re.split(r";|\.\s+", raw_line):
                c = clause.strip()
                if not c or self._sal_ignore_rx.search(c) or not self._sal_cue_rx.search(c):
                    continue
                is_monthly = bool(re.search(r"per\s+month|p\.?m\.?|/\s*month|/\s*mo\b|monthly", c, re.I))
                if is_monthly:
                    for m in self._sal_monthly_rx.finditer(c):
                        hi_str = m.group(3) or m.group(1)
                        unit = (m.group(4) or m.group(2) or "").lower()
                        num = float(hi_str.replace(",", ""))
                        if unit == "k":
                            lpa = (num * 1000 * 12) / 100_000
                        elif "lakh" in unit or "lac" in unit:
                            lpa = num * 12
                        else:
                            lpa = (num * 12) / 100_000
                        if 0.5 <= lpa <= 200.0:
                            found.append(round(lpa, 2))
                    continue
                matched_lpa = False
                for m in self._sal_lpa_range_rx.finditer(c):
                    hi = float(m.group(2))
                    if 1.0 <= hi <= 200.0:
                        found.append(hi)
                        matched_lpa = True
                if not matched_lpa:
                    for m in self._sal_lpa_single_rx.finditer(c):
                        val = float(m.group(1))
                        if 1.0 <= val <= 200.0:
                            found.append(val)
                            matched_lpa = True
                if not matched_lpa:
                    for m in self._sal_inr_annual_rx.finditer(c):
                        hi_str = m.group(2) or m.group(1)
                        lpa = float(hi_str.replace(",", "")) / 100_000
                        if 1.0 <= lpa <= 200.0:
                            found.append(round(lpa, 2))
        return max(found) if found else None

    def check_technical_profile(self, text: str) -> list[str]:
        """Return matched technical tools or risk-management JD markers, empty if clean."""
        hits: list[str] = []
        t = text or ""
        for rx in (self.tech_tools_rx, self.tech_r_rx, self.tech_bi_rx, self.risk_jd_rx):
            if rx:
                for m in rx.finditer(t):
                    tok = re.sub(r"\s+", " ", m.group(0).strip().lower())
                    if tok not in hits:
                        hits.append(tok)
        return hits[:8]

    def jd_qualification_checks(self, text: str) -> dict:
        min_exp, max_exp, exp_label = self.extract_experience(text)
        return {
            "required_degree": self.check_required_degree(text),
            "min_experience_years": min_exp,
            "max_experience_years": max_exp,
            "experience_text": exp_label,
            "max_salary_lpa": self.max_stated_salary_lpa(text),
            "technical_tools": self.check_technical_profile(text),
            "foreign_market": self.check_foreign_market_experience(text),
        }

    def seniority(self, title: str):
        low = (title or "").lower()
        for rx, index in self.overrides:
            if rx.search(low):
                return self.levels[index][0]
        for level, rx in self.levels:
            if rx.search(low):
                return level
        return None

    def freshness(self, age_hours, applicants):
        cfg = self.cfg["freshness"]
        pts = cfg["unknown_age_points"]
        if age_hours is not None:
            pts = next((b["points"] for b in cfg["age_points"] if age_hours <= b["max_hours"]), 0)
        bonus = cfg["unknown_applicant_points"]
        if applicants is not None:
            bonus = next((b["points"] for b in cfg["applicant_points"] if applicants <= b["max"]), 0)
        return min(self.cfg["weights"]["freshness"], pts + bonus)

    # ------------------------------------------------------------ main
    def title_exclusion(self, title: str, emp):
        low = (title or "").lower()
        for rule, rx, unless in self.exclusions:
            if not rx.search(low):
                continue
            if unless and unless.search(low):
                continue
            return rule["id"]
        return None

    def score(self, job: dict, age_hours=None):
        """Mutates and returns job with employer, location and score fields."""
        cfg, w = self.cfg, self.cfg["weights"]
        emp = self.match_employer(job.get("company", ""))
        title = job.get("title", "")
        desc = job.get("description") or ""
        place = self.locate(job.get("location", ""), job.get("assume_india", False))
        job.update(
            employer_id=emp["id"] if emp else None,
            category=emp["category"] if emp else None,
            tier=emp["tier"] if emp else None,
            city=place["city"],
            cities=place["cities"],
            city_group=place["group"],
        )

        sector = self.is_dev_sector(job.get("company", ""), emp, job.get("industries") or "")
        job["dev_sector"], job["family"] = sector, self.family(title)

        # Title-only exclusions run before role classification so excluded grades/roles
        # are reported honestly instead of being silently dropped as "irrelevant".
        title_excl = self.title_exclusion(title, emp)
        cls, role_cfg = self.role_fit(title, emp, sector)
        if not cls and job.get("generic_candidate"):
            cls, role_cfg = "generic", cfg["role"]["generic"]
        if not cls:
            return self._reject(job, title_excl or "irrelevant")

        stored = job.get("skill_hits")
        if stored and len(desc) < 200:
            # Hits recorded under a label that no longer exists came from a rule that was dropped or tightened.
            matched = {name: [label for label, _ in terms if label in stored.get(name, [])] for name, _, terms in self.skill_groups}
            skill_pts = sum(min(grp["cap"], len(matched[name]) * grp["each"]) for name, grp, _ in self.skill_groups)
            gen_check = job.get("generic_check") or {}
            stored_qc = job.get("qual_check") or {}
            fallback_qc = self.jd_qualification_checks(title + "\n" + (job.get("excerpt") or ""))
            qual_check = {k: (stored_qc[k] if k in stored_qc else fallback_qc[k]) for k in fallback_qc}
            if qual_check.get("experience_text") is None and qual_check.get("min_experience_years") is not None:
                mv = qual_check["min_experience_years"]
                qual_check["experience_text"] = f">{int(mv)} yrs" if (mv % 1) > 0 else f"{mv:g}+ yrs"
        else:
            full_text = title + "\n" + desc
            skill_pts, matched = self.skills(full_text)
            gen_check = self.generic_evidence(full_text)
            qual_check = self.jd_qualification_checks(full_text)
        core_hits = len(matched.get("core", []))
        read = bool(stored) or len(desc) >= 200

        if cls in ("generic", "transferable"):
            if not read:
                return self._reject(job, title_excl or "pending_description")
            clean = not gen_check.get("has_jd_excl")
            if sector:
                enough = core_hits >= role_cfg["min_core_hits_sector"]
            else:
                enough = clean and bool(gen_check.get("has_anchor")) and core_hits >= role_cfg["min_core_hits"]
            if not enough:
                return self._reject(job, title_excl or "irrelevant")

        role_pts, cap, boosted = role_cfg["points"], role_cfg.get("cap", 100), False
        if role_cfg.get("boost_core_hits") and core_hits >= role_cfg["boost_core_hits"]:
            role_pts, cap, boosted = role_cfg["boost_points"], role_cfg["boost_cap"], True
        if cls == "generic" and core_hits < role_cfg["min_core_hits"]:
            role_pts, cap = role_cfg["points_thin"], role_cfg["cap_thin"]  # sector employer, little stated scope

        title_only = len(desc) < 200 and not stored
        if title_only:
            skill_pts = round(w["skills"] * cfg["skills"]["title_only_scale"] * role_pts / w["role"])
        skill_pts = min(w["skills"], skill_pts)

        if emp:
            emp_pts = emp.get("points") or cfg["employer"]["tier_points"].get(emp["tier"], 10)
        elif sector:
            emp_pts = cfg["employer"]["dev_sector"]
        else:
            emp_pts = (
                cfg["employer"]["non_target_sector"]
                if self.sector_rx.search(job.get("company", "") + " " + (job.get("industries") or ""))
                else cfg["employer"]["non_target_other"]
            )

        level = self.seniority(title)
        tier1_firm = bool(emp and emp["tier"] in self.tier1_tiers)
        if level:
            sen_pts, sen_label, sen_cap = level["points"], level["label"], level.get("cap", 100)
        else:
            sen_pts, sen_label, sen_cap = cfg["seniority"]["unknown_points"], "Not stated", cfg["seniority"]["unknown_cap"]
        if emp:
            tier_cap = self.tier_caps.get(emp["tier"], 100)
        elif sector or self.sector_rx.search(job.get("company", "") + " " + (job.get("industries") or "")):
            tier_cap = self.unlisted_sector_cap
        else:
            tier_cap = self.unlisted_other_cap
        cap = min(cap, sen_cap, tier_cap)

        base = role_pts + skill_pts + emp_pts + sen_pts + place["points"]
        fresh = self.freshness(age_hours, job.get("applicants_n"))
        total = min(cap, base + fresh)

        excluded = None
        if job.get("easy_apply") is True:
            excluded = "easy_apply"
        if not excluded and not emp and self.staffing_rx and self.staffing_rx.search(job.get("company", "")):
            excluded = "staffing_agency"
        if not excluded and self.require_target_employer and not emp:
            excluded = "non_target_employer"
        if not excluded and not place["india"]:
            excluded = "non_india"
        if not excluded:
            excluded = title_excl
        if not excluded and qual_check.get("technical_tools"):
            excluded = "technical_profile"
        if not excluded and qual_check.get("foreign_market"):
            excluded = "foreign_market_experience"
        if (
            not excluded
            and self.min_salary_lpa is not None
            and qual_check.get("max_salary_lpa") is not None
            and qual_check["max_salary_lpa"] < self.min_salary_lpa
        ):
            excluded = "salary_below_min"
        if not excluded and qual_check.get("required_degree"):
            excluded = "required_degree"
        if (
            not excluded
            and self.max_exp_years is not None
            and qual_check.get("min_experience_years") is not None
            and qual_check["min_experience_years"] > self.max_exp_years
        ):
            excluded = "experience_over_limit"
        if not excluded and read and not sector and cls in ("core", "strong", "adjacent"):
            # A domain word in the title is a claim; the description has to back it up.
            if core_hits < (role_cfg["context_core_hits"] if cls == "adjacent" else 1):
                excluded = "no_domain_context"
        if not excluded and level and level.get("tier1_only") and not tier1_firm:
            asked = qual_check.get("min_experience_years")
            entry_level = asked is not None and asked <= self.junior_exp_years
            if entry_level or not (sector and level.get("sector_ok")):
                excluded = "junior_grade"
        if not excluded and total < cfg["threshold"]:
            excluded = "below_threshold"

        job["score"] = {
            "total": total,
            "base": base,
            "cap": cap,
            "role": role_pts,
            "skills": skill_pts,
            "employer": emp_pts,
            "seniority": sen_pts,
            "location": place["points"],
            "fresh": fresh,
            "role_class": role_cfg["label"] + (" (strong domain context)" if boosted else ""),
            "seniority_label": sen_label,
            "title_only": title_only,
        }
        job["matched"] = matched
        job["excluded"] = excluded
        job["band"] = self.band(total) if not excluded else None
        job["experience_text"] = qual_check.get("experience_text")
        job["min_experience_years"] = qual_check.get("min_experience_years")
        return job

    @staticmethod
    def _reject(job, reason):
        job.update(score=None, excluded=reason, band=None)
        return job

    def is_generic_title(self, title: str, any_length: bool = False) -> bool:
        """A bare management/consulting grade such as 'Manager' or 'Senior Associate'."""
        words = re.sub(r"[^a-z ]+", " ", (title or "").lower()).split()
        max_w = self.cfg["role"]["generic"]["max_words"]
        if not words or (len(words) > max_w and not any_length):
            return False
        if self.generic_title_rx and self.generic_title_rx.search(title or ""):
            return True
        return self.seniority(title) is not None

    def band(self, total):
        for band in self.cfg["bands"]:
            if total >= band["min"]:
                return band["label"]
        return None
