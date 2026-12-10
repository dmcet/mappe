# Mappe — Architecture

Companion to [requirements.md](requirements.md). This document records the technical decisions and their rationale.

## 1. Decisions

| # | Topic | Decision | Rationale |
|---|---|---|---|
| D1 | Orchestration | **Plain Python state machine + Anthropic Python SDK.** No CrewAI/LangGraph. | The workflow is a fixed pipeline with user gates and bounded loops. Control flow belongs in code; Claude only fills individual steps. A framework would add a dependency, version churn and debugging indirection without solving the hard part (pause/resume across restarts), which we need to persist ourselves anyway. |
| D2 | Deployment | Local, single-user, one Docker container, one mounted volume | No auth, no multi-tenancy. GDPR scope is limited to data sent to the Anthropic API. |
| D3 | Persistence | SQLite (via SQLModel) + files on the volume | A single file DB is enough for one user; survives container rebuilds. |
| D4 | Web UI | React + TypeScript (Vite) SPA with performative-ui (MIT), served by FastAPI; JSON API under `/api`, one SSE stream (`/api/stream`) for live status, costs and change notifications | A live status indicator and an always-visible cost meter need a real client; the SSE stream avoids polling. The server sends at least every 10 s; the client reopens a silent or closed stream (a click on a download link can abort it) and then refetches everything, and a working run page polls while the stream is down. The frontend is built in a Node stage of the Docker build, so the container stays self-contained. |
| D10 | Migrations | Alembic, run at startup; databases from before migrations are stamped at the baseline revision | Schema changes no longer need a fresh volume. |
| D11 | Cost tracking | Usage ledger: one row per Claude call (model, step, tokens, cost), kept when runs or CVs are deleted | Exact cost per model, step, run and day; the header shows today's and total spend. |
| D12 | Job search | Free job APIs (Bundesagentur, Arbeitnow, Remotive, Jobicy, Himalayas, Hacker News "Who is hiring?", Remote OK) and public-sector portals (service.bund.de, Interamt, Lower Saxony; read by generated readers in `search/feeds`), plus a local index of employers' career pages filled in the background (`search/feeds/index.py`, tables `feed_job` and `feed_state`) that the source "companies" searches, queried in parallel; dedupe, requirement/area filter and ranking (skill overlap, title fit, freshness) in Python; **no Claude calls** | Searching hundreds of listings with Claude would cost per listing; keyword ranking against the parsed CV is good enough to pick candidates, and the existing match step judges the chosen ones. Details: [job-search-plan.md](job-search-plan.md). |
| D13 | Export | Report rendered by Typst (`typst/export.typ`, the UI's fonts vendored in `typst/fonts`); with applications, a ZIP of the report plus each CV and cover letter as its own file. Report links to them are written as `mappe://doc/...` and rewritten with `pypdf` to links to the neighbouring file (`GoToR`) | The internal reasoning stays in one document; the deliverables stay exactly as sent; no headless browser is needed. |
| D14 | Email | The application email (cover letter as body, CV as attachment) is built in Python and handed to the user's mail app: an Apple Shortcut on macOS (`shortcuts://` URL with the address of `GET /api/runs/{id}/email`; the shortcut opens a Mail compose window), an `.eml` draft with `X-Unsent: 1` elsewhere. The contact name and email come from the existing listing parse and are kept only if the listing text shows them; Frau/Herr comes from Python alone | No mail credentials in the container or its config; the user sends from their own account and has the last look. `mailto:` can't carry attachments. Details: [email.md](email.md). |
| D5 | Rendering | **Typst**; CV via RenderCV-based single-column template, cover letter via a DIN 5008 Typst template; both set in Inter (vendored in `typst/fonts`). The DIN 5008 layout is used only with a confirmed employer address (complete, from the JSON-LD or found in the listing text, `domain/address.py`); otherwise the letter is a plain document without address blocks | Small image, fast compiles, readable errors, ATS-friendly single-column layouts. A plain sans serif reads as more businesslike than the templates' LaTeX serif. An address window with only a company name looks broken. |
| D6 | LLM output | Claude produces **content** as flat Pydantic models (`client.messages.parse()` structured outputs), never markup | No syntax/escaping errors; deterministic checks on fixed structure. |
| D7 | Listing fetch | `httpx` → JSON-LD `JobPosting` (`extruct`) → `trafilatura` main text → paste fallback in UI | Covers career pages/ATS portals (Personio, Greenhouse, Workday, ...) cheaply; no headless browser in v1. Playwright can be added later if needed. |
| D8 | Fact safety | Source fact IDs + deterministic fact check after every author iteration | Main defense against invented content. |
| D9 | Loops | One combined review loop, max. 4 iterations, rubric scoring, early stop, best version kept | Quality plateaus after ~3 passes; more iterations increase cost and drift. |

## 2. Component overview

```
┌──────────────────────────── Docker container ────────────────────────────┐
│                                                                          │
│  React SPA (frontend/dist, built with Vite)                               │
│  FastAPI app                                                             │
│   ├── web/        JSON API (/api), SSE stream, downloads, SPA fallback   │
│   ├── runner/     run queue (asyncio, 2 workers), state machine,         │
│   │               activity registry (what each job is doing right now)   │
│   ├── migrations/ Alembic migrations                                     │
│   ├── steps/      one module per pipeline step (pure functions of state) │
│   ├── llm/        Anthropic client wrapper, prompts, usage/cost tracking │
│   ├── domain/     Pydantic models (CV, Listing, Match, Draft, Reports)   │
│   ├── checks/     fact check, ATS rules, requirement checks              │
│   ├── render/     Typst templates + compile wrapper                      │
│   ├── export/     PDF exports (search list, applications, reasoning)     │
│   ├── fetch/      HTTP fetch, JSON-LD, text extraction, language detect  │
│   └── search/     job APIs, query building, dedupe, ranking (no Claude)  │
│                                                                          │
│  Binaries: typst, pdftotext (poppler-utils)                              │
└──────────────────────────────┬───────────────────────────────────────────┘
                               │ volume: /data (app.db, runs/<id>/...)
```

## 3. Run state machine

Each run (one job listing) is a row with a `status` and a JSON state blob. Every step reads the state, does its work, writes results + intermediates, and sets the next status. Steps are idempotent, so on startup the runner re-queues every run that was in a working status.

```
created
  → fetching_listing ──(fetch failed, timeout, abort)──→ waiting_for_listing_text [user gate]
  → parsing_listing
  → checking_requirements ──(must-have failed)──→ stopped_by_requirements [user may override]
  → matching
  → waiting_for_apply_decision [user gate]          ──(user declines)──→ declined
  → authoring ⇄ reviewing   (fact check → render → ATS → recruiter; ≤ 4 iterations)
  → waiting_for_final_review [user gate]
  → delivering
  → done
(any) → failed   (error stored, step can be retried from the UI)
```

CV parsing is a separate, per-CV flow (`parsing → waiting_for_confirmation → confirmed`); runs can only be created with a confirmed CV. A CV uploaded as PDF starts earlier: `converting` (Claude transcribes the PDF, sent as a document block, to Markdown; step `convert_cv`) `→ waiting_for_markdown` (user gate: the Markdown next to the PDF, with the warnings of `checks/conversion.py`, which compares numbers, addresses and word coverage with the PDF's text layer) `→ parsing`. The gate comes before the parse on purpose: everything later trusts the Markdown, and the more expensive parse isn't spent on a broken transcription. The PDF is kept under `cvs/<id>/source.pdf` on the volume and deleted with the CV.

**Job-search-only mode** (`APP_SEARCH_ONLY=1`): the engine queues no runs, neither new ones nor those interrupted in a working status (they continue when the app starts without the flag), and the API refuses to create or continue one with 409. CV jobs and the job search are untouched.

**Live status:** steps emit events (`step_started`, `step_progress`, `iteration_result`, `step_finished`, `usage`) into an `events` table; the SSE endpoint streams them to the browser.

## 4. Steps: Python vs. Claude

All steps default to `claude-opus-5-5`; effort is set explicitly per step (Opus 5.5's default is `medium`). Model and effort are configurable per step in `config.toml`, so cheaper models (e.g. `claude-haiku-5-5` for parsing) can be tried once a small eval set exists — measure first, then switch.

| Step | Python | Claude | Effort |
|---|---|---|---|
| Parse CV | Markdown pre-split into sections, completeness check, fact ID assignment | Extract fields into `ParsedCV` | `low` |
| Suggest roles (after CV confirmation) | Compact CV with fact IDs, computed years, titles already searched; drop suggestions with unknown fact IDs, duplicates of searched titles, more than 6 | Alternative roles (next step or neighbouring field) with reason and fact IDs; Sonnet | `low` |
| Fetch listing | HTTP, JSON-LD, text extraction, language detection (`lingua`); one total timeout and a size cap (`[fetch]`), extraction in a thread; **Abort** in the UI (in-memory event, `runner/aborts.py`) | — | — |
| Parse listing | Map JSON-LD fields directly when present | Extract remaining fields into `ParsedListing` | `low` |
| Requirements | Must-have / nice-to-have checks (salary, onsite days, remote, location keywords) | Fuzzy items only (e.g. "benefit X mentioned?") folded into listing parse | — |
| Match | Skill normalization + overlap, years of experience per skill | Transferable skills, verdict, score, highlight points | `high` |
| Author | Assemble input (CV facts with IDs, listing, highlights, feedback) | Write `CVContent` / `CoverLetterContent` with source IDs | `high` |
| Fact check | Source-ID validation, number/date/skill presence | — | — |
| Render | Content → Typst → PDF | — | — |
| ATS check | `pdftotext`, section/contact detection, keyword coverage, rule checks | Natural keyword use judgment | `low` |
| Recruiter review | Rubric aggregation, threshold, stop criteria | Score rubric criteria + concrete feedback | `medium` |
| Deliver | Final render, file naming, packaging | Repair fallback only if Typst fails | `low` |

**API usage notes**
- Structured outputs: `client.messages.parse()` with a Pydantic model (validated against the schema by the SDK); models stay flat (lists of strings, ≤ 2 levels).
- Streaming for author calls (long outputs), using `.get_final_message()`.
- Prompt caching: system prompt + source CV + listing form a stable prefix across the review loop; per-iteration feedback goes after the last cache breakpoint. Verify via `usage.cache_read_input_tokens`. The output schema is part of the cached prefix, so first draft and reworks of a step share one schema.
- CV reworks return only the changes (`AuthorCVDraft`: replace/delete/add bullets by label, empty fields keep the previous value); `apply_draft` merges them in Python and the fact check runs on the merged CV. Output tokens on Opus are the largest cost, and a full rewrite repeated every unchanged bullet.
- Check `stop_reason` (`refusal`, `max_tokens`) before reading content; retries handled by the SDK (`max_retries`).
- Usage per call is stored and aggregated per run; an optional per-run cost limit stops the loop and keeps the best version.

## 5. Domain models (sketch)

```python
class Fact(BaseModel):          # every CV fact has a stable ID, e.g. "pos2.ach3"
    id: str
    text: str

class Position(BaseModel):
    id: str
    company: str
    role: str
    location: str | None
    start: str                   # "YYYY-MM"
    end: str | None              # None = present
    responsibilities: list[Fact]
    achievements: list[Fact]
    technologies: list[str]

class ParsedListing(BaseModel):
    company: str | None
    domain: str | None
    language: str                # set by Python, not Claude
    responsibilities: list[str]
    required_skills: list[str]
    nice_to_have_skills: list[str]
    location: str | None
    remote: str | None           # "remote" | "hybrid" | "onsite"
    onsite_days_per_week: int | None
    salary_min: int | None
    salary_max: int | None
    benefits: list[str]
    cover_letter_requested: bool

class Bullet(BaseModel):         # author output
    text: str
    source_ids: list[str]
```

## 6. Fact check rules

1. Every `Bullet.source_ids` is non-empty and refers to existing fact IDs.
2. Every number/percentage/year in the output (regex) appears in the referenced source facts or position metadata.
3. Every skill listed in the output exists in the source CV (after normalization).
4. Employer names, titles and dates match the source exactly.

Translation (English CV → German listing) is allowed; rules 2–4 work on numbers, normalized skills and metadata, which are language-independent.

## 7. Skill normalization

- v1: curated synonym file (`k8s → Kubernetes`, `JS → JavaScript`, ...) + `rapidfuzz` for near matches
- v2: ESCO skills taxonomy (EU, English + German labels) shipped as a data file in the image

## 8. Project layout

```
mappe/
  web/ runner/ steps/ llm/ domain/ checks/ render/ fetch/ search/ mail/
  templates/          # Jinja2 (UI)
  typst/              # CV + cover letter templates (open source, licenses kept)
  prompts/            # one prompt file per Claude step
tests/
  fixtures/           # sample CVs and listings (EN + DE)
docs/
Dockerfile
pyproject.toml
config.toml
```

## 9. Docker

- Base: `python:3.12-slim`
- Adds: `typst` binary (pinned version), `poppler-utils`, fonts used by the templates
- Runtime: `ANTHROPIC_API_KEY` via env, `/data` volume, port 8000
- Image size: ~2.4 GB, accepted. The job search embedding model is ~1.1 GB (fastembed runs it in fp32), `lingua` ~300 MB; both kept for reliability

## 10. Open points / risks

- **Template licenses:** verify the licenses of the chosen RenderCV theme and DIN 5008 Typst template before vendoring them.
- **Fetch coverage:** measure how many real listings from the user's target sources work via HTTP fetch; add Playwright only if the paste fallback is used too often.
- **Eval set:** collect ~10 CV/listing pairs (EN + DE) early to tune prompts, effort levels and the recruiter rubric threshold.
