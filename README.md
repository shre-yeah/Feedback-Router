# Smart Ticket Router

An LLM-powered support ticket classifier. Takes a raw support message and returns structured JSON: **category**, **priority**, **assigned team**, **confidence**, and a one-line **reasoning** — with results logged to Postgres for review and future analysis.

## How it works

1. A support message comes in through the Streamlit frontend.
2. The frontend sends it to a FastAPI backend (`/classify`).
3. The backend calls OpenAI (`gpt-4o-mini`) with a compact system prompt that enforces a strict JSON schema.
4. The response is validated, given a safe fallback if anything fails, logged to Postgres, and returned to the frontend.

## Project structure

| File | Responsibility |
|---|---|
| `app.py` | Streamlit frontend — UI only, talks to the API over HTTP |
| `api.py` | FastAPI backend — exposes `/classify`, `/tickets`, `/health` |
| `classifier.py` | Validates model output, provides a safe fallback on failure |
| `llm.py` | Wraps the OpenAI API call |
| `prompt.py` | The system prompt used for classification |
| `database.py` | SQLAlchemy engine/session setup, reads credentials from `.env` |
| `models.py` | SQLAlchemy ORM table definitions |
| `.env.example` | Template of required environment variables (no real secrets) |
| `requirements.txt` | Python dependencies |

## Setup

### 1. Install dependencies
```bash
pip install -r requirements.txt
```

### 2. Configure environment variables
Copy the example file and fill in real values:
```bash
cp .env.example .env
```
Edit `.env`:
```
OPENAI_API_KEY=sk-...

DB_USER=postgres
DB_PASSWORD=your_password
DB_HOST=localhost
DB_PORT=5432
DB_NAME=ticket_router
```

### 3. Make sure Postgres is running and the database exists
Using DBeaver (or `psql`), create the database once:
```sql
CREATE DATABASE ticket_router;
```
Tables (`ticket_logs`, `system_prompts`, `users`) are created automatically on backend startup — no manual migration needed yet.

### 4. Run the backend
```bash
uvicorn api:app --reload --port 8000
```
Visit `http://127.0.0.1:8000/docs` for interactive API docs.

### 5. Run the frontend
In a separate terminal:
```bash
streamlit run app.py
```

## API endpoints

| Method | Path | Description |
|---|---|---|
| `POST` | `/classify` | Classify a ticket, returns JSON, logs to DB |
| `GET` | `/tickets` | List recent logged tickets |
| `GET` | `/health` | Health check |

**Example request:**
```json
POST /classify
{ "text": "My invoice charged me twice this month, please fix ASAP." }
```

**Example response:**
```json
{
  "category": "Billing",
  "priority": "High",
  "assigned_team": "Billing Support",
  "confidence": 0.92,
  "reasoning": "Duplicate charge, direct billing impact."
}
```

## Edge cases handled

- **Angry tone** — priority reflects business/technical impact, not emotional intensity; tone is noted in reasoning instead.
- **Very short / vague messages** — routed to `Needs Clarification` with low confidence rather than a confident guess.
- **Ambiguous tickets** (spanning multiple categories) — primary category chosen by main issue, secondary noted in reasoning.
- **API/model failures** — `classifier.py` always returns a valid, complete dict, even if the OpenAI call fails or returns malformed JSON.

## Roadmap

- [ ] Store and version the system prompt in the `system_prompts` table instead of `prompt.py`
- [ ] Basic authentication using the `users` table
- [ ] Human correction/feedback loop for misrouted tickets
- [ ] Migrate schema management to Alembic
