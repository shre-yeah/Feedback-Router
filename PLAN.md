# Smart Ticket Router — Project Plan & Learning Guide

> **Read this first.** This document has two jobs:
> 1. **The Plan** — exactly what we will build/fix and why, mapped to how your mentor grades you.
> 2. **The Learning Guide** — plain-English explanations of every concept and every file, written so someone brand-new to software engineering can follow the whole "behind the scenes" picture.
>
> Nothing in the code will be changed until you say "go". This file is the blueprint.

---

## Part 0 — The 30-second summary

You are building a **Smart Ticket Router**: paste in any support message, and an AI reads it and returns clean, structured data:

```json
{
  "category": "Billing",
  "priority": "High",
  "assigned_team": "Billing Support",
  "confidence": 0.92,
  "reasoning": "Duplicate charge, direct billing impact."
}
```

That structured output is what lets a support system **automatically send the ticket to the right team**, instead of a human reading every ticket and deciding manually.

**The business value:** manual triage takes a person ~2–5 minutes per ticket. The AI does it in ~1–2 seconds. That is the "before/after" story your mentor wants to see.

---

## Part 1 — Where the project stands today

### What already works (good foundation!)
| File | What it does | Status |
|---|---|---|
| `main.py` | FastAPI backend. Exposes `/classify`, `/tickets`, `/health` | ✅ Works |
| `app.py` | Streamlit web form to test the router | ✅ Works |
| `classifier.py` | Validates the AI's output, falls back safely on failure | ✅ Solid — this is the "handle AI unreliability" piece |
| `model.py` | Calls OpenAI and parses the JSON | ✅ Works |
| `prompt.py` | The instructions we give the AI | ✅ Well thought-out |
| `database.py` | Connects to Postgres | ✅ Works (if Postgres is set up) |
| `models.py` | Defines the `ticket_logs` table | ✅ Works |
| `Dockerfile` | Packages the app into a container | ✅ Correct |

### What is broken, missing, or risky
| Problem | Why it matters | Rubric hit |
|---|---|---|
| `README.md` names files that don't exist (`api.py`, `llm.py`, `users` table) | A mentor following the README "cold" will fail to run it | M4E2 |
| `auth.py` is **empty** | Dead file — either build it or remove it (don't promise what you don't deliver) | M4C4 |
| No `.env.example` | New dev doesn't know which env vars to set; can't run it | M4B5, M4E2 |
| No tests | Can't prove JSON is valid on 10 inputs or that edge cases work | M4S1, M4B1 |
| No sample tickets / batch demo | Mission requires demoing **20 tickets** | Deliverable #5 |
| No before/after time comparison | Explicitly required deliverable | M4S7, Deliverable #4 |
| Hard Postgres dependency | Won't run out-of-the-box; mentor may not have Postgres | M4C2, M4E2 |
| No handling for a bad/missing API key | If the key is wrong the app should show a friendly error, not crash | M4B3 |
| Env var named `OPEN_AI_API_KEY ` (stray space) | Fragile; industry standard is `OPENAI_API_KEY` | M4E1 |

**Bottom line:** the *core AI logic is already good*. Most of the remaining work is about **robustness, provability (tests), and demo-readiness** — which is exactly where the rubric puts its points (30% is mission-specific edge cases + JSON validity).

---

## Part 2 — The behind-the-scenes learning guide (read this to actually understand it)

This is the part that lets you answer your mentor's questions in the **M4A "AI Concept & Understanding"** section (21% of your grade). Learn these ideas, not just the code.

### 2.1 What is a Large Language Model (LLM), in plain English?
An LLM (like GPT-4o-mini, the one you use) is a program that has read an enormous amount of text and learned the statistical patterns of language. When you give it text, it predicts the most likely next chunk of text, over and over, until it has produced a full response.

**Analogy for a PM:** It's like an extremely well-read assistant who has never seen your specific ticket before, but has seen millions of similar ones, and can guess — very well — what category it belongs to. It doesn't "know" facts; it recognizes patterns.

**Why this matters for your project:** because it's *predicting*, not *looking up*, it can occasionally be wrong or produce output in the wrong shape. That's why `classifier.py` exists — to catch those mistakes.

### 2.2 What happens between "I hit submit" and "I see the answer"?
This is the exact walkthrough your mentor asks for in **M4A3**. Memorize this flow:

```
1. You type a ticket in the Streamlit web form (app.py) and click "Route Ticket".
2. Streamlit sends that text over HTTP (a POST request) to the FastAPI backend (main.py) at /classify.
3. main.py hands the text to classify() in classifier.py.
4. classifier.py calls call_model() in model.py.
5. model.py sends two messages to OpenAI:
      - a SYSTEM message (the rules, from prompt.py)
      - a USER message (your actual ticket)
   ...and asks for the reply in JSON format.
6. OpenAI's model reads both, predicts a JSON response, and sends it back as text.
7. model.py converts that text into a Python dictionary (json.loads).
8. classifier.py checks: are all required fields there? Are the values valid?
      - If yes -> return it.
      - If no  -> return a safe fallback dict instead (never crash).
9. main.py saves the ticket + result to the database (for the audit trail / demo).
10. main.py sends the result back to Streamlit, which displays it nicely.
```

