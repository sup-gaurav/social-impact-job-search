# Social Impact & Government Advisory Job Radar

A free, self-refreshing job search dashboard for mid-senior **public-sector consulting, PMU, programme delivery, transformation, policy, MEL/MIS, proposals, capacity building, public health, livelihoods, climate, digital governance and CSR/partnership** roles in India. GitHub Actions runs every four hours (staggered to IST), scores every role against a transparent 100-point rubric, and publishes a static dashboard on GitHub Pages. No paid API, server, or AI model is required.

**Dashboard:** https://sup-gaurav.github.io/social-impact-job-search/

## 6-Phase Pipeline

| Phase | What runs | Source |
| --- | --- | --- |
| 1 | One query per target employer, India, last 30h. With a resolved LinkedIn company id: every opening at development-sector employers, and domain terms (`PMU`, `government`, `public sector`, `policy`, ...) elsewhere, up to 2 pages. Without one: keyword fallback, 1 page | LinkedIn public job search (4 shards) |
| 2 | 40 skill searches (38 queries; one runs separately for Uttarakhand, Odisha and Jharkhand) across government advisory, livelihoods, health/CSR, MEL/grants, programme delivery and transformation, policy and research, capacity building and sector programmes, India, last 30h, up to 4 pages | LinkedIn public job search (4 shards) |
| 2b | Resolve missing LinkedIn company ids, then a 72h supplement (skill searches plus id-filtered employers), run only if fewer than 10 roles clear the threshold in 30h | LinkedIn public job search |
| 3 | Single canary probe. Naukri requires an interactive check for automated clients, so the scanner records that honestly and provides one-click launch links | Naukri.com |
| 4 | Live-verified public job feeds filtered to India (`pwc-india`, `gates-foundation`, `path`, `ai-access-initiative-2ai`, `acumen`, `wri-india`), plus optional ReliefWeb API v2 when `RELIEFWEB_APPNAME` is configured | Workday, Greenhouse, optional ReliefWeb v2 |
| 5 | Cross-platform deduplication (employer + normalised title + city; LinkedIn is source of truth for posting time), description enrichment, applicant counts, and canonical apply links | LinkedIn job pages |
| 6 | Transparent 100-point scoring, generic-title rescue guardrails, top-10 digest, and GitHub Pages publish | — |

Failed, capped, rate-limited, blocked, or unconfigured sources are always surfaced as explicit coverage gaps — never as zero vacancies.

## Target Employer Universe (120 Employers, 6 Categories)

- **Gov Advisory & Consulting** (22) — Big 4 G&PS, MBB, Dalberg, Bridgespan, Samagra, Sattva, Primus Partners, BDO India, IPE Global, Intellecap, MSC, Palladium, Abt Global, OPM, Athena Infonomics, Kearney
- **UN & Multilaterals** (15) — World Bank Group, ADB, UNDP, UNICEF, UNFPA, UN Women, WHO, ILO, UNESCO, WFP, UNOPS, FAO, GIZ India, British Council, AIIB
- **Philanthropies & Foundations** (24) — Gates Foundation, Tata Trusts, Reliance Foundation, Azim Premji Foundation, Piramal Foundation, MSDF, Rockefeller, Ford, CIFF, Omidyar Network India, CSF, Wadhwani Foundation, Wadhwani AI, 2AI, HCLFoundation, Infosys Foundation, Bharti Airtel Foundation, Rohini Nilekani Philanthropies, ATE Chandra Foundation, Dasra, GiveIndia, Social Alpha, Acumen, Villgro
- **INGOs, Health & Livelihoods** (34) — Tier-1 evidence/health/livelihoods leaders (IDinsight, J-PAL South Asia, Evidence Action, PATH, CHAI, Jhpiego, TechnoServe, Digital Green, Noora Health, Educate Girls, Pratham, Room to Read) plus 22 national/international implementing NGOs
- **Policy & Skilling Ecosystem** (10) — NSDC, QCI, Invest India, CPR, CEEW, ORF, Swaniti Initiative, Janaagraha, Pahle India Foundation, WRI India
- **Corporate CSR** (15) — Dedicated corporate foundations and major corporate CSR arms (strictly filtered to CSR/social-impact terms)

## Manual Development Job Boards (Search Launcher Tab)

1. **DevNetJobsIndia** (Daily)
2. **One Purpos / formerly NGOBox** (Daily)
3. **ReliefWeb India** (Weekly)
4. **UNjobnet India** (Weekly)
5. **Devex India** (Weekly)
6. **ImpactPool India** (Weekly)
7. **India Development Review (IDR) / Arthan** (Weekly)
8. **1JobBoard / GroundZero** (Weekly)
9. **IIMJobs (Policy / Strategy / CSR)** (Weekly)

