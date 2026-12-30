# Smart Ticket Router — Mentor Q&A Cheatsheet

Quick answers to the questions mentors typically ask during code reviews and evaluations.

## System Overview

**Q: What is this system?**
A: A support ticket router that classifies incoming support tickets into categories (Billing, Technical, Account, Feature Request) and assigns priority and team. It uses OpenAI's GPT-4o-mini with JSON mode, plus zero-shot and few-shot prompting variants.

**Q: Why build this?**
A: To demonstrate full-stack software engineering skills:
- LLM integration (prompt engineering, structured outputs, reliability)
- User authentication (JWT, bcrypt)
- Client-server architecture (FastAPI backend, Streamlit frontend)
- Database design (SQLAlchemy ORM)
- Error handling and resilience patterns
- Testing best practices

**Q: Who are the users?**
A: Support team leads who need to route incoming tickets to the right department quickly.

---

## Architecture

**Q: Why FastAPI for the backend?**
A: Modern, fast, type-safe (Pydantic validation), great for LLM apps. The async/dependency injection pattern makes middleware (auth, logging) clean and reusable.

**Q: Why Streamlit for the frontend?**
A: Rapid prototyping with minimal boilerplate. Session state handles auth tokens naturally. Best for demoing data apps and internal tools.

**Q: Why PostgreSQL?**
A: Structured data (users, logs) benefits from ACID guarantees and schema. SQLAlchemy ORM abstracts away SQL; easy to migrate or swap databases later.

---

## Authentication

**Q: How does login work?**
A: 
1. User registers with username + password
2. Password hashed with bcrypt (one-way), never stored plaintext
3. On login, we hash the submitted password and compare to the stored hash
4. If match, we issue a JWT token (signed string proving identity)
5. Frontend stores the token and sends it on every API request in the `Authorization: Bearer <token>` header
6. Backend validates the token's signature and expiry before allowing access

**Q: Why JWT instead of server-side sessions?**
A: Stateless — the server doesn't need to remember anyone. The signed token proves the identity. Works great with a separate frontend (like Streamlit) that just stores and replays the token.

**Q: Why bcrypt?**
A: One-way hashing; even if the DB leaks, attackers can't recover plaintext passwords. Bcrypt is salted and slow-by-design (resistant to brute force).

---

## Classification

**Q: How does zero-shot prompting work?**
A: We send the ticket directly to the model with a system prompt that explains the output format (JSON with category, priority, team, confidence, reasoning). No examples. Fastest and cheapest.

**Q: How does few-shot work?**
A: We include 3 example tickets + their correct classifications in the message history before the user's ticket. The model learns the pattern in-context. Usually more accurate than zero-shot, but costs more tokens.

**Q: Why JSON mode?**
A: Guarantees the response is valid JSON (no parsing failures). Combined with Pydantic validation on the backend, we get two layers of schema enforcement.

**Q: What happens if the model returns bad data?**
A: We validate all required fields and re-map invalid categories/priorities to fallback values. If the whole response is corrupt, we return a fallback classification ("Needs Clarification" with 0.0 confidence).

---

## Error Handling & Resilience

**Q: What if the OpenAI API is down?**
A: Retry logic with exponential backoff (1s, 2s). If it fails twice, we raise an exception that the frontend catches and displays.

**Q: What if the database is down?**
A: Logging failures are best-effort with try/except — a DB hiccup doesn't block the user getting a result. We log a warning but return the classification.

**Q: What if the user's token is expired?**
A: Frontend gets HTTP 401, clears the token, and redirects to login. Clean session expiry.

**Q: What if the input is too short or empty?**
A: Input guards in `classifier.py` catch it before calling the model. Empty input → fallback. <5 words → flagged as too vague with 0.0 confidence.

---

## Testing

**Q: How are the tests structured?**
A: 15 pytest tests covering:
- **C1**: JSON validity and all required fields on 10+ diverse inputs
- **C2**: Edge cases (angry tone, vague messages, ambiguous tickets)
- **C3**: Fallback behavior when the API fails or returns bad data
- **C4**: Consistency (same input twice → same output)

**Q: Why mock the API instead of calling it?**
A: Cost and speed. Real API calls are slow and expensive ($). Mocks simulate the classifier behavior in milliseconds at no cost, and deterministically return the same response twice (testing consistency).

**Q: Why not test the database?**
A: It's external; test coverage focuses on the logic we control. Database access is wrapped in try/except anyway (best-effort resilience), so it won't crash the app.

---

## Demo

