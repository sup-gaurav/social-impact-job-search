# Social Impact & Government Advisory Job Radar

A free, self-refreshing job search dashboard for mid-senior **public-sector consulting, PMU, programme delivery, transformation, policy, MEL/MIS, proposals, capacity building, public health, livelihoods, climate, digital governance and CSR/partnership** roles in India. GitHub Actions runs every four hours (staggered to IST), scores every role against a transparent 100-point rubric, and publishes a static dashboard on GitHub Pages. No paid API, server, or AI model is required.

**Dashboard:** https://sup-gaurav.github.io/social-impact-job-search/

## 6-Phase Pipeline

| Phase | What runs | Source |
| --- | --- | --- |
| 1 | One query per target employer, India, last 30h. With a resolved LinkedIn company id: every opening at development-sector employers, and domain terms (`PMU`, `government`, `public sector`, `policy`, ...) elsewhere, up to 2 pages. Without one: keyword fallback, 1 page | LinkedIn public job search (6 parallel shards) |
| 2 | 40 skill searches (38 queries; one runs separately for Uttarakhand, Odisha and Jharkhand) across government advisory, livelihoods, health/CSR, MEL/grants, programme delivery and transformation, policy and research, capacity building and sector programmes, India, last 30h, up to 4 pages | LinkedIn public job search (6 parallel shards) |
| 2b | Resolve missing LinkedIn company ids, then a 72h supplement (skill searches plus id-filtered employers), run only if fewer than 10 roles clear the threshold in 30h | LinkedIn public job search |
| 3 | Single canary probe. Naukri requires an interactive check for automated clients, so the scanner records that honestly and provides one-click launch links | Naukri.com |
| 4 | Live-verified public job feeds filtered to India (`pwc-india`, `gates-foundation`, `path`, `ai-access-initiative-2ai`, `acumen`, `wri-india`), plus optional ReliefWeb API v2 when `RELIEFWEB_APPNAME` is configured | Workday, Greenhouse, optional ReliefWeb v2 |
| 5 | Cross-platform deduplication (employer + normalised title + city; LinkedIn is source of truth for posting time), description enrichment, applicant counts, and canonical apply links | LinkedIn job pages |
| 6 | Transparent 100-point scoring, generic-title rescue guardrails, top-10 digest, and GitHub Pages publish | — |

Failed, capped, rate-limited, blocked, or unconfigured sources are always surfaced as explicit coverage gaps — never as zero vacancies.

## Target Employer Universe (360 Curated Employers, 8 Categories)