## Optional ReliefWeb API v2 Setup

ReliefWeb API v2 requires a free, pre-approved `appname` registered at https://apidoc.reliefweb.int/.
1. Register your `appname` with ReliefWeb.
2. In GitHub repository settings → **Secrets and variables → Actions → Variables**, add `RELIEFWEB_APPNAME`.
3. When unset, the scanner makes zero HTTP calls to ReliefWeb and reports `not_configured` honestly on the Coverage tab.

## Scoring Formula (100 Points)

```
FINAL_SCORE = min(cap, role fit (0-35) + skills match (0-25) + employer tier (0-15)
                       + seniority (0-10) + location (0-5) + freshness (0-10))
```

- **Bands:** Tier 1 (`90–100`), Tier 2 (`75–89`), Tier 3 (`60–74`), Filtered out (`< 60`).
- **How a title gets in** (`config/scoring.json` → `role`):
  - *Core / strong / adjacent* — the title names the domain, or the employer is in the development sector.
  - *Transferable* — function-only titles (programme, project, PMO, strategy, transformation, operations, research, training, proposals). They need 2 core domain terms plus an anchor in the description, or 1 at a development-sector employer.
  - *Generic* — bare grades (`Manager`, `Consultant`). Known or development-sector employers only; Big 4 and corporates need 3 core terms and zero hard exclusions (`SAP`, `statutory audit`, ...).
  - *Corporate* — transformation, PMO, change and L&D roles with no public-sector context. Need 4 execution skills; capped at 69.
- **Development-sector employer:** on the target list, recognised by name (foundation, trust, society, UN agency, ...) or by the LinkedIn industry field (non-profit, government administration, international affairs, ...).
- **Domain words must be real.** Look-alikes (`business development`, `data governance`, `insurance policy`) are ignored in titles, boilerplate (`Education: MBA`, `regardless of gender`) no longer counts as a domain hit, and synonyms count once.
- **Role families:** every role gets one of 12 families. The dashboard filters by family, and the top 10 takes at most 3 from any one family before filling up.
- **Seniority caps:** Manager/Lead/Head/Director/VP -> 100; Senior Associate/Senior Consultant/Project Manager -> 89; Consultant/Associate/Specialist/Officer -> 74, at Tier-1 and development-sector employers only, and not when the posting asks for 2 years or less.
- **Title-only exclusions:** interns and field-entry roles, clinical practice, teaching, engineering/IT, finance/tax/audit/sales, HR operations, and specialist functions outside the profile (legal, design, marketing, customer support, insurance).
- **Essential Degree & Experience Exclusions:** Jobs requiring **PGDM, MBA, BSc, or BCA** as an essential / must-have qualification (unless optional/preferred or non-restricted alternative degrees are accepted), and jobs requiring **more than 9 years of experience** (minimum > 9 years, e.g. `10+ years`, `10–15 years`, or `>9 years`).
- **Tuning:** the Coverage tab lists the titles skipped before reading. After a change to the skill dictionary, roles from the last 7 days have their descriptions read again, because the archive keeps keyword hits rather than full text.

## Schedule & Refreshing

- **Cron (UTC):** `15 2,6,10,14,18,22 * * *` -> **07:45, 11:45, 15:45, 19:45, 23:45, and 03:45 IST**.
- **On demand:** Use the dashboard **Refresh** button (GitHub Issue `[SCAN]` trigger or fine-grained PAT), or run **Actions → Social impact & government advisory job scan → Run workflow**.
- **Daily top-10 alert:** Each scheduled scan updates a GitHub Issue labeled `digest` titled `Top advisory & development roles · DD Mon YYYY`. Set repository variable `DIGEST_ISSUE=off` to disable.
- **Browser-local tracking:** Saved/Applied/Skip marks, bulk actions, and manual board check-ins use `sijs_*` `localStorage` keys so they never collide with other dashboards hosted on the same domain.

## Local Commands

```bash
pip install -r requirements.txt
python -m unittest discover -s tests -v     # offline tests
python -m scanner.pipeline --init            # write initial site/data config
python -m scanner.pipeline --rescore         # re-apply scoring with no network
python -m scanner.diagnose                   # live ATS + LinkedIn + ReliefWeb probe
python -m scanner.pipeline --max-queries 5   # small live smoke test
python -m http.server --directory site       # preview dashboard locally
```

*(On Windows with the Python launcher, replace `python` with `py`.)*

## Privacy & Public Repo Hygiene

Because GitHub Pages requires a public repository on the free tier, this repository contains zero personally identifiable information (no name, email, phone, LinkedIn profile, or résumé text). All scoring and targeting rules are role- and domain-based.