### 2.3 Prompt engineering — the single most important skill here
The **prompt** is the instruction you give the AI. Small wording changes produce big output changes. Two concepts your mentor will probe (**M4A2**):

- **Zero-shot prompting:** You just describe the task ("Classify this ticket into these categories") without giving examples. *This is what your project currently does.* It's simpler and cheaper.
- **Few-shot prompting:** You include a handful of example ticket→answer pairs *inside the prompt* so the model can copy the pattern. This usually makes outputs more consistent, especially for edge cases.

**Your defensible answer to "why zero-shot?":** "GPT-4o-mini is strong enough that zero-shot with a strict schema and validation was reliable in my tests; few-shot is my next step if I see category drift." (And in this plan we'll actually *add a few-shot upgrade* so you can show both.)

Other prompt concepts worth knowing:
- **System vs. user message:** the *system* message sets the role and rules ("You are a ticket router, always output JSON…"); the *user* message is the actual data. Separating them makes the model follow rules more reliably.
- **Temperature:** a number from 0–2 controlling randomness. `0` = most deterministic/repeatable; higher = more creative/varied. You use `0.2` — low, because you want the **same ticket to produce the same routing every time** (that's rubric **M4B1**).

### 2.4 Structured outputs & JSON schema enforcement
Normally an LLM replies in free-form prose. For software, we need **predictable structure** so the next program can read it. Two layers make that happen in your app:

1. **JSON mode** (`response_format={"type": "json_object"}` in `model.py`): tells OpenAI "your reply MUST be valid JSON." This is the model *guaranteeing valid JSON syntax*.
2. **Schema validation** (in `classifier.py`): the model can return valid JSON that still has the *wrong fields or wrong values* (e.g. a made-up category). So we check every field ourselves and correct/fallback if needed.

**Key insight for your mentor (M4A4 — "where will it fail?"):** "The model reliably returns *valid JSON syntax* thanks to JSON mode, but it can still hallucinate an invalid *category* or misjudge *priority*. My `classifier.py` is the safety net that catches wrong values, and my fallback guarantees a complete, valid response even if OpenAI is down."

### 2.5 Handling AI unreliability (the theme of this whole mission)
Three things can go wrong, and you should be able to name all three:
1. **Malformed output** — model returns broken JSON or missing fields → caught by `json.loads` try/except and the `REQUIRED_KEYS` check.
2. **Wrong values** — a category that isn't in our allowed list → corrected to a safe default.
3. **The API itself fails** — no internet, bad key, rate limit → caught by try/except, returns fallback, shows a friendly error.

The design principle is: **the classifier ALWAYS returns a complete, valid dictionary. It never crashes and never returns half an answer.** That single idea is what most of the "Integration Quality" (M4B) points reward.

### 2.6 The tech stack, one line each
- **Python** — the programming language everything is written in.
- **OpenAI API** — the cloud service that runs the AI model. You send text, you get text back, you pay per use.
- **FastAPI** — a Python framework for building a *backend* (the server that does the real work and exposes "endpoints" like `/classify`). It also auto-generates interactive docs at `/docs`.
- **Streamlit** — a Python framework for building a *frontend* (the web page a human clicks on) with almost no HTML/CSS.
- **SQLAlchemy** — a library that lets you talk to a database using Python objects instead of raw SQL. (`models.py` defines the table as a Python class.)
- **PostgreSQL / SQLite** — the database that stores every ticket + result (your audit trail). Postgres is a full server; SQLite is a single file (zero setup — great for demos).
- **Pydantic** — validates the *shape* of data going in/out of FastAPI (the `TicketRequest`/`TicketResponse` classes in `main.py`).
- **Docker** — packages the whole app + its dependencies into a portable "container" so it runs the same everywhere.

### 2.7 Client–server architecture (why two programs?)
You have **two** running programs: the Streamlit **frontend** and the FastAPI **backend**. Why split them?
- The **frontend** only worries about looking nice and collecting input.
- The **backend** holds the real logic, the API key (a secret!), and the database connection.
- They talk over **HTTP**. This separation means you could later swap the Streamlit UI for a mobile app or an ERP screen *without touching the AI logic*. This is called **separation of concerns** — a core engineering principle worth mentioning to your mentor.

---

## Part 3 — Component-by-component deep dive

Here's every file, what it does, and how the pieces connect. Read top to bottom and you'll understand the whole system.

```
┌─────────────┐   HTTP POST /classify   ┌──────────────┐
│  app.py     │ ──────────────────────> │   main.py    │  (FastAPI backend)
│ (Streamlit  │                          │              │
│  web form)  │ <────── JSON result ──── │              │
└─────────────┘                          └──────┬───────┘
                                                │ calls classify()
                                                v
                                         ┌──────────────┐
                                         │ classifier.py│  validate + fallback
                                         └──────┬───────┘
                                                │ calls call_model()
                                                v
                                         ┌──────────────┐    ┌───────────┐
                                         │   model.py   │──> │  OpenAI   │
                                         │              │<── │   API     │
                                         └──────────────┘    └───────────┘
                                                │ uses
                                                v
                                         ┌──────────────┐
                                         │  prompt.py   │  the AI's instructions
                                         └──────────────┘

  main.py also writes every result to the DB via:
        database.py (connection)  +  models.py (table shape)
```

### `prompt.py` — the AI's rulebook
Holds `SYSTEM_PROMPT`, the instructions sent to the model. It defines the allowed categories, priorities, teams, the JSON shape, and the tricky rules (ignore tone for priority, flag vague tickets, handle multi-category tickets). **This is where most of your "prompt engineering" grade lives.** It's already well written.

### `model.py` — the bridge to OpenAI
- Loads the API key from `.env` (never hardcoded — good for M4B5).
- `call_model(ticket_text)` sends the system prompt + the user's ticket to `gpt-4o-mini` with `temperature=0.2` and JSON mode on.
- Converts the reply text into a Python dict with `json.loads`.
- **Planned upgrade:** add retry-on-failure and clearer errors for a bad key.

### `classifier.py` — the safety net (the heart of "AI reliability")
- Rejects empty input immediately.
- Calls the model inside a try/except (so an API failure never crashes the app).
- Checks all `REQUIRED_KEYS` are present.
- Forces `category`, `priority`, `assigned_team` to be from the allowed sets — corrects them if the model went off-script.
- `fallback()` returns a complete, valid dict for *any* failure.
- **This file is why your JSON is valid on 10/10 inputs (M4S1) and why all fields are always present (M4S2).**

### `main.py` — the backend / API
- `TicketRequest` / `TicketResponse` (Pydantic) define the shape of data in and out.
- `POST /classify` — the main endpoint: classify → log to DB → return.
- `GET /tickets` — list recent tickets (your audit trail).
- `GET /health` — a simple "is the server alive?" check.
- Auto-generates interactive docs at `/docs` (great to show your mentor).

### `app.py` — the frontend / web form
- A text box + a "Route Ticket" button.
- Sends the text to the backend, shows the result as tidy metrics + raw JSON.
- Already handles the "backend is down" case gracefully.

### `database.py` + `models.py` — the memory
- `database.py` sets up the connection and a `get_db()` helper.
- `models.py` defines the `ticket_logs` table (id, query, response JSON, timestamp).
- Every classification is logged — useful for demos, debugging, and later analytics.

### `auth.py` — currently empty
Decision needed (see Part 5): either build a minimal API-key check or delete it and remove the README mention. **Recommendation: delete it** to keep scope honest (M4C4), unless you specifically want to show authentication.

---

## Part 4 — The enhancement plan (what we'll build, mapped to the rubric)

Each item lists **what**, **why**, and **which rubric line it earns**. Grouped into phases so you can approve all or part.

### Phase A — Make it run anywhere & fix the docs *(foundation)*
| # | Task | Rubric |
|---|---|---|
| A1 | Add SQLite as a zero-config default; keep Postgres optional via `.env`. App runs out-of-the-box. | M4C2, M4E2 |
| A2 | Add `.env.example` with all variables and no real secrets. | M4B5, M4E2 |
| A3 | Rewrite `README.md` to match real filenames + add exact run steps + before/after section. | M4E2 |
| A4 | Standardize env var to `OPENAI_API_KEY` (keep backward-compat read). | M4E1 |
| A5 | Decide on `auth.py`: delete it and remove README references (recommended). | M4C4 |

### Phase B — Robustness / AI reliability ✅ DONE
| # | Task | Rubric |
|---|---|---|
| B1 | Retry on rate limits; clear error on bad/missing API key. | M4B3 |
| B2 | Input guards: reject empty, truncate >5000 chars, flag <5 words as too vague. | M4B2, M4S4 |
| B3 | `/classify/batch` endpoint for multi-ticket classification. | Deliverable #5 |
| B4 | Add `processing_ms` to every response (latency measurement). | M4S7 |

### Phase C — Prove it works (tests) ✅ DONE
| # | Task | Rubric | Status |
|---|---|---|---|
| C1 | `pytest` suite: JSON valid + all fields present across 10+ inputs (mocked). | M4S1, M4S2 | ✅ |
| C2 | Edge-case tests: angry tone, very short, ambiguous tickets. | M4S3, M4S4, M4S5 | ✅ |
| C3 | Fallback test: API failure → valid, complete dict (never crashes). | M4B3 | ✅ |
| C4 | Consistency test: same input twice → equivalent output. | M4B1 | ✅ |

**Test results:** 15/15 tests pass. Run with: `pytest test_classifier.py -v`

### Phase D — Demo assets *(what you actually show the mentor)*
| # | Task | Rubric |
|---|---|---|
| D1 | `sample_tickets.json` — 20 diverse, realistic tickets (incl. the 3 edge cases + 5 known-severity ones for priority defense). | Deliverable #5, M4S6 |
| D2 | `demo.py` CLI script: runs all 20, prints a results table + total AI time + estimated manual time saved. | M4S7, Deliverable #4 |
| D3 | Add a **"Batch Demo" tab** and a **"Time Saved" panel** to the Streamlit app. | M4C3, M4B4 |
| D4 | (Optional) Add a few-shot example block to the prompt behind a flag, so you can demo zero-shot vs few-shot. | M4A2 |

### Phase E — Polish *(easy points)*
| # | Task | Rubric |
|---|---|---|
| E1 | Add short docstrings/comments where intent isn't obvious. | M4E1 |
| E2 | Confirm `.gitignore` covers `.env` and the SQLite file (secrets never committed). | M4B5, M4E3 |
| E3 | A `CHEATSHEET.md` (or a section here) with mentor Q&A answers for the M4A questions. | M4A1–A5 |

---

## Part 5 — Decisions (LOCKED IN ✅)

1. **Database:** **Postgres only.** Keep the current Postgres setup; no SQLite. → We'll make the README's Postgres setup crystal-clear instead, and handle "DB not reachable" gracefully so a demo doesn't hard-crash.
2. **`auth.py`:** **Build a minimal API-key gate.** A simple shared-secret header check protects `/classify`. Key lives in `.env` (never hardcoded).
3. **Few-shot demo (D4):** **Included.** Few-shot examples added behind a flag so you can demo zero-shot vs few-shot.
4. **Pace:** **Step by step.** Execute one phase at a time; check in between each.

### Adjustments from these decisions
- **A1 (SQLite)** — dropped. Replaced with **A1′: make the app not hard-crash if Postgres is unreachable** (log the failure, still return the classification) so a live demo survives a DB hiccup.
- **A5 (delete auth)** — changed to **A5′: build a minimal API-key gate** in `auth.py`, wired into `main.py`, documented in `.env.example` + README.

---

## Part 6 — Rubric coverage scorecard (after the plan is executed)

| Rubric area | Weight | How this plan covers it |
|---|---|---|
| M4A — AI concept understanding | 21% | Part 2 learning guide + E3 cheatsheet |
| M4B — Integration quality | 18% | B1 (API failure), B2 (edge inputs), A2/E2 (secrets), consistency via temp 0.2 + C4 |
| Problem/solution fit | 14% | SQLite (runs anywhere), Streamlit UI, batch demo, honest scope |
| Learning demonstrated | 11% | You presenting Part 2 + commit history over the sprint |
| Code/built quality | 7% | Rewritten README, comments, no secrets, PEP8 |
| Mission-specific (Translator) | 30% | classifier + tests (C1–C4) + edge cases + 20-ticket demo + before/after |

---

## Part 7 — Your learning checklist (study these to own the demo)

Tick these off — each maps to a question your mentor *will* ask:

- [ ] Explain what an LLM does in one sentence (Part 2.1) → **M4A1**
- [ ] Walk through submit→answer end to end (Part 2.2) → **M4A3**
- [ ] Zero-shot vs few-shot, and why you chose yours (Part 2.3) → **M4A2**
- [ ] What temperature is and why yours is 0.2 (Part 2.3) → **M4B1**
- [ ] JSON mode vs schema validation — the two layers (Part 2.4) → **M4A4**
- [ ] The 3 ways AI can fail and how you handle each (Part 2.5) → **M4A4**
- [ ] Who uses this and what problem it solves (Part 0) → **M4A5**
- [ ] Frontend vs backend, why they're split (Part 2.7)
- [ ] Be ready to say what was hardest & what you'd do differently → **M4D1, M4D2**

---

## Part 8 — Suggested execution order (once you approve)

1. Phase A (foundation — makes everything else runnable)
2. Phase B (robustness)
3. Phase C (tests — proves B works)
4. Phase D (demo assets)
5. Phase E (polish)

Each phase is independently useful, so we can stop at any point and still have a working, better project.

---

**Next step:** Review Part 5's four questions and tell me which phases to run. I won't touch any code until you say go.
