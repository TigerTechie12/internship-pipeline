# Internship Pipeline

A semi-automated pipeline for SDE internship applications: discover roles → tailor cover letters → track applications. Targets Y Combinator alumni and top tech companies with public ATS endpoints, including India-based companies and global remote roles.

## What it does (and doesn't)

**Does:**
- Pulls live job listings from 80+ companies via official Greenhouse, Lever, and Ashby public APIs.
- Parses your resume PDF to extract skills, name, email.
- Filters to SDE / frontend / backend intern roles, scored by skill match against the JD.
- Generates a tailored cover letter per role (Claude-API-powered if you provide a key, template-based otherwise).
- Tracks every job in SQLite with statuses (`discovered → letter_ready → applied → response/rejected/offer`).
- A Playwright "assistant" mode opens each application page and pre-fills name, email, phone, GitHub, portfolio, LinkedIn, and uploads your resume. The cover letter is copied to your clipboard so you can paste it into the long-text field.

**Doesn't:**
- Fully auto-submit. Greenhouse, Lever, and Ashby ToS prohibit it, recruiters detect and filter mass-submitted apps, and most applications have free-text questions that benefit from a human read. The assistant gets you 90% of the way; you click submit.
- Cover unsupported ATSes (Workday, custom forms, SmartRecruiters). For those, the tool opens the URL in your default browser and you fill it manually — but the tailored cover letter is ready and tracked.

## Setup

```bash
# 1. Install
pip install -r requirements.txt
playwright install chromium     # one-time, ~100MB

# 2. Configure
cp .env.example .env
# Edit .env: add your name, email, phone, GitHub URL, portfolio URL,
# resume PDF path, and optionally ANTHROPIC_API_KEY for LLM-quality letters.
```

## Usage — the full loop

```bash
# 1. Discover open roles (takes ~2-3 minutes for 80 companies)
python main.py discover --resume ./resume.pdf

# 2. Generate tailored cover letters for everything found
python main.py letters --resume ./resume.pdf

# 3. Review what you've got, sorted by skill-match score
python main.py list --status letter_ready

# 4a. Apply one at a time, top-scored first
python main.py apply-batch --resume ./resume.pdf

# 4b. Or apply to a specific one
python main.py apply --id 3 --resume ./resume.pdf

# 5. Anytime — see how the pipeline is doing
python main.py status

# 6. Export everything to CSV for sharing or external tracking
python main.py export --out applications.csv
```

## Expanding the company list

`data/companies.json` is seeded with ~85 companies. To add more:

1. Find a YC/tech company hiring interns.
2. Find their public job board. The slug is in the URL:
   - Greenhouse: `boards.greenhouse.io/<slug>` or `<slug>.greenhouse.io`
   - Lever: `jobs.lever.co/<slug>`
   - Ashby: `jobs.ashbyhq.com/<slug>`
3. Add an entry to `companies.json`:
   ```json
   {"name": "ExampleCo", "slug": "exampleco", "ats": "greenhouse", "yc_batch": "W24", "tags": ["yc"]}
   ```

To find more YC companies: https://www.ycombinator.com/companies — open their careers page and note which ATS they use.

A few hand-curated slugs may be outdated; if `discover` reports `0 jobs` for a company that you know is hiring, the slug has changed.

## Filtering knobs (in `.env`)

- `ROLE_KEYWORDS` — what counts as an intern role (default catches `intern`, `swe intern`, `sde intern`, etc.)
- `EXCLUDE_KEYWORDS` — drops senior/staff/manager/PhD-required postings.
- `LOCATION_PREFERENCES` — `remote`, `india`, specific cities, countries. Empty = include all.

## Realism on conversion rates

Even with this pipeline, expect:
- ~80–150 SDE intern roles discovered (depends on time of year — peak hiring is Aug–Nov for summer interns).
- A thoughtful 30–50 high-fit applications convert better than 150 spray-and-pray ones.
- Cover letter quality matters more than volume. The LLM mode (set `ANTHROPIC_API_KEY` in `.env`) writes noticeably better letters; it costs roughly 1¢ per letter.

## Files

```
internship-pipeline/
├── main.py                  # CLI entry point
├── requirements.txt
├── .env.example
├── data/
│   └── companies.json       # seed list of 85+ companies w/ ATS info
└── src/
    ├── resume_parser.py     # PDF → structured fields + skill extraction
    ├── scrapers.py          # Greenhouse / Lever / Ashby public APIs
    ├── filter.py            # title + location + skill match filtering
    ├── cover_letter.py      # LLM and template-based letters
    ├── tracker.py           # SQLite store + CSV export
    └── assistant.py         # Playwright form pre-filler
```

## A note on automation ethics

Mass-automating the submit button is technically possible but a bad idea: it violates ATS ToS, makes you trivially detectable by anti-spam filters, and burns the goodwill of recruiters who see the same templated text 200 times a day. The tool's design choice — automate discovery and preparation, keep the human in the submit loop — is deliberate.
