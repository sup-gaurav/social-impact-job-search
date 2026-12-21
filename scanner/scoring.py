"""Scoring, tiering, generic-title rescue, and exclusion rules.

Every threshold, weight, keyword bucket, and exclusion pattern comes from
config/scoring.json so the dashboard Logic tab displays the exact rules used.
"""
from __future__ import annotations

import re

from .common import norm, norm_company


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
        self.tier1_tiers = set(emp_cfg.get("tier1_tiers", []))

        qr = scoring.get("qualification_rules") or {}
        self.max_exp_years = float(qr.get("max_min_experience_years", 9)) if qr else None
        self.restricted_deg_rx = _rx(qr["restricted_degrees"]) if qr.get("restricted_degrees") else None
        self.essential_cue_rx = _rx(qr["essential_cues"]) if qr.get("essential_cues") else None
        self.preferred_cue_rx = _rx(qr["preferred_cues"]) if qr.get("preferred_cues") else None
        self.alt_deg_rx = _rx(qr["alternative_degrees"]) if qr.get("alternative_degrees") else None
        self.prog_ctx_ignore_rx = _rx(qr["program_context_ignore"]) if qr.get("program_context_ignore") else None

        self._sec_preferred_rx = _rx(r"\b(?:preferred|desirable|good[\s-]?to[\s-]?have|nice[\s-]?to[\s-]?have)\b")
        self._sec_essential_rx = _rx(r"\b(?:essential|must[\s-]?have|mandatory|qualifications?|education|eligibility|requirements?)\b")
        self._sec_other_rx = _rx(r"\b(?:responsibilit|about\s+(?:the\s+)?(?:role|us|company|organization)|deliverables?|what\s+you\s+will)\b")
        self._org_history_rx = _rx(
            r"\b(?:our\s+(?:organization|firm|foundation|company|team)|we\s+have\s+been|founded|established|"
            r"years?\s+of\s+(?:legacy|heritage|history|existence|presence|impact|excellence|operations))\b"
        )
        self._exp_ctx_rx = _rx(r"\b(?:experience|exp\.?|post[\s-]?qualification|working|work\s+history|track\s+record)\b")
        self._exp_gt_rx = _rx(r"(?:more\s+than|over|above|>)\s*(\d+(?:\.\d+)?)\s*(?:\+)?\s*(?:years?|yrs?)")
        self._exp_range_rx = _rx(r"(?<!\d)(\d+)\s*(?:-|–|—|to)\s*(\d+)\s*(?:\+)?\s*(?:years?|yrs?)")
        self._exp_min_rx = _rx(
            r"(?:minimum(?:\s+of)?|min\.?|at\s+least)?\s*(?<!\d)(\d+)\s*(?:\+)?\s*(?:years?|yrs?)\s*"
            r"(?:or\s+more\s+)?(?:of\s+)?(?:[\w/,&-]+\s+){0,4}(?:experience|exp\b)"
        )
        self._exp_label_rx = _rx(
            r"(?:experience|exp\.?)\s*[:\-–]\s*(?:minimum\s+|min\.?\s+|at\s+least\s+)?(\d+)\s*(?:\+)?\s*(?:years?|yrs?)"
        )
        self._exp_masters_tier_rx = _rx(
            r"(?:(\d+)\s*(?:\+)?\s*(?:years?|yrs?)[^.;\n]{0,30}master'?s|master'?s[^.;\n]{0,30}(\d+)\s*(?:\+)?\s*(?:years?|yrs?))"
        )
        self._exp_bachelors_tier_rx = _rx(r"\bbachelor'?s\b")

    # ------------------------------------------------------------ employer
    def match_employer(self, company: str):
        full = norm(company)
        if not full:
            return None
        hit = self.single.get(full) or self.single.get(norm_company(company))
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

    def has_domain_marker(self, title: str) -> bool:
        return bool(self.domain_marker_rx.search(title or ""))

    def role_fit(self, title: str, emp=None):
        low = norm(title)
        raw = (title or "").lower()
        if self.has_domain_marker(title) or self.is_pure_play(emp):
            for name, cfg, patterns in self.role_classes:
                if any(p.search(raw) or p.search(low) for p in patterns):
                    return name, cfg
        if self.is_generic_title(title):
            return "generic", self.cfg["role"]["generic"]
        return None, None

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

    def min_required_experience(self, text: str) -> float | None:
        """Return the highest required minimum experience (in years), or None if unstated."""
        found: list[float] = []
        for raw_line in (text or "").splitlines():
            line = raw_line.strip()
            if not line:
                continue
            for clause in re.split(r";|\.\s+", line):
                c = clause.strip()
                if not c:
                    continue
                if self._org_history_rx.search(c):
                    continue
                has_essential = bool(self.essential_cue_rx and self.essential_cue_rx.search(c))
                has_preferred = bool(self.preferred_cue_rx and self.preferred_cue_rx.search(c))
                if has_preferred and not has_essential:
                    continue
                if not self._exp_ctx_rx.search(c):
                    continue

                # Handle degree-tiered alternatives like "7 years with a Master's, or 10 years with a Bachelor's".
                m_tier = self._exp_masters_tier_rx.search(c)
                if m_tier and self._exp_bachelors_tier_rx.search(c):
                    m_val = float(m_tier.group(1) or m_tier.group(2))
                    if 0 < m_val <= 30:
                        found.append(m_val)
                        continue

                clause_vals: list[float] = []
                # Track spans matched by strict greater-than and range patterns to avoid double-matching.
                consumed: list[tuple[int, int]] = []
                for m in self._exp_gt_rx.finditer(c):
                    val = float(m.group(1))
                    if 0 < val <= 30:
                        clause_vals.append(val + 0.1)
                        consumed.append(m.span())
                for m in self._exp_range_rx.finditer(c):
                    if any(not (m.end() <= s or m.start() >= e) for s, e in consumed):
                        continue
                    lo, hi = float(m.group(1)), float(m.group(2))
                    if 0 < lo <= hi <= 30:
                        clause_vals.append(lo)
                        consumed.append(m.span())
                for rx in (self._exp_min_rx, self._exp_label_rx):
                    for m in rx.finditer(c):
                        if any(not (m.end() <= s or m.start() >= e) for s, e in consumed):
                            continue
                        val = float(m.group(1))
                        if 0 < val <= 30:
                            clause_vals.append(val)
                            consumed.append(m.span())
                if clause_vals:
                    found.extend(clause_vals)
        return max(found) if found else None

    def jd_qualification_checks(self, text: str) -> dict:
        return {
            "required_degree": self.check_required_degree(text),
            "min_experience_years": self.min_required_experience(text),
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

        # Title-only exclusions run before role classification so excluded grades/roles
        # are reported honestly instead of being silently dropped as "irrelevant".
        title_excl = self.title_exclusion(title, emp)
        cls, role_cfg = self.role_fit(title, emp)
        if not cls and job.get("generic_candidate"):
            cls, role_cfg = "generic", cfg["role"]["generic"]
        if not cls:
            job["score"] = None
            job["excluded"] = title_excl or "irrelevant"
            job["band"] = None
            return job

        stored = job.get("skill_hits")
        if stored and len(desc) < 200:
            matched = stored
            skill_pts = sum(min(grp["cap"], len(stored.get(name, [])) * grp["each"]) for name, grp, _ in self.skill_groups)
            gen_check = job.get("generic_check") or {}
            qual_check = job.get("qual_check")
            if qual_check is None:
                qual_check = self.jd_qualification_checks(title + "\n" + (job.get("excerpt") or ""))
        else:
            full_text = title + "\n" + desc
            skill_pts, matched = self.skills(full_text)
            gen_check = self.generic_evidence(full_text)
            qual_check = self.jd_qualification_checks(full_text)
        core_hits = len(matched.get("core", []))
        read = bool(stored) or len(desc) >= 200

        if cls == "generic":
            # Generic titles from Big 4 / corporate employers require explicit domain anchor + core hits + zero JD exclusions.
            enough = (
                bool(gen_check.get("has_anchor"))
                and core_hits >= role_cfg["min_core_hits"]
                and not bool(gen_check.get("has_jd_excl"))
            )
            if not read:
                job["score"] = None
                job["excluded"] = title_excl or "pending_description"
                job["band"] = None
                return job
            if not enough:
                job["score"] = None
                job["excluded"] = title_excl or "irrelevant"
                job["band"] = None
                return job

        if cls == "generic":
            role_pts = role_cfg["program_manager_points"] if re.search(r"program(?:me)?\s+manager", title, re.I) else role_cfg["points"]
            cap = role_cfg.get("cap", 100)
        else:
            role_pts, cap = role_cfg["points"], role_cfg.get("cap", 100)
        if cls == "adjacent" and core_hits >= role_cfg["boost_core_hits"]:
            role_pts, cap = role_cfg["boost_points"], role_cfg["boost_cap"]

        title_only = len(desc) < 200 and not stored
        if title_only:
            skill_pts = round(w["skills"] * cfg["skills"]["title_only_scale"] * role_pts / w["role"])
        skill_pts = min(w["skills"], skill_pts)

        if emp:
            emp_pts = emp.get("points") or cfg["employer"]["tier_points"].get(emp["tier"], 10)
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
        cap = min(cap, sen_cap)

        base = role_pts + skill_pts + emp_pts + sen_pts + place["points"]
        fresh = self.freshness(age_hours, job.get("applicants_n"))
        total = min(cap, base + fresh)

        excluded = None
        if not place["india"]:
            excluded = "non_india"
        if not excluded:
            excluded = title_excl
        if not excluded and qual_check.get("required_degree"):
            excluded = "required_degree"
        if (
            not excluded
            and self.max_exp_years is not None
            and qual_check.get("min_experience_years") is not None
            and qual_check["min_experience_years"] > self.max_exp_years
        ):
            excluded = "experience_over_limit"
        if (
            not excluded
            and cls == "adjacent"
            and read
            and core_hits < role_cfg["context_core_hits"]
            and not self.has_domain_marker(title)
            and not self.is_pure_play(emp)
        ):
            excluded = "no_domain_context"
        if not excluded and level and level.get("tier1_only") and not tier1_firm:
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
            "role_class": role_cfg["label"] + (" (domain context in description)" if cls == "adjacent" and role_pts > role_cfg["points"] else ""),
            "seniority_label": sen_label,
            "title_only": title_only,
        }
        job["matched"] = matched
        job["excluded"] = excluded
        job["band"] = self.band(total) if not excluded else None
        return job

    def is_generic_title(self, title: str) -> bool:
        """A bare management/consulting grade such as 'Manager' or 'Senior Associate'."""
        words = re.sub(r"[^a-z ]+", " ", (title or "").lower()).split()
        max_w = self.cfg["role"]["generic"]["max_words"]
        if not (0 < len(words) <= max_w):
            return False
        if self.generic_title_rx and self.generic_title_rx.search(title or ""):
            return True
        return self.seniority(title) is not None

    def band(self, total):
        for band in self.cfg["bands"]:
            if total >= band["min"]:
                return band["label"]
        return None