- **Big 4, MBB & Advisory MNCs** (60) — 34 `T1-PREMIER` (PwC India, Deloitte India, EY India, KPMG India, McKinsey, BCG, Bain, Accenture India, Kearney, Oliver Wyman, Arthur D. Little, Roland Berger, L.E.K. Consulting, Alvarez & Marsal, Grant Thornton Bharat, BDO India, IBM Consulting, Capgemini India, Mercer, Aon India, Protiviti India, RSM India, S&P Global, Moody's, Guidehouse, FTI Consulting, Korn Ferry, WTW, Forvis Mazars, Publicis Sapient, ZS Associates, Simon-Kucher, Baringa, ERM) + 26 `T1-DEV` (Dalberg, Bridgespan, Palladium, Abt Global, OPM, IPE Global, MSC, Intellecap, Samagra, Sattva, Primus Partners, Athena Infonomics, RTI International, DAI, Chemonics, Tetra Tech, Mott MacDonald, AECOM, Arup, ICF, Mathematica, FSG, Technopolis Group, Ecorys, NIRAS, Verian)
- **Premier MNCs (India)** (46 `T1-MNC`) — TCS, Infosys, Wipro, Cognizant, HCLTech, Google India, Microsoft India, Amazon India, Meta India, Mastercard, Visa, JPMorganChase, Citi India, HSBC India, Standard Chartered, Barclays India, Shell India, Siemens India, Schneider Electric India, Hindustan Unilever, Nestlé India, Coca-Cola India, PepsiCo India, Bosch India, Apple India, Cisco India, Adobe India, Intel India, Qualcomm India, Uber India, Goldman Sachs India, Morgan Stanley India, Bank of America India, Deutsche Bank India, American Express India, PayPal India, Johnson & Johnson India, Novartis India, Pfizer India, AstraZeneca India, Roche India, GSK India, Sanofi India, Philips India, Reckitt India, BP India
- **UN & Multilaterals** (29 `T1-UN`) — World Bank Group, ADB, UNDP, UNICEF, UNFPA, UN Women, WHO, ILO, UNESCO, WFP, UNOPS, FAO, GIZ India, British Council, AIIB, UNHCR, UNEP, UN-Habitat, IFAD, UNIDO, UNAIDS, UN Global Compact, International Solar Alliance, CDRI, British International Investment, AFD, JICA India, KfW Development Bank, New Development Bank
- **Philanthropies & Foundations** (38 `T1-PHIL`) — Gates Foundation, Tata Trusts, Reliance Foundation, Azim Premji Foundation, Piramal Foundation, MSDF, Rockefeller, Ford, CIFF, Omidyar Network India, CSF, Wadhwani Foundation, Wadhwani AI, 2AI, HCLFoundation, Infosys Foundation, Bharti Airtel Foundation, Rohini Nilekani Philanthropies, ATE Chandra Foundation, Dasra, GiveIndia, Social Alpha, Acumen, Villgro, Bloomberg Philanthropies, Wellcome Trust, Open Society Foundations, MacArthur Foundation, Skoll Foundation, IKEA Foundation, Mastercard Foundation, Laudes Foundation, GEAPP, ClimateWorks Foundation, UBS Optimus Foundation, British Asian Trust, EdelGive Foundation, Rainmatter Foundation
- **INGOs, Health & Livelihoods** (50) — 20 `T1-INGO` leaders (including Population Council, ICRW, CGAP, Women's World Banking, Accion, IDH, 3ie, IFPRI) + 30 `T2-INGO` implementing NGOs (including FHI 360, Vital Strategies, WaterAid India, Sightsavers India, Plan India, World Vision India, Heifer International, WWF-India)
- **Policy & Skilling Ecosystem** (18 `T2-POL`) — NSDC, QCI, Invest India, CPR, CEEW, ORF, Swaniti Initiative, Janaagraha, Pahle India Foundation, WRI India, NITI Aayog, TERI, ICRIER, NCAER, IIHS, CSEP, PHFI, EkStep Foundation
- **Corporate CSR** (19) — 14 dedicated corporate foundations (`T2-CSR`, including Tata Steel Foundation, Tata Power Community Development Trust, Dr. Reddy's Foundation, Larsen & Toubro CSR) + 5 parent Indian conglomerates (`T3-CSR`)
- **Foundations & Social Impact Startups** (100 `T2-FOUNDATION`) — CV-aligned livelihoods, SHG/FPO, women's entrepreneurship, public health/telemedicine/MMU, skilling, education/GovTech PMU, climate/WASH, policy, and CSR ecosystem foundations & social enterprises (marked down to Tier 2, cap `78`)

**Verified ATS Feeds (8):** `pwc-india`, `accenture-india`, `mastercard`, `gates-foundation`, `path`, `wri-india` (Workday) + `ai-access-initiative-2ai`, `acumen` (Greenhouse).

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
- **Curated Premier Employer Priority & Tier-2 Foundation Markdown (v3.1):** Premier PwC-equivalent employers lead the ranking: `T1-PREMIER` / `T1-MNC` / `T1-UN` / `T1-DEV` (cap 100), `T1-PHIL` (cap 98), `T1-INGO` (cap 90), `T2-POL` / `T2-CSR` (cap 86), `T3-CSR` (cap 84), `T2-INGO` / `T2-FOUNDATION` (cap 78). Unlisted foundations and social-impact startups are now included with a score markdown (cap `76` development sector / `72` other); recruiting and staffing agencies remain excluded (`staffing_agency`).
- **No Easy Apply (`easy_apply`):** LinkedIn Easy Apply (`public_jobs_apply-link-onsite`) listings are excluded completely; only external career-portal applications qualify.
- **Salary Floor (`salary_below_min`):** Any listing that explicitly states a compensation bracket whose upper bound is **below ₹20 LPA** (annual LPA, raw INR, or monthly × 12) is excluded. Unstated salaries and project/grant/CSR budgets are ignored.
- **No Technical / Risk-Management Profiles (`technical_profile`):** Excludes risk-management, quantitative/statistical, data-science/engineering/governance, BI-development, cloud/ERP, and JDs requiring technical tools (`Python`, `SQL`, `R`, `Stata`, `SPSS`, `SAS`, `AWS`/`Azure`/`GCP`, `SAP`, `Jira`, hands-on `Power BI`/`Tableau`, etc.).
- **No Mandatory Foreign-Market Experience (`foreign_market_experience`):** Excludes postings whose JD mandates experience in North America, US/UK/EU, or other outside-India markets (keeping roles where international exposure is preferred, India experience is accepted, or global teams are merely mentioned).
- **Essential Degree & Experience Exclusions (with Experience Displayed):** Jobs requiring **PGDM, MBA, BSc, or BCA** as an essential / must-have qualification (unless optional/preferred or non-restricted alternative degrees are accepted), and jobs requiring **more than 9 years of experience** (minimum > 9 years, e.g. `10+ years`, `12 years`, written `"twelve (12) years"`, or `>9 years`) are excluded. Extracted experience requirements are shown on every Top 10 card, table row, detail drawer, digest entry, and CSV export.
- **Tuning:** the Coverage tab lists the titles skipped before reading. After a change to the skill dictionary, roles from the last 7 days have their descriptions read again, because the archive keeps keyword hits rather than full text.

## Schedule & Refreshing

- **Cron (UTC):** `37 1,4,7,10,13,16,19,22 * * *` -> **07:07, 10:07, 13:07, 16:07, 19:07, 22:07, 01:07, and 04:07 IST** (every 3 hours, staggered at an odd minute).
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