**Q: What's in sample_tickets.json?**
A: 20 realistic support tickets covering:
- All categories (Billing, Technical, Account, Feature Request, Other)
- All priority levels (Low, Medium, High)
- Edge cases (angry tone, vague, ambiguous, multi-category)

**Q: How do I run the demo?**
A: 
- **CLI**: `python demo.py` (classifies all 20, shows timing and stats)
- **Streamlit**: `streamlit run app.py` → "Batch Demo" tab (same, but interactive UI)

**Q: Why both CLI and UI demos?**
A: Different use cases. CLI is scriptable; UI is visual. Shows the system works both ways.

---

## Performance

**Q: How fast is classification?**
A: ~1-2s per ticket (gpt-4o-mini + network latency). The Streamlit UI shows per-ticket timing.

**Q: How much does it cost?**
A: ~$0.0015 per ticket (gpt-4o-mini pricing: ~$0.15 per 1M input tokens). See `demo.py` for cost estimates.

**Q: Can this scale?**
A: To 1000s of tickets/day: yes (batching). Beyond that: add a queue (e.g., Celery + Redis) so API calls don't block the user.

---

## Future Enhancements

**Q: What would you add next?**
A:
1. **Webhook logging** — POST classifications to a data warehouse (e.g., BigQuery)
2. **Fine-tuning** — Collect ground-truth labels and fine-tune a smaller model (e.g., GPT-3.5)
3. **Async batch processing** — Queue 1000s of tickets for background classification
4. **Admin dashboard** — View routing accuracy, refine categories based on feedback
5. **A/B testing UI** — Compare zero-shot vs few-shot results on real tickets
6. **Rate limiting** — Prevent API abuse
7. **Multi-model support** — Switch between Claude, Llama, local models

---

## Key Learnings

**Q: What did you learn building this?**
A:
- **Prompt engineering**: Zero-shot vs few-shot, temperature, JSON mode, fallbacks matter
- **Authentication**: JWT is simple, scalable, and separates identity from session state
- **Resilience**: Always assume external APIs fail; use retries, best-effort logging, clear error messages
- **Validation**: Two-layer validation (JSON schema + value checks) is stronger than one
- **Testing**: Mocking external dependencies keeps tests fast and deterministic

---

## Deployment Checklist

Before deploying to production:

- [ ] Set `JWT_SECRET` to a long random string (not "dev-only-insecure-secret")
- [ ] Use a production database (not SQLite or a dev Postgres instance)
- [ ] Set `TOKEN_EXPIRE_HOURS` to 24 or less (consider refresh tokens)
- [ ] Add rate limiting to `/classify` and `/classify/batch`
- [ ] Enable HTTPS (TLS certs)
- [ ] Log all classification decisions (for audit + improving accuracy)
- [ ] Monitor OpenAI API usage and costs
- [ ] Set up alerting for API failures
- [ ] Run full integration tests against production-like DB

---

## File Reference

| File | Purpose |
|------|---------|
| `main.py` | FastAPI app: /register, /login, /classify, /classify/batch, /tickets |
| `app.py` | Streamlit frontend: login gate, single ticket & batch demo tabs |
| `classifier.py` | Core logic: input validation, error handling, fallback behavior |
| `model.py` | OpenAI API: call_model(), _build_messages(), few-shot examples |
| `auth.py` | JWT & bcrypt: hash_password(), verify_password(), get_current_user() |
| `models.py` | SQLAlchemy: User & TicketLog tables |
| `database.py` | DB connection & session management |
| `prompt.py` | System prompt (hardcoded, could be moved to a file) |
| `test_classifier.py` | 15 pytest tests with full mocking |
| `sample_tickets.json` | 20 demo tickets for batch testing |
| `demo.py` | CLI script to classify all 20 and show timing |

---

## Common Interview Questions

**Q: How would you handle 10,000 tickets/day?**
A: Async batch processing. Use a task queue (Celery + Redis) so classification doesn't block the user. Store results in a data warehouse. Monitor API rate limits.

**Q: How would you test this without an API key?**
A: Mock the `call_model()` function in tests. That's what `test_classifier.py` does — no real API calls.

**Q: How would you improve accuracy?**
A: Collect labeled data → fine-tune the model → use the fine-tuned model in production. Or use few-shot with examples specific to your domain.

**Q: What if the classification is wrong?**
A: Log it. Collect feedback from support staff. Retrain or refine the prompt. A/B test changes (half the traffic sees new prompt, half the old).

**Q: How is this different from a rule-based system?**
A: Rules are hard-coded and brittle ("if 'refund' in text → Billing"). ML/LLMs learn patterns and generalize. But LLMs cost money and have latency; rules are instant and free. Use rules for high-confidence cases, LLMs for the rest.

