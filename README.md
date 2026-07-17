# Smart Ticket Router

An LLM-powered support ticket classifier. A logged-in user pastes a raw support
message and gets back structured JSON — **category**, **priority**,
**assigned team**, **confidence**, and a one-line **reasoning** — with every
result logged to Postgres for review and analytics.

## How it works

1. A user logs in (or signs up) on the Streamlit frontend.
2. They paste a support message; the frontend sends it to the FastAPI backend
   (`/classify`) with their login token.
3. The backend validates the token, then calls OpenAI (`gpt-4o-mini`) with a
   strict system prompt that enforces a JSON schema.
4. The response is validated (safe fallback if anything fails), logged to
   Postgres, and returned to the frontend.

See [PLAN.md](PLAN.md) for a beginner-friendly deep dive into every concept and
component.

## Project structure

| File | Responsibility |
|---|---|
| `app.py` | Streamlit frontend — login gate + ticket router UI |
| `main.py` | FastAPI backend — `/register`, `/login`, `/classify`, `/tickets`, `/health` |
| `auth.py` | Password hashing (bcrypt) + JWT tokens + `get_current_user` |
| `classifier.py` | Validates model output, provides a safe fallback on failure |
| `model.py` | Wraps the OpenAI API call |
| `prompt.py` | The system prompt used for classification |
| `database.py` | SQLAlchemy engine/session setup, reads credentials from `.env` |
| `models.py` | SQLAlchemy ORM tables (`users`, `ticket_logs`) |
| `.env.example` | Template of required environment variables (no real secrets) |
| `requirements.txt` | Python dependencies |
| `Dockerfile` | Container build for the backend |

## Setup

### 1. Install dependencies
```bash
pip install -r requirements.txt
```

### 2. Configure environment variables
```bash
cp .env.example .env
```
Then edit `.env` and fill in:
- `OPENAI_API_KEY` — your OpenAI key
- `DB_*` — your Postgres connection details
- `JWT_SECRET` — a long random string (generate: `python -c "import secrets; print(secrets.token_hex(32))"`)

### 3. Create the Postgres database (once)
Using `psql` or DBeaver:
```sql
CREATE DATABASE ticket_router;
```
The `users` and `ticket_logs` tables are created automatically on backend
startup — no manual migration needed.

### 4. Run the backend
```bash
uvicorn main:app --reload --port 8000
```
Interactive API docs: `http://127.0.0.1:8000/docs`

### 5. Run the frontend (separate terminal)
```bash
streamlit run app.py
```
Sign up for an account, then start routing tickets.

## API endpoints

| Method | Path | Auth required | Description |
|---|---|---|---|
| `POST` | `/register` | No | Create an account, returns a login token |
| `POST` | `/login` | No | Log in, returns a login token |
| `POST` | `/classify` | Yes (Bearer token) | Classify a ticket, logs to DB |
| `GET` | `/tickets` | Yes (Bearer token) | List your recent tickets |
| `GET` | `/health` | No | Health check |

**Example (classify):**
```json
POST /classify        Authorization: Bearer <token>
{ "ticket_text": "My invoice charged me twice this month, please fix ASAP." }
```
```json
{
  "category": "Billing",
  "priority": "High",
  "assigned_team": "Billing Support",
  "confidence": 0.92,
  "reasoning": "Duplicate charge, direct billing impact."
}
```

## Authentication

- Passwords are stored as **bcrypt hashes**, never in plain text.
- Login returns a **JWT** (signed with `JWT_SECRET`) that the frontend sends on
  every request as `Authorization: Bearer <token>`.
- `/classify` and `/tickets` require a valid token; tokens expire after
  `TOKEN_EXPIRE_HOURS` (default 24h).

## Edge cases handled

- **Angry tone** — priority reflects business/technical impact, not emotion;
  tone is noted in reasoning instead.
- **Very short / vague messages** — routed to `Needs Clarification` with low
  confidence rather than a confident guess.
- **Ambiguous tickets** — primary category chosen, secondary noted in reasoning.
- **API/model failures** — `classifier.py` always returns a valid, complete
  dict, even if the OpenAI call fails or returns malformed JSON.
- **Database hiccups** — a logging failure won't stop the user getting a result.

## Roadmap

- [ ] Tests proving JSON validity + edge cases (Phase C in PLAN.md)
- [ ] 20-ticket batch demo + before/after time comparison (Phase D)
- [ ] Few-shot prompt variant to demo vs zero-shot
- [ ] Migrate schema management to Alembic
