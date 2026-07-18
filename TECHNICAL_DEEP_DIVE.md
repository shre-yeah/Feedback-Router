# Smart Ticket Router — Technical Deep Dive

**A Senior Engineer's Grilling Guide**

This document covers every technical concept in the project, why each choice was made, alternatives considered, and tough follow-up questions you should be able to answer.

---

## Table of Contents

1. [LLMs & Prompting](#llms--prompting)
2. [Structured Outputs & JSON Mode](#structured-outputs--json-mode)
3. [Zero-Shot vs Few-Shot Prompting](#zero-shot-vs-few-shot-prompting)
4. [FastAPI & Web Framework Choice](#fastapi--web-framework-choice)
5. [Streamlit & Frontend Framework](#streamlit--frontend-framework)
6. [Authentication: JWT vs Sessions](#authentication-jwt-vs-sessions)
7. [Password Hashing: Bcrypt](#password-hashing-bcrypt)
8. [SQLAlchemy & ORM](#sqlalchemy--orm)
9. [PostgreSQL Schema Design](#postgresql-schema-design)
10. [Error Handling & Resilience](#error-handling--resilience)
11. [Retry Logic & Exponential Backoff](#retry-logic--exponential-backoff)
12. [Input Validation](#input-validation)
13. [Testing Strategy](#testing-strategy)
14. [Mocking & Unit Testing](#mocking--unit-testing)
15. [API Design & REST Conventions](#api-design--rest-conventions)
16. [State Management in Streamlit](#state-management-in-streamlit)
17. [Security: Secrets Management](#security-secrets-management)
18. [Security: SQL Injection & XSS](#security-sql-injection--xss)
19. [Performance & Latency](#performance--latency)
20. [Scalability](#scalability)

---

## LLMs & Prompting

### What is an LLM?

A Large Language Model (LLM) is a neural network trained on massive amounts of text to predict the next token (word/subword). Models like GPT-4o, Claude, and Llama are examples.

**Key Properties:**
- **Stateless**: Each call is independent; the model doesn't remember previous conversations unless you include history in the prompt
- **Probabilistic**: The same input can produce slightly different outputs (controlled by `temperature`)
- **Context window**: Limited input size (e.g., GPT-4o has 128k tokens ~= 100k words)
- **Tokenization**: Text is split into tokens; "hello world" ≈ 2 tokens, but some words are multiple tokens

### Why Use GPT-4o-mini?

**Chosen for:**
- **Cost**: ~$0.15 per 1M input tokens (vs ~$3 for gpt-4o). For a demo, this is crucial
- **Speed**: Faster inference than larger models (~1-2s per classification)
- **Capability**: Strong enough for ticket classification (not a trivial reasoning task)
- **JSON mode**: Supports structured output (critical for this project)
- **Accessibility**: Wide availability, no setup required

**Alternatives Considered:**

| Model | Cost | Speed | Quality | Pros | Cons |
|-------|------|-------|---------|------|------|
| gpt-4o | $3/1M tokens | 2-3s | Excellent | Most accurate | Too expensive for demo |
| gpt-3.5-turbo | $0.50/1M tokens | Fast | Good | Cheaper | Less accurate for nuance |
| Claude 3.5 Sonnet | Similar to gpt-4o | 2-3s | Excellent | Great for reasoning | No JSON mode guarantee |
| Open-source (Llama) | Free (self-hosted) | 5-10s | Medium | Free, private | Needs GPU, maintenance |
| Smaller models (Gemini nano) | Cheap | Very fast | Medium | Great for edge | Limited reasoning |

**Senior Engineer's Follow-Up:**
> "You chose gpt-4o-mini for cost. But if your SLA is <500ms per classification, would you still use it?"

**Answer:** No. I'd need a fine-tuned smaller model (distilled from gpt-4o) or a local model. The tradeoff is accuracy vs latency vs cost. For <500ms, I'd probably use a smaller fine-tuned model or a local Llama variant.

> "What if you needed 10,000 tickets classified per hour?"

**Answer:** gpt-4o-mini would cost ~$1-2/hour (reasonable). But batching would help: use `/classify/batch` endpoint to reduce overhead. Beyond that, I'd implement:
- Async queuing (Celery + Redis)
- Background workers
- Caching for duplicate tickets
- Fine-tuning on domain-specific data to use a cheaper model

---

## Structured Outputs & JSON Mode

### What is JSON Mode?

JSON mode is a feature in modern LLMs that forces the model to return valid JSON. Instead of:
```
"Ticket router says: { "category": "Billing" }"
```

With JSON mode, the response is **guaranteed** to be:
```json
{"category": "Billing", "priority": "High", ...}
```

### Why Use It?

**Problem without JSON mode:**
- Model might forget to include a field: `{"category": "Billing"}` (missing priority, team, etc.)
- Model might use markdown formatting: `\`\`\`json\n{"category": ...}\`\`\``
- Parser crashes, fallback activates, user gets low-confidence response

**Solution with JSON mode:**
- Guaranteed valid JSON
- All fields present (if the model respects the schema)
- Parser never crashes on malformed JSON
- Confidence stays high because the model followed the contract

### How Do We Enforce the Schema?

**Two layers:**

1. **LLM layer** (in `model.py`):
   ```python
   response_format={"type": "json_object"}
   ```
   This tells the LLM: "Your response must be valid JSON."

2. **Application layer** (in `classifier.py`):
   ```python
   if not REQUIRED_KEYS.issubset(result.keys()):
       return fallback("Model response missing required fields.")
   ```
   Even if the LLM breaks the contract, we catch it and return a fallback.

### Senior Engineer's Questions:

> "What if the model returns valid JSON but with the wrong types? E.g., `"confidence": "high"` instead of `0.85`?"

**Answer:** Good catch. JSON mode doesn't validate types, just JSON syntax. We should add Pydantic validation:
```python
from pydantic import BaseModel

class Classification(BaseModel):
    category: str
    priority: str
    assigned_team: str
    confidence: float  # Pydantic will reject "high"
    reasoning: str
```

Then:
```python
result = Classification(**response.json())  # Raises ValidationError if types wrong
```

> "What's the cost of JSON mode vs regular mode?"

**Answer:** Typically ~5-10% more tokens (the model needs extra compute to constrain output). For 10,000 calls, that's maybe $0.20 extra. Worth it for reliability.

---

## Zero-Shot vs Few-Shot Prompting

### Zero-Shot Prompting

**Definition:** Give the model a task with no examples.

```
System: "You are a ticket router. Classify this ticket into one of: Billing, Technical, Account, Feature Request, Other."
User: "I was charged twice."
```

**Pros:**
- Fastest (fewer tokens in context)
- Cheapest (no examples = fewer input tokens)
- Works for simple tasks

**Cons:**
- Lower accuracy on nuanced tasks
- Model might not follow the exact output format
- Sensitive to prompt wording

---

### Few-Shot Prompting

**Definition:** Give the model examples of the task before the actual input.

```
System: "You are a ticket router..."
User: "I was charged twice."
Assistant: {"category": "Billing", "priority": "High", ...}
User: "I can't log in."
Assistant: {"category": "Account", "priority": "High", ...}
User: [ACTUAL TICKET]
```

**Pros:**
- Higher accuracy (~5-15% improvement on complex tasks)
- Model learns the exact output format from examples
- More robust to ambiguous inputs

**Cons:**
- More tokens = higher cost (10-30% depending on example size)
- Slower inference (larger context)
- Need to choose representative examples (garbage in, garbage out)

---

### How We Implemented It

In `model.py`, we have:
```python
FEW_SHOT_EXAMPLES = [
    {"ticket": "I was charged twice...", "classification": {...}},
    {"ticket": "I can't log in...", "classification": {...}},
    {"ticket": "Can you add dark mode?", "classification": {...}},
]

def _build_messages(ticket_text, use_few_shot=False):
    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    if use_few_shot:
        for example in FEW_SHOT_EXAMPLES:
            messages.append({"role": "user", "content": example["ticket"]})
            messages.append({"role": "assistant", "content": json.dumps(...)})
    messages.append({"role": "user", "content": ticket_text})
    return messages
```

The frontend has a toggle to compare both modes on the same ticket.

---

### Senior Engineer's Grilling:

> "Your few-shot examples are hand-picked. What if they don't represent the actual distribution of tickets?"

**Answer:** Good point. In production, I'd:
1. Collect 100+ real tickets from support logs
2. Manually label them (or use majority vote from support staff)
3. Calculate which 3-5 examples maximize diversity (using clustering or uncertainty sampling)
4. Periodically re-select examples as new ticket types appear

> "What if a ticket is very similar to one of your examples? Could the model just memorize the example instead of generalizing?"

**Answer:** Possible, but unlikely for this task. The model is learning a pattern (categories, priorities), not memorizing. If I'm concerned, I'd:
1. A/B test: few-shot vs zero-shot on a holdout set of 100 real tickets
2. Measure accuracy for exact matches vs novel tickets
3. Use example diversity to force generalization (don't include near-duplicates)

> "How would you decide between zero-shot and few-shot for a new domain?"

**Answer:**
- Start with zero-shot (fast, cheap, baseline)
- If accuracy <80%, try few-shot
- If still poor, maybe the task is too hard for zero-shot LLMs; consider fine-tuning or a different approach
- Always A/B test on representative data

---

## FastAPI & Web Framework Choice

### What is FastAPI?

FastAPI is a modern Python web framework for building APIs. It's built on top of Starlette (async HTTP) and uses Pydantic for data validation.

### Why FastAPI Over Alternatives?

**Alternatives:**

| Framework | Sync/Async | Type Safety | Speed | Docs | Learning Curve | Best For |
|-----------|-----------|------------|-------|------|---|---|
| Flask | Sync | No | Slow | Good | Easy | Simple apps |
| Django | Sync | No | Slower | Great | Medium | Large monoliths |
| FastAPI | Async | Yes (Pydantic) | Fast | Excellent | Easy-Medium | APIs |
| Quart | Async | No | Fast | Poor | Medium | Async Flask |
| Falcon | Sync | No | Fast | OK | Medium | Performance |

**Why FastAPI for this project:**

1. **Type Safety**: Pydantic validates all inputs automatically
   ```python
   class TicketRequest(BaseModel):
       ticket_text: str
       use_few_shot: bool = False
   
   @app.post("/classify")
   def classify(req: TicketRequest):  # Pydantic validates req automatically
       ...
   ```
   This prevents a bug where someone sends `"use_few_shot": "yes"` (string instead of bool).

2. **Async by Default**: Great for I/O-bound operations (API calls, DB queries)
   ```python
   async def classify_ticket(...):
       response = await openai_client.chat.completions.create(...)
   ```
   
3. **Dependency Injection**: Clean middleware for auth, logging
   ```python
   def classify_ticket(
       req: TicketRequest,
       db: Session = Depends(get_db),
       current_user: User = Depends(get_current_user)
   ):
   ```
   The `Depends()` system handles dependency resolution automatically.

4. **Auto-generated OpenAPI docs**: `/docs` gives you Swagger UI for free
   ```
   http://localhost:8000/docs
   ```
   Great for testing and client integration.

---

### How Dependency Injection Works

```python
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

@app.post("/classify")
def classify_ticket(db: Session = Depends(get_db)):
    # FastAPI calls get_db(), injects the session, then calls your function
    # When your function returns, FastAPI closes the session
    ...
```

**Why this is good:**
- Resources (DB connections) are automatically cleaned up
- You can't forget to close the connection
- Easy to mock in tests

---

### Senior Engineer's Questions:

> "You're using async FastAPI, but you're not awaiting the OpenAI call in main.py. Why?"

**Answer:** Looking at the code:
```python
start = time.perf_counter()
result = classify(ticket_request.ticket_text, use_few_shot=...)
```

The `classify()` function calls `call_model()`, which synchronously calls the OpenAI SDK. For true async, I should:
```python
async def call_model_async(ticket_text):
    response = await openai_async_client.chat.completions.create(...)
    return json.loads(response.choices[0].message.content)
```

And in main.py:
```python
@app.post("/classify")
async def classify_ticket(...):
    result = await classify_async(...)
```

The tradeoff: The current implementation blocks the thread on the OpenAI call. With hundreds of concurrent requests, this could saturate all workers. But for a demo with a few users, it's fine.

> "What if you have 100 concurrent requests to /classify? How many will queue?"

**Answer:** FastAPI uses Uvicorn, which defaults to 4-8 worker processes (depending on CPU cores). Each worker can handle multiple concurrent requests via asyncio. However, since our code is **not truly async** (the OpenAI call blocks), each request will block its thread.

With 4 workers and 100 concurrent requests, ~96 will queue and wait. Response time degrades linearly.

**Fix:** Use the async OpenAI client and make all I/O async.

---

## Streamlit & Frontend Framework

### What is Streamlit?

Streamlit is a Python library for building interactive data apps with minimal boilerplate. Write Python code, Streamlit renders it as a web UI.

### Why Streamlit Over Alternatives?

**Alternatives:**

| Framework | Language | Boilerplate | Learning | State | Best For |
|-----------|----------|------------|----------|-------|----------|
| Streamlit | Python | Minimal | Very easy | Session state | Data apps, demos |
| React | JavaScript | High | Medium | Redux/Context | Complex UIs |
| Vue | JavaScript | Medium | Easy | Vuex | Interactive dashboards |
| Svelte | JavaScript | Low | Medium | Stores | Modern web apps |
| Gradio | Python | Minimal | Very easy | Limited | ML model demos |
| Dash | Python | Medium | Medium | Dcc.Store | Dashboards |

**Why Streamlit for this project:**

1. **Minimal boilerplate**: No HTML, CSS, JavaScript. Pure Python.
   ```python
   st.title("Smart Ticket Router")
   st.text_area("Enter ticket")
   if st.button("Classify"):
       result = call_api()
       st.json(result)
   ```

2. **Session state**: Remembers variables between button clicks
   ```python
   if "token" not in st.session_state:
       st.session_state.token = None
   ```
   This is crucial for our auth flow.

3. **Rapid iteration**: Change code → auto-reload in browser (watch mode)

4. **Built-in UI components**: Tabs, expanders, metrics, dataframes, charts

---

### How Streamlit Session State Works

**The Problem:**
Streamlit re-runs the entire script from top to bottom on every interaction (button click, slider, etc.). So this doesn't work:
```python
token = None
if st.button("Log in"):
    token = get_token()
    
st.write(f"Token: {token}")  # Always None! Script re-ran, token reset
```

**The Solution:**
Use `st.session_state` to persist data across reruns:
```python
if "token" not in st.session_state:
    st.session_state.token = None

if st.button("Log in"):
    st.session_state.token = get_token()

st.write(f"Token: {st.session_state.token}")  # Persists!
```

When the script re-runs, `st.session_state.token` is still there.

---

### Senior Engineer's Questions:

> "Your Streamlit app makes HTTP calls to the FastAPI backend. What if the backend is down?"

**Answer:** 
```python
try:
    response = requests.post(
        f"{API_BASE}/classify",
        json={"ticket_text": ticket_text},
        headers=auth_headers(),
        timeout=15,
    )
except requests.exceptions.RequestException as e:
    st.error(f"Could not reach the backend API. Is it running? ({e})")
    return
```

This catches connection errors, timeouts, etc. The user sees an error instead of a crash.

**But:** What if the backend is down in production? The app is unusable. Solutions:
1. **Health checks**: Periodically ping `/health` and warn the user
2. **Fallback mode**: Show cached results or a queue system
3. **Load balancer**: Multiple backend instances with failover

> "Streamlit re-runs the entire script on every interaction. Isn't that inefficient?"

**Answer:** Yes. For every button click, the script re-runs from top to bottom. This is fine for <1000 LOC, but for large apps it gets slow.

Optimizations:
1. **Caching**: Use `@st.cache_data` to cache expensive computations
   ```python
   @st.cache_data
   def load_sample_tickets():
       return json.load(open("sample_tickets.json"))
   ```
   Streamlit only re-loads if the code changes.

2. **Callbacks**: Use `on_click` to execute logic without re-running
   ```python
   def on_classify_click():
       st.session_state.result = classify(...)
   
   st.button("Classify", on_click=on_classify_click)
   ```

3. **Use fragments** (Streamlit 1.27+): Re-run only part of the script

---

## Authentication: JWT vs Sessions

### What is Authentication?

Authentication proves "you are who you claim to be." Once authenticated, you get a token/session that future requests include to prove you're still authenticated.

### JWT (JSON Web Tokens)

**How it works:**
1. User logs in → server creates a signed token: `header.payload.signature`
   - `header`: Algorithm (HS256, RS256)
   - `payload`: Claims like `{"sub": "username", "exp": 1234567890}`
   - `signature`: HMAC-SHA256(header.payload, secret_key)

2. Client stores the token and sends it on every request: `Authorization: Bearer <token>`

3. Server verifies the token:
   - Recalculate signature: HMAC-SHA256(header.payload, secret_key)
   - If it matches, the token is valid and unmodified
   - Check expiration (`exp` claim)

**Pros:**
- **Stateless**: Server doesn't need to store sessions. Just validate the signature.
- **Scalable**: Easy to run multiple servers; no session replication needed
- **Works for SPAs**: Frontend can store token and send it on every request
- **Easy to use from Streamlit**: Just store the token in `st.session_state`

**Cons:**
- **Can't revoke instantly**: Once issued, a token is valid until expiry. If a user logs out, they can still use the token
- **Token size**: Every request includes the full token (typically 200-500 bytes)
- **Refresh tokens needed**: For long-lived apps, you need separate refresh tokens

---

### Server-Side Sessions

**How it works:**
1. User logs in → server creates a session object, stores it in memory/Redis, returns session ID
2. Client stores session ID and sends it on every request: `Cookie: session_id=abc123`
3. Server looks up the session in memory/Redis

**Pros:**
- **Can revoke instantly**: Delete the session, token is invalid immediately
- **Smaller tokens**: Just a session ID (typically 32 bytes)
- **More flexible**: Store arbitrary data in the session (user preferences, etc.)

**Cons:**
- **Stateful**: Server needs to remember all sessions. Hard to scale.
- **Replication**: With multiple servers, you need shared session storage (Redis)
- **Memory overhead**: Each session is stored in memory/Redis

---

### Why JWT for This Project?

1. **Simplicity**: No Redis/session store needed. Just validate the signature.
2. **Separation of concerns**: Frontend (Streamlit) is separate from backend. JWT is perfect for this.
3. **Stateless backend**: Easy to scale horizontally (add more server instances without synchronizing state)
4. **Learning**: JWT is a critical skill for modern web dev

### Our Implementation

In `auth.py`:
```python
JWT_SECRET = os.getenv("JWT_SECRET", "dev-only-insecure-secret-change-me")

def create_access_token(username: str) -> str:
    expire = datetime.now(timezone.utc) + timedelta(hours=TOKEN_EXPIRE_HOURS)
    payload = {"sub": username, "exp": expire}
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)

def get_current_user(credentials: HTTPAuthorizationCredentials = Depends(security), db: Session = Depends(get_db)):
    try:
        payload = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
        username = payload.get("sub")
    except JWTError:
        raise HTTPException(status_code=401, detail="Invalid token")
    
    user = db.query(User).filter(User.username == username).first()
    return user
```

**Key points:**
- Token includes `{"sub": username}` (the user's identity)
- Token expires in 24 hours (`exp` claim)
- Signature is HMAC-SHA256 with a secret key
- Server validates the signature and expiry on every request

---

### Senior Engineer's Grilling:

> "Your JWT secret is `dev-only-insecure-secret-change-me`. What if someone pushes this to GitHub?"

**Answer:** Disaster. Anyone with the secret can forge tokens. In production, this must be:
1. Generated randomly: `python -c "import secrets; print(secrets.token_hex(32))"`
2. Never committed to Git (it's in `.gitignore`, but never in version history)
3. Stored in a secrets manager (AWS Secrets Manager, HashiCorp Vault, etc.)
4. Rotated periodically (changing the secret invalidates all old tokens)

> "What if a token is stolen (e.g., over HTTP)?"

**Answer:** 
- Solution 1: Use HTTPS to encrypt token in transit
- Solution 2: Use short expiry times (1 hour instead of 24 hours) to limit damage
- Solution 3: Implement refresh tokens (separate short-lived access token and long-lived refresh token)
- Solution 4: Tie token to IP/User-Agent to detect if it's being used from a different device

> "Why does get_current_user() query the database to fetch the user?"

**Answer:** The token contains the username, but not the user ID or other user data. We need:
- User ID for logging (TicketLog.user_id)
- To verify the user still exists (wasn't deleted)
- To fetch other user data if needed

Alternative: Store user ID in the token: `{"sub": user_id, "username": username}`. This avoids a DB call but uses slightly more token bytes.

> "What if the user changes their password? Is the old token still valid?"

**Answer:** Yes, the token remains valid until expiry. To force logout:
1. **Blacklist the token**: Store revoked tokens in Redis, check on every request (adds overhead)
2. **Use refresh tokens**: Access token expires in 15 minutes, user needs to refresh (requires a refresh endpoint)
3. **No action**: Let the token expire naturally (24 hours in our case)

For a support app, letting tokens expire is usually fine. For a bank, you'd blacklist immediately.

---

## Password Hashing: Bcrypt

### What is Hashing?

Hashing is a one-way function: `hash("password123") → "$2b$12$...abc123..."`

Key properties:
- **One-way**: You can't reverse the hash to get the password
- **Deterministic**: `hash("password123")` always gives the same hash
- **Collision-resistant**: Two different passwords should never hash to the same value

### Why Not Just Hash Passwords?

Consider: `hash("password123") → "abc123"`

**Problem:** If two users have the same password, their hashes are identical. An attacker can:
1. Crack the hash (brute-force or dictionary attack)
2. Compromise both users

**Solution:** Add a "salt" (random data) to each password before hashing:
```
hash("password123" + "random_salt_1") → "different_hash_1"
hash("password123" + "random_salt_2") → "different_hash_2"
```

Now the same password produces different hashes.

### Why Bcrypt?

Bcrypt is a **slow**, **salted** hash function designed specifically for passwords.

**How it works:**
```python
import bcrypt

# Hashing (includes salt generation)
salt = bcrypt.gensalt(rounds=12)  # 2^12 = 4096 iterations
hash = bcrypt.hashpw(b"password123", salt)  # "$2b$12$...(168 bytes)..."

# Verification
bcrypt.checkpw(b"password123", hash)  # True
bcrypt.checkpw(b"wrongpassword", hash)  # False
```

**Why bcrypt is good:**

1. **Salted by design**: Each call to `gensalt()` generates a new random salt
2. **Slow**: Takes ~100ms to hash (intentional! Makes brute-force expensive)
3. **Adaptive**: Can increase `rounds` parameter as computers get faster
4. **Simple**: Just `checkpw()` to verify

**Alternatives:**

| Algorithm | Speed | Salted | Adaptive | Use Case |
|-----------|-------|--------|----------|----------|
| bcrypt | 100ms | Yes | Yes | Passwords (recommended) |
| scrypt | 200ms | Yes | Yes | High security |
| argon2 | 100ms | Yes | Yes | Very secure, newer |
| SHA-256 | 1μs | No | No | Not for passwords! |
| MD5 | 1μs | No | No | Never for passwords! |

### Our Implementation

```python
def hash_password(plain_password: str) -> str:
    hashed = bcrypt.hashpw(plain_password.encode("utf-8"), bcrypt.gensalt())
    return hashed.decode("utf-8")

def verify_password(plain_password: str, hashed_password: str) -> bool:
    try:
        return bcrypt.checkpw(
            plain_password.encode("utf-8"), 
            hashed_password.encode("utf-8")
        )
    except ValueError:
        # Malformed hash in the DB
        return False
```

On register:
```python
user = User(
    username=username, 
    hashed_password=hash_password(req.password)  # Store hash, not password
)
```

On login:
```python
if verify_password(req.password, user.hashed_password):
    # Password matches
    token = create_access_token(user.username)
```

---

### Senior Engineer's Questions:

> "Why encode the password to bytes before hashing?"

**Answer:** Bcrypt expects bytes, not strings. `bcrypt.hashpw()` signature is `hashpw(password: bytes, salt: bytes)`. We encode with UTF-8 to handle international characters correctly.

> "What if the password hash in the DB is corrupted?"

**Answer:** We catch this:
```python
except ValueError:
    return False
```

If `checkpw()` gets a malformed hash, it raises `ValueError`. We catch it and treat it as a failed login (safe default).

> "How do you handle password reset?"

**Answer:** 
1. User requests password reset → generate a time-limited token
2. Send email with link: `https://app.com/reset?token=abc123`
3. User clicks link, verifies token hasn't expired, submits new password
4. Hash the new password, store it, invalidate all old sessions

In code:
```python
# Generate reset token (contains expiry)
reset_token = jwt.encode({"sub": user_id, "exp": now + 1_hour}, SECRET)

# Verify reset token
payload = jwt.decode(reset_token, SECRET)
user_id = payload["sub"]

# Update password
user.hashed_password = hash_password(new_password)
```

> "What if a user forgets their password? How do they prove it's really them?"

**Answer:** Email-based password reset is the standard:
1. User clicks "Forgot password"
2. App sends email with a time-limited reset link
3. Only someone with access to the email account can reset the password

More secure alternatives:
- 2FA (SMS/authenticator app)
- Security questions
- Recovery codes

---

## SQLAlchemy & ORM

### What is an ORM?

An ORM (Object-Relational Mapping) lets you write Python code instead of SQL:

**Without ORM (raw SQL):**
```python
cursor.execute("SELECT * FROM users WHERE username = %s", (username,))
row = cursor.fetchone()
user = User(id=row[0], username=row[1], ...)
```

**With ORM (SQLAlchemy):**
```python
user = db.query(User).filter(User.username == username).first()
```

### Why SQLAlchemy?

**Alternatives:**

| ORM | Language | Type Safe | Learning | Features | Best For |
|-----|----------|-----------|----------|----------|----------|
| SQLAlchemy | Python | Medium | Medium | Very complete | Production apps |
| Django ORM | Python (Django) | Low | Easy | Good enough | Django monoliths |
| Tortoise ORM | Python | High | Medium | Async | Modern async apps |
| Prisma | TypeScript/JS | Very high | Easy | Great DX | Full-stack JS |
| Pony | Python | Medium | Hard | Cool syntax | Niche use cases |

**Why SQLAlchemy:**
1. **Database-agnostic**: Same code works with Postgres, MySQL, SQLite, etc.
2. **Flexible**: Can write raw SQL when needed
3. **Relationship support**: Easily define foreign keys and joins
4. **Transactions**: Built-in support for ACID transactions
5. **Eager/lazy loading**: Control when related objects are fetched

---

### How Our ORM Works

In `models.py`:
```python
from sqlalchemy import Column, Integer, String, Text, DateTime, Boolean
from sqlalchemy.dialects.postgresql import JSONB
from database import Base

class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True)
    username = Column(String, unique=True, index=True)
    hashed_password = Column(String)
    created_at = Column(DateTime, default=datetime.utcnow)

class TicketLog(Base):
    __tablename__ = "ticket_logs"
    id = Column(Integer, primary_key=True)
    query = Column(Text)
    response = Column(JSONB)
    user_id = Column(Integer, nullable=True)  # Foreign key
    created_at = Column(DateTime, default=datetime.utcnow)
```

**Key points:**
- `Base` is the declarative base; all models inherit from it
- `Column()` defines database columns with types
- `primary_key=True`, `unique=True`, `index=True` add constraints
- `default=datetime.utcnow` sets the default value

### Querying

```python
# Select
user = db.query(User).filter(User.username == "alice").first()

# Insert
user = User(username="alice", hashed_password="...")
db.add(user)
db.commit()

# Update
user.hashed_password = "new_hash"
db.commit()

# Delete
db.delete(user)
db.commit()

# Complex queries
recent_tickets = db.query(TicketLog).filter(
    TicketLog.created_at > datetime.now() - timedelta(days=1)
).order_by(TicketLog.id.desc()).limit(10).all()
```

---

### Senior Engineer's Questions:

> "What happens if the INSERT fails (e.g., duplicate username)?"

**Answer:** SQLAlchemy raises an exception:
```python
from sqlalchemy.exc import IntegrityError

try:
    user = User(username="alice", hashed_password="...")
    db.add(user)
    db.commit()
except IntegrityError:
    db.rollback()
    raise HTTPException(status_code=409, detail="Username already taken")
```

If we don't catch it, the transaction is rolled back automatically.

> "What's the difference between `first()` and `one()`?"

**Answer:**
- `first()`: Returns the first result or `None`
- `one()`: Returns the result or raises an exception if != 1 result
- `all()`: Returns a list of all results

```python
user = db.query(User).filter(User.username == "alice").first()  # None or User
user = db.query(User).filter(User.username == "alice").one()  # User or NoResultFound

users = db.query(User).all()  # List of Users
```

> "How do you handle database connections?"

**Answer:** 
```python
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

engine = create_engine("postgresql://user:pass@localhost/dbname")
SessionLocal = sessionmaker(bind=engine)

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

@app.post("/classify")
def classify(db: Session = Depends(get_db)):
    # FastAPI calls get_db(), manages the session lifecycle
    ...
```

For every request, we get a fresh session. When the request ends, the session is closed (connection returned to the pool).

> "What if you have 100 concurrent requests? Won't you run out of database connections?"

**Answer:** SQLAlchemy uses a connection pool by default:
```python
engine = create_engine(
    "postgresql://...",
    pool_size=20,  # Keep 20 connections open
    max_overflow=40  # Allow 40 more temporary connections
)
```

With 100 requests:
- 20 use pooled connections immediately
- 40 more open temporary connections
- 40 more queue and wait

If you want better concurrency, use async:
```python
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession

engine = create_async_engine("postgresql+asyncpg://...", pool_size=20)

async def get_db():
    async with AsyncSession(engine) as session:
        yield session

@app.post("/classify")
async def classify(db: AsyncSession = Depends(get_db)):
    user = await db.execute(select(User).filter(User.username == "alice"))
```

---

## PostgreSQL Schema Design

### Our Schema

```sql
CREATE TABLE users (
    id SERIAL PRIMARY KEY,
    username VARCHAR UNIQUE NOT NULL,
    hashed_password VARCHAR NOT NULL,
    created_at TIMESTAMP DEFAULT NOW()
);
CREATE INDEX idx_users_username ON users(username);

CREATE TABLE ticket_logs (
    id SERIAL PRIMARY KEY,
    query TEXT NOT NULL,
    response JSONB NOT NULL,
    user_id INTEGER,
    created_at TIMESTAMP DEFAULT NOW()
);
CREATE INDEX idx_ticket_logs_user_id ON ticket_logs(user_id);
CREATE INDEX idx_ticket_logs_created_at ON ticket_logs(created_at);
```

### Design Decisions

**1. Why JSONB for the response?**

Alternative: Normalize into columns
```sql
CREATE TABLE ticket_logs (
    ...
    category VARCHAR,
    priority VARCHAR,
    assigned_team VARCHAR,
    confidence FLOAT,
    reasoning TEXT
);
```

**Pros of normalized:**
- Type-safe queries: `SELECT * FROM ticket_logs WHERE category = 'Billing'`
- Efficient indexes on individual fields
- Clear schema

**Cons of normalized:**
- Rigid schema (hard to add fields)
- Multiple columns instead of one JSON blob
- Harder to handle model changes

**Pros of JSONB:**
- Flexible (response format can change without migrations)
- Stores the exact classification result
- Easy to audit (keeps the original data)

**Cons of JSONB:**
- Harder to query (need JSON operators: `->`, `->>`)
- No type safety in the DB

We chose JSONB because:
- Classification format might evolve
- We want to audit the exact response for accuracy tracking
- Queries are mostly "get all logs for user X" (not filtering by category)

**2. Why user_id is nullable?**

Old records were created before we added user_id. Making it nullable allows them to coexist with new records. In production:
- Run a migration to populate user_id for old records
- Then make user_id NOT NULL

**3. Indexes**

```sql
CREATE INDEX idx_ticket_logs_user_id ON ticket_logs(user_id);
CREATE INDEX idx_ticket_logs_created_at ON ticket_logs(created_at);
```

These make queries fast:
- `SELECT * FROM ticket_logs WHERE user_id = 123` (fast, uses index)
- `SELECT * FROM ticket_logs ORDER BY created_at DESC LIMIT 20` (fast, uses index)

Without indexes, these would scan the entire table (slow).

---

### Senior Engineer's Questions:

> "What if you have millions of ticket logs? How do you keep queries fast?"

**Answer:** Partition by date:
```sql
CREATE TABLE ticket_logs_2024_01 PARTITION OF ticket_logs
    FOR VALUES FROM ('2024-01-01') TO ('2024-02-01');
```

Now queries on recent data are fast (only search the latest partition).

> "Should you store the LLM response in the DB at all? Isn't it redundant?"

**Answer:** Good question. Reasons to store it:
1. **Audit**: See what the model decided for every ticket
2. **Feedback**: Support staff can label tickets "correct" or "wrong" to improve the model
3. **Analysis**: Understand category distribution, which categories have low confidence, etc.
4. **Replay**: If the model breaks, you can re-classify old tickets with a new model

Trade-off: DB storage. But storage is cheap; insights are valuable.

> "How do you backup the database?"

**Answer:**
```bash
# Point-in-time backup
pg_dump ticket_router > backup_$(date +%s).sql

# Restore
psql ticket_router < backup_1234567890.sql
```

In production:
- Automated daily backups
- Replicate to a standby server (high availability)
- Test restore procedures regularly

---

## Error Handling & Resilience

### The Philosophy

Errors happen. The question is: how do we handle them gracefully?

**Bad approach:**
```python
@app.post("/classify")
def classify(req: TicketRequest):
    result = call_model(req.ticket_text)  # If this fails, user gets 500
    db.add(TicketLog(query=req.ticket_text, response=result))
    db.commit()  # If DB fails, user gets 500
    return result
```

**Better approach:**
```python
@app.post("/classify")
def classify(req: TicketRequest):
    result = call_model(req.ticket_text)  # May raise, but we retry
    
    try:
        db.add(TicketLog(query=req.ticket_text, response=result))
        db.commit()
    except Exception as e:
        db.rollback()
        print(f"[warning] could not log: {e}")  # Log but don't crash
    
    return result  # User still gets the classification
```

**Key insight:** API calls (OpenAI) are critical. DB logging is not. If the API fails, raise an error. If the DB fails, warn but continue.

---

### Our Resilience Patterns

**1. Retry logic** (in `model.py`):
```python
def call_model(ticket_text):
    max_retries = 2
    for attempt in range(max_retries):
        try:
            response = client.chat.completions.create(...)
            return json.loads(response.choices[0].message.content)
        except RateLimitError:
            if attempt < max_retries - 1:
                wait = 2 ** attempt  # 1s, 2s
                time.sleep(wait)
            else:
                raise
```

Retries on transient errors (rate limits) with exponential backoff.

**2. Input validation** (in `classifier.py`):
```python
if not ticket_text or not ticket_text.strip():
    return fallback("Empty ticket")

word_count = len(ticket_text.split())
if word_count < 5:
    return fallback("Too vague")
```

Catch bad input early before calling the model.

**3. Fallback on classification failure** (in `classifier.py`):
```python
try:
    result = call_model(ticket_text)
except Exception as e:
    return fallback(f"Classification failed: {e}")
```

If the model fails, return a valid response (Needs Clarification) instead of crashing.

**4. Best-effort logging** (in `main.py`):
```python
try:
    db.add(TicketLog(...))
    db.commit()
except Exception as e:
    db.rollback()
    print(f"[warning] could not log: {e}")
```

Log failures but don't block the response.

**5. Clear error messages**:
```python
raise HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="Invalid or expired login. Please sign in again.",
    headers={"WWW-Authenticate": "Bearer"}
)
```

Users (and developers) know what went wrong.

---

### Senior Engineer's Questions:

> "What if the OpenAI API is completely down (not a transient error)?"

**Answer:** Current code:
```python
except RateLimitError:
    if attempt < max_retries - 1:
        time.sleep(wait)
    else:
        raise
except AuthenticationError:
    raise  # Don't retry auth errors
```

If the API is down permanently:
- Retries fail after 2 attempts
- We raise an exception
- Frontend gets HTTP 500
- User sees "Classification failed"

**Better approach:**
- Implement a fallback model (smaller, faster, less accurate)
- Use a circuit breaker pattern (stop retrying if error rate is high)
- Return a degraded response ("Service temporarily unavailable, try again later")

> "How do you distinguish between 'API is down' and 'bad API key'?"

**Answer:**
```python
except AuthenticationError:
    raise AuthenticationError("Invalid API key")  # Fatal, don't retry
except RateLimitError:
    # Retry
except Exception as e:
    # Network error, maybe retry
```

- **Authentication errors** (401): Fatal. Don't retry.
- **Rate limit** (429): Transient. Retry with backoff.
- **Server errors** (5xx): Maybe transient. Retry.
- **Network errors**: Transient. Retry.

> "What if a user classifies the same ticket twice in a row? Should you cache the result?"

**Answer:** Maybe. Benefits:
- Save API cost
- Instant response

Downsides:
- Stale results (model might improve)
- Cache invalidation (when to clear cache?)
- Storage overhead

Simple approach: Cache for 1 hour using Redis:
```python
cache_key = f"classify:{hash(ticket_text)}"
cached = redis.get(cache_key)
if cached:
    return cached

result = call_model(ticket_text)
redis.setex(cache_key, 3600, json.dumps(result))  # 1 hour TTL
return result
```

---

## Retry Logic & Exponential Backoff

### What is Exponential Backoff?

When an API fails (rate limit, transient error), retrying immediately often fails again. Exponential backoff means wait longer between retries:

- Attempt 1: Immediate
- Attempt 2: Wait 2^0 = 1 second
- Attempt 3: Wait 2^1 = 2 seconds
- Attempt 4: Wait 2^2 = 4 seconds
- ...

### Why Exponential Backoff?

**Simple retry (bad):**
```python
for attempt in range(5):
    try:
        return call_api()
    except RateLimitError:
        pass  # Try again immediately
```

Problem: If the API is overloaded, immediate retries add more load. Everyone retries at the same time → thundering herd.

**With backoff (good):**
```python
for attempt in range(5):
    try:
        return call_api()
    except RateLimitError:
        if attempt < 4:
            time.sleep(2 ** attempt)  # 1s, 2s, 4s, 8s
```

Now retries are spread out. The API has time to recover.

### Our Implementation

```python
for attempt in range(max_retries):
    try:
        response = client.chat.completions.create(...)
        return json.loads(response.choices[0].message.content)
    except RateLimitError as e:
        if attempt < max_retries - 1:
            wait = 2 ** attempt
            print(f"[model] Rate limited; retrying in {wait}s...")
            time.sleep(wait)
        else:
            raise
```

With `max_retries = 2`:
- Attempt 1: Immediate
- Attempt 2: Wait 1s, then retry
- If both fail, raise the error

---

### Senior Engineer's Questions:

> "Your max_retries is hardcoded to 2. What if that's not enough?"

**Answer:** Good point. It depends on:
- How often the API is rate-limited?
- What's your SLA? (acceptable response time)

For a user-facing API, 2 retries = ~3 seconds total (1s + 2s). If that's too long, reduce retries or increase backoff factor.

> "What if OpenAI suddenly increases their rate limits? Should you adjust your code?"

**Answer:** Current code reads the `Retry-After` header from the API response (if present):
```python
if response.status_code == 429:
    retry_after = response.headers.get("Retry-After")
    # Parse and sleep for that duration
```

This is better than a hardcoded backoff, but we're not doing it. We should:
```python
except RateLimitError as e:
    if attempt < max_retries - 1:
        # Check if the error includes retry-after info
        wait = getattr(e, "retry_after", 2 ** attempt)
        time.sleep(wait)
```

> "Isn't exponential backoff inefficient? What if every user retries?"

**Answer:** With 100 concurrent users, each retrying:
- At t=0: 100 requests to OpenAI
- At t=1: 100 more requests (100 failed, all retry)
- At t=2: 100 more requests

If OpenAI can handle 50 req/s, they all fail. But with our backoff, the retry wave spreads out.

Better approach: **jitter** (randomize backoff):
```python
wait = 2 ** attempt + random.uniform(0, 1)  # 1-2s, 2-3s, 4-5s
```

This prevents the thundering herd (all clients retrying at the same time).

---

## Input Validation

### What is Input Validation?

Before processing user input, verify it's valid:
- Not empty
- Not too long
- The right type (if possible)
- Doesn't contain dangerous characters (SQL injection, XSS, etc.)

### Our Approach

In `classifier.py`:
```python
def classify(ticket_text: str) -> dict:
    if not ticket_text or not ticket_text.strip():
        return fallback("Empty ticket")
    
    ticket_text = ticket_text.strip()
    
    if len(ticket_text) > MAX_TICKET_LENGTH:
        ticket_text = ticket_text[:MAX_TICKET_LENGTH]
    
    word_count = len(ticket_text.split())
    if word_count < 5:
        return fallback("Too vague")
    
    ...
```

In `main.py` (Pydantic):
```python
class TicketRequest(BaseModel):
    ticket_text: str
    use_few_shot: bool = False
```

Pydantic automatically validates:
- `ticket_text` is a string (not an int, object, etc.)
- `use_few_shot` is a bool (true/false, not "yes"/"no")

If validation fails, Pydantic returns HTTP 422:
```json
{
    "detail": [
        {
            "loc": ["body", "ticket_text"],
            "msg": "field required",
            "type": "value_error.missing"
        }
    ]
}
```

---

### Senior Engineer's Questions:

> "What if someone sends 1MB of text as the ticket?"

**Answer:**
```python
MAX_TICKET_LENGTH = 5000

if len(ticket_text) > MAX_TICKET_LENGTH:
    ticket_text = ticket_text[:MAX_TICKET_LENGTH]
```

We truncate silently and note it in reasoning. Better approaches:
1. Reject with HTTP 413 (Payload Too Large)
2. Validate in Pydantic:
   ```python
   class TicketRequest(BaseModel):
       ticket_text: str = Field(..., max_length=5000)
   ```

> "What if someone injects SQL? E.g., ticket_text = `'; DROP TABLE users; --`"

**Answer:** We're using SQLAlchemy ORM, so parameterized queries protect us:
```python
db.query(User).filter(User.username == username).first()
```

SQLAlchemy automatically parameterizes the username, so SQL injection is impossible.

If we used raw SQL:
```python
cursor.execute(f"SELECT * FROM users WHERE username = '{username}'")  # VULNERABLE!
```

Then injection would work. Always use parameterized queries.

> "What if someone sends JavaScript in the ticket text?"

**Answer:**
- If we display the ticket in HTML without escaping, XSS is possible
- In our Streamlit app, we just display it as text or JSON, not HTML
- Streamlit auto-escapes by default

If we had a web frontend (React), we'd escape:
```jsx
<div>{ticket_text}</div>  // Safe, React escapes by default
<div dangerouslySetInnerHTML={{__html: ticket_text}} />  // DANGEROUS!
```

---

## Testing Strategy

### Why Test?

1. **Confidence**: Know your code works before users use it
2. **Regression detection**: Catch bugs introduced by changes
3. **Documentation**: Tests show how to use the code
4. **Refactoring safety**: Change code without breaking it

### Our Testing Approach

15 pytest tests in `test_classifier.py`, organized by criteria:

**C1: JSON Validity & All Fields**
- Test 10+ diverse inputs
- Verify output is valid JSON
- Verify all required fields present

**C2: Edge Cases**
- Angry tone (shouldn't affect priority)
- Very short messages (<5 words)
- Ambiguous tickets (span 2+ categories)

**C3: Fallback Behavior**
- API failure (exception)
- Malformed JSON response
- Missing fields in response
- Empty input

**C4: Consistency**
- Same input twice → same output
- Multiple inputs → valid values

### Key Choices

**Mocking instead of real API calls:**
```python
with patch("classifier.call_model") as mock_model:
    mock_model.return_value = {
        "category": "Billing",
        "priority": "High",
        ...
    }
    result = classify("I was charged twice")
```

Why:
- No API key needed
- Tests run in <100ms (vs 2s per real API call)
- Deterministic (always same output)
- Cheap (no API costs)

**No database tests:**
```python
# We don't test this:
db.add(TicketLog(...))
db.commit()
```

Why:
- Need a test database
- DB behavior is external (not our code)
- Logging is best-effort; failures don't break the app
- Full integration tests handle DB testing

---

### Senior Engineer's Questions:

> "Your tests mock call_model(). But what if the mock behaves differently than the real model?"

**Answer:** Valid concern. Solutions:
1. **Contract testing**: Mock only returns valid responses (passes our validation)
2. **Integration tests**: Periodically test with real API on a staging environment
3. **Snapshot tests**: Test with real API, save outputs, assert new outputs match

We chose mocking for speed, but we should have:
```python
# Weekly job that runs against real API
def test_real_api():
    result = classify("I was charged twice")
    assert result["category"] in VALID_CATEGORIES
    assert 0 <= result["confidence"] <= 1
```

> "What if the model changes behavior (e.g., gpt-4o-mini gets updated)?"

**Answer:** Our tests only mock, so they won't catch model changes. Solutions:
1. **Golden dataset**: Classify a fixed set of tickets, save outputs
   ```
   {"ticket": "I was charged twice", "expected_category": "Billing", "expected_priority": "High"}
   ```
   Periodically re-classify and compare

2. **Confidence monitoring**: Alert if average confidence drops significantly
3. **Support feedback loop**: Collect tickets marked "wrong" and retrain

> "You don't test the API endpoints (/classify, /login, etc.)?"

**Answer:** Good point. We should add integration tests:
```python
def test_classify_endpoint():
    # Create test user
    response = requests.post("/register", json={"username": "test", "password": "test"})
    token = response.json()["access_token"]
    
    # Classify ticket
    response = requests.post(
        "/classify",
        json={"ticket_text": "I was charged twice"},
        headers={"Authorization": f"Bearer {token}"}
    )
    assert response.status_code == 200
    assert response.json()["category"] in VALID_CATEGORIES
```

This tests the full request/response cycle, Pydantic validation, auth, etc.

---

## Mocking & Unit Testing

### What is Mocking?

A "mock" is a fake object that replaces a real one for testing. Instead of calling the real OpenAI API, the mock returns a pre-set response.

```python
from unittest.mock import patch

with patch("classifier.call_model") as mock:
    mock.return_value = {"category": "Billing", ...}
    
    result = classify("I was charged twice")
    # Uses the mock instead of the real call_model()
    assert result["category"] == "Billing"
```

### Why Mock?

1. **Speed**: Mock returns instantly; real API takes 2+ seconds
2. **Cost**: No API calls = no charges
3. **Determinism**: Same input always gives same output
4. **Isolation**: Test the `classify()` function, not the OpenAI API
5. **Reliability**: Don't depend on external services

### When NOT to Mock?

1. **Integration testing**: Test the full flow (including API)
2. **Contract testing**: Mock only behaves as real API does
3. **Performance testing**: Use real API to measure latency

### Our Mocking Strategy

```python
# Mock at the boundary (where we call external services)
with patch("classifier.call_model") as mock:
    ...

# Don't mock things in our control
# (Don't mock hash_password, jwt.encode, db.query, etc.)
```

This tests our logic while isolating external dependencies.

---

### Senior Engineer's Questions:

> "What if call_model() is updated to take new parameters? Won't your tests break?"

**Answer:** Yes. If we change `call_model()` signature:
```python
# Old
def call_model(ticket_text):
    ...

# New
def call_model(ticket_text, use_few_shot=False):
    ...
```

Tests still pass because the mock accepts any arguments:
```python
mock_model.return_value = ...
result = classify("...", use_few_shot=True)  # No error, mock is flexible
```

But the real function might fail. Solution:
```python
# Mock only specific arguments
mock_model = MagicMock()
mock_model.return_value = {...}

# Verify the call
result = classify("...", use_few_shot=True)
mock_model.assert_called_once_with("...", use_few_shot=True)
```

> "How do you test error handling if the mock always succeeds?"

**Answer:**
```python
# Test the happy path
with patch("classifier.call_model") as mock:
    mock.return_value = {..}
    result = classify("..")
    assert result["category"] == "Billing"

# Test error path
with patch("classifier.call_model") as mock:
    mock.side_effect = Exception("API error")
    result = classify("..")
    assert result["category"] == "Needs Clarification"  # Fallback
```

`side_effect` makes the mock raise an exception.

---

## API Design & REST Conventions

### What is REST?

REST (Representational State Transfer) is a style of API design using HTTP verbs and URLs:

| Method | Endpoint | Action |
|--------|----------|--------|
| POST | `/register` | Create user |
| POST | `/login` | Create session |
| POST | `/classify` | Create classification |
| GET | `/tickets` | Read classification history |
| GET | `/tickets/{id}` | Read one classification |
| PUT | `/tickets/{id}` | Update classification |
| DELETE | `/tickets/{id}` | Delete classification |

### Our API

```python
POST /register           # Create user + get token
POST /login             # Authenticate + get token
POST /classify          # Classify one ticket
POST /classify/batch    # Classify multiple tickets
GET  /tickets           # List user's classification history
GET  /health            # Health check (no auth)
```

### Design Decisions

**1. Why POST for /classify?**

Could be GET:
```
GET /classify?ticket_text=I+was+charged+twice
```

We chose POST because:
- Ticket text can be long (>2000 characters); URL length is limited
- POST is for "creating" (classification is a new resource)
- POST allows complex request bodies (future features like metadata)

**2. Why `/classify/batch` instead of `POST /batch/classify`?**

Could be `/batch/classify`. We chose `/classify/batch` because:
- Parallel structure with `/classify`
- Easier to understand as a variant of `/classify`
- Consistent with OpenAI API (`/chat/completions` vs `/embeddings`)

**3. Why separate `/register` and `/login`?**

Could combine:
```
POST /auth {"action": "register", "username": "..", "password": ".."}
```

We separated because:
- Clear intent (register vs login)
- Idempotency differs (login is safe to retry, register is not)
- Different error handling

---

### Senior Engineer's Questions:

> "Should /classify require authentication?"

**Answer:** Yes, in our implementation. Why:
- Log who classified which ticket
- Rate limit per user
- User can query their own history via /tickets

Alternative: Allow anonymous classification (any requests.post("/classify") works). This:
- Makes testing easier (no auth needed)
- Better for public APIs
- Hard to track usage per user

> "What about /tickets? Should it be paginated?"

**Answer:** Yes, it should. Currently:
```python
@app.get("/tickets")
def list_tickets(limit: int = 20):
    logs = db.query(TicketLog).filter(...).order_by(...).limit(limit).all()
    return [...]
```

This returns up to 20 results. Better:
```python
def list_tickets(limit: int = 20, offset: int = 0):
    logs = db.query(TicketLog).filter(...).order_by(...).offset(offset).limit(limit).all()
    return {
        "results": [...],
        "total": db.query(TicketLog).count(),  # Total number of tickets
        "limit": limit,
        "offset": offset
    }
```

Now client can do:
```
GET /tickets?limit=20&offset=0   # Page 1
GET /tickets?limit=20&offset=20  # Page 2
```

> "What about caching? Should /tickets be cached?"

**Answer:** It depends:
- /tickets is user-specific, not expensive (single DB query)
- Cache-control: `no-cache` (always fetch fresh, but client can revalidate)
- Or: `max-age=60` (cache for 60s, helps repeated page loads)

```python
@app.get("/tickets")
def list_tickets(...):
    return Response(
        {..},
        headers={"Cache-Control": "max-age=60"}
    )
```

---

## State Management in Streamlit

### The Problem

Streamlit re-runs the entire script from top to bottom on every interaction (button click, slider, etc.).

```python
token = None

if st.button("Log in"):
    token = "abc123"
    
if token:
    st.write("Logged in!")
else:
    st.write("Please log in")
```

**Problem:** Script re-runs after the button click. `token` is reset to `None`. The "Logged in!" message never shows.

### The Solution: Session State

```python
if "token" not in st.session_state:
    st.session_state.token = None

if st.button("Log in"):
    st.session_state.token = "abc123"
    
if st.session_state.token:
    st.write("Logged in!")
else:
    st.write("Please log in")
```

Now `st.session_state.token` persists across reruns.

### How It Works Under the Hood

Streamlit stores session state in memory:
```
{
    "session_id_123": {
        "token": "abc123",
        "username": "alice",
        ...
    },
    "session_id_456": {
        "token": "xyz789",
        ...
    }
}
```

Each browser tab gets a unique session ID. When the script reruns, Streamlit looks up the session and restores state.

### Our Implementation

```python
if "token" not in st.session_state:
    st.session_state.token = None
    st.session_state.username = None

if st.session_state.token:
    router_screen()  # Show the app
else:
    login_screen()  # Show login form
```

**Login flow:**
1. User clicks "Log in"
2. `_authenticate()` is called
3. We fetch the token from the API
4. We store it: `st.session_state.token = token`
5. We rerun: `st.rerun()`
6. Script re-runs, checks token, shows router_screen()

**Logout flow:**
1. User clicks "Log out"
2. `st.session_state.token = None`
3. `st.rerun()`
4. Script re-runs, checks token (None), shows login_screen()

---

### Senior Engineer's Questions:

> "If I have 1000 users, does Streamlit store 1000 session states in memory?"

**Answer:** Yes, each user has their own session state in the server's memory. For 1000 users, that's 1000 dictionaries. This is fine for small data, but problematic at scale.

Solutions:
- **Redis backend**: Store session state in Redis instead of memory
- **Database**: Persist state to PostgreSQL
- **Horizontal scaling**: Run multiple Streamlit servers behind a load balancer (need shared session store)

For a hobby project, in-memory is fine.

> "What if the Streamlit server restarts? Do users lose their session?"

**Answer:** Yes, all in-memory state is lost. Solutions:
- Cache to localStorage (browser-side):
  ```javascript
  localStorage.setItem("token", token)
  ```
- But then tokens are stored in the browser (security risk)

For production: Use a persistent session store (Redis, database).

> "Streamlit reruns the entire script. Won't this be inefficient for large scripts?"

**Answer:** Yes. For 1000+ LOC, reruns get slow. Optimizations:
1. **Caching**: `@st.cache_data` and `@st.cache_resource`
   ```python
   @st.cache_data
   def load_config():
       return json.load(open("config.json"))
   ```

2. **Callbacks**: Use `on_click` to avoid reruns
   ```python
   def on_click():
       st.session_state.result = expensive_computation()
   
   st.button("Compute", on_click=on_click)
   ```

3. **Containers**: Render only parts of the app that changed
   ```python
   container = st.container()
   if condition:
       with container:
           st.write("Dynamic content")
   ```

---

## Security: Secrets Management

### What Are Secrets?

Secrets are sensitive values that should never be hardcoded:
- API keys (OPENAI_API_KEY)
- Database passwords (DB_PASSWORD)
- JWT signing key (JWT_SECRET)
- OAuth tokens
- Private encryption keys

### Why Not Hardcode?

```python
# BAD
API_KEY = "sk-abc123def456"
JWT_SECRET = "super-secret-key"
DB_PASSWORD = "postgres123"
```

Problems:
- Visible in version control (Github, GitLab, etc.)
- Visible in compiled code (bytecode, binaries)
- Everyone with code access can use the secrets
- Hard to rotate (change values) without code changes

### Our Approach

```python
# .env (NOT committed to Git)
OPENAI_API_KEY=sk-...
JWT_SECRET=...
DB_PASSWORD=...
```

In code:
```python
import os
from dotenv import load_dotenv

load_dotenv()
API_KEY = os.getenv("OPENAI_API_KEY")

if not API_KEY:
    raise RuntimeError("OPENAI_API_KEY not set")
```

In `.gitignore`:
```
.env
```

In `.env.example` (committed to Git):
```
OPENAI_API_KEY=sk-your-key-here
JWT_SECRET=change-me
DB_PASSWORD=your_password
```

### Why This Works

1. **`.env` is excluded from Git**: Secrets never committed
2. **`.env.example` is safe**: No real values, just placeholders
3. **Clear setup**: New developers copy `.env.example` and fill in real values
4. **Environment-specific**: Dev, staging, prod can have different values

### Production-Grade Secrets Management

For production, `.env` files are not enough:

**AWS Secrets Manager:**
```python
import boto3

client = boto3.client("secretsmanager")
secret = client.get_secret_value(SecretId="prod/openai_api_key")
API_KEY = secret["SecretString"]
```

**HashiCorp Vault:**
```python
import hvac

client = hvac.Client(url="https://vault.example.com")
secret = client.secrets.kv.read_secret_version(path="prod/openai")
API_KEY = secret["data"]["data"]["key"]
```

**Google Cloud Secret Manager:**
```python
from google.cloud import secretmanager

client = secretmanager.SecretManagerServiceClient()
name = client.secret_version_path("project-id", "openai-key", "latest")
response = client.access_secret_version(request={"name": name})
API_KEY = response.payload.data.decode("UTF-8")
```

---

### Senior Engineer's Questions:

> "What if someone commits `.env` to Git by accident?"

**Answer:** It's happened to many developers. Once it's in Git history, it's permanently there (even if you delete it). Solution:
1. Rotate the secret immediately (change API keys, passwords)
2. Use `git-filter-branch` or `BFG` to rewrite history (hard)
3. Set up a Git hook to prevent committing `.env`:
   ```bash
   # .git/hooks/pre-commit
   if git diff --cached --name-only | grep -q \.env; then
       echo "Error: .env file detected. Use .env.example instead."
       exit 1
   fi
   ```

> "Should you store the `.env.example` in Git?"

**Answer:** Yes. It's a template, not secrets. It documents what environment variables are needed and helps new developers set up.

> "What about environment variables in Docker? Are they secure?"

**Answer:** No. If you do:
```dockerfile
ENV OPENAI_API_KEY=sk-abc123
```

The key is baked into the Docker image. Anyone with access to the image can extract it.

Better:
```dockerfile
# Don't include API key
# Instead, pass it at runtime:
docker run -e OPENAI_API_KEY=$KEY myapp
```

Or use Docker secrets:
```bash
docker secret create openai_key -  # Interactively input key
```

---

## Security: SQL Injection & XSS

### SQL Injection

**What is it?**

Inserting SQL code via user input to modify the query:

```python
username = "admin' OR '1'='1"
query = f"SELECT * FROM users WHERE username = '{username}'"
# Becomes: SELECT * FROM users WHERE username = 'admin' OR '1'='1'
# This returns all users!
```

### How We Prevent It

Using SQLAlchemy ORM (parameterized queries):
```python
user = db.query(User).filter(User.username == username).first()
# SQLAlchemy converts to:
# SELECT * FROM users WHERE username = %s
# Parameters: [username]
# The DB driver safely escapes the username
```

Even if `username = "admin' OR '1'='1"`, it's treated as a literal string, not SQL.

### Cross-Site Scripting (XSS)

**What is it?**

Injecting JavaScript via user input:

```html
<!-- Vulnerable React -->
<div dangerouslySetInnerHTML={{__html: ticket_text}} />
<!-- If ticket_text = "<img src=x onerror=alert('hacked')>" -->
<!-- The script runs and alerts the user -->
```

### How We Prevent It

In Streamlit, text is auto-escaped by default:
```python
st.write(ticket_text)  # Safe, auto-escapes HTML
st.write(f"Text: {ticket_text}")  # Safe

# Only dangerous if using:
st.markdown(f"**{ticket_text}**")  # If ticket_text has `<script>` tags
```

For a web frontend (React):
```jsx
<div>{ticket_text}</div>  // Safe, auto-escaped
<div dangerouslySetInnerHTML={{__html: ticket_text}} />  // DANGEROUS
```

---

### Senior Engineer's Questions:

> "What if the database returns malicious data?"

**Answer:** The data itself isn't malicious; it's just text. But if you display it without escaping, XSS can happen:
```jsx
// DB stores: <img onerror=alert('hacked')>
// React displays it:
<div>{ticket_text}</div>  // Safe, auto-escaped
<div dangerouslySetInnerHTML={{__html: ticket_text}} />  // UNSAFE
```

Always escape user-controlled data when rendering to HTML/JavaScript.

> "What about CSRF (Cross-Site Request Forgery)?"

**Answer:** CSRF attacks exploit cookies:
```javascript
// Attacker website has:
<img src="https://app.com/classify?ticket_text=malicious" />
// Your browser sends the request with your cookies/tokens
// The app thinks you meant to classify this ticket
```

Prevention:
- Use CSRF tokens (server generates, client includes)
- Use SameSite cookie attribute: `Set-Cookie: session=abc; SameSite=Strict`
- Use POST instead of GET for state-changing operations

We use JWT (not cookies), so CSRF is not a concern for us.

---

## Performance & Latency

### Where is Time Spent?

For a typical `/classify` request:

```
Network overhead:        ~10ms (HTTP request/response)
OpenAI API call:         ~1000-2000ms (model inference)
Database logging:        ~5-50ms (insert + commit)
Python code:             <1ms (classify logic)
```

**Total: ~1000-2000ms per classification**

### Latency Breakdown

```
Request arrives → FastAPI validation (pydantic) → 1ms
Call OpenAI API → 1000-2000ms (slow!)
Log to DB → 10ms (fast, but could be async)
Return response → 1ms
Total: 1000-2000ms
```

### Optimization Strategies

**1. Async Database Logging**
```python
@app.post("/classify")
async def classify_ticket(...):
    result = call_model(...)  # 1000ms
    
    # Fire and forget (don't wait for DB)
    asyncio.create_task(log_to_db(result))
    
    return result  # Return immediately
```

Pro: User gets response 10ms faster
Con: Log might fail silently; audit trail might be incomplete

**2. Model Caching**
```python
cache_key = f"classify:{hash(ticket_text)}"
cached = redis.get(cache_key)
if cached:
    return cached  # 0ms instead of 1000ms
```

Pro: Instant response for duplicate tickets
Con: Stale results if model improves

**3. Batch Classification**
```python
# Call OpenAI with 10 tickets in one request
response = client.chat.completions.create(
    messages=[...],  # 10 tickets
)
# Per-ticket cost: 100ms instead of 1000ms
```

**4. Use a Faster Model**
Switch from gpt-4o-mini to GPT-3.5-turbo:
- Cost: ~33% cheaper
- Speed: ~20% faster
- Accuracy: ~10% worse

Tradeoff depends on your tolerance.

**5. Local Model (No Network)**
Use a local LLM (Llama 2, Mistral):
- Cost: Free (self-hosted)
- Speed: 100-500ms (depends on GPU)
- Accuracy: ~20% worse

---

### Senior Engineer's Questions:

> "How do you set an SLA (Service Level Agreement) for classification latency?"

**Answer:** It depends on the use case:
- **Real-time chat**: <500ms (user expects instant response)
- **Batch processing**: <5s per ticket
- **Async email**: <1 minute (send email later)

If SLA is <500ms, gpt-4o-mini is too slow. Switch to a faster model or local LLM.

> "What if you need to process 10,000 tickets/day?"

**Answer:** 
- Batch endpoint: Process 100 tickets in one request (~100s)
- Async queue: Queue tickets, process in background
- Parallelization: Classify multiple tickets concurrently

Example:
```python
import asyncio

async def classify_batch_concurrent(tickets):
    tasks = [call_model_async(t) for t in tickets]
    return await asyncio.gather(*tasks)

# Classify 100 tickets concurrently
results = await classify_batch_concurrent(100_tickets)  # ~2s instead of 200s
```

---

## Scalability

### What is Scalability?

Can your system handle more users/requests without breaking?

**Metrics:**
- Requests per second (RPS)
- Concurrent users
- Data size (GB of logs)
- Cost per request

### Current Bottlenecks

1. **FastAPI server**: Defaults to 4-8 worker processes
   - Each worker can handle ~10-20 concurrent requests (with async I/O)
   - Total: ~40-160 concurrent requests (very low)

2. **Database**: Single Postgres instance
   - Can handle ~100s of concurrent connections
   - But queries might get slow under load

3. **OpenAI API**: Rate limits
   - ~500k requests/min for most customers
   - Cost: $0.0015 per ticket × 10,000/day = $15/day

### How to Scale

**Vertical Scaling (Bigger Machine):**
```
FastAPI + Postgres on a single beefy server
Pros: Simple
Cons: Single point of failure, eventually maxes out
```

**Horizontal Scaling (More Machines):**
```
Load balancer → [FastAPI server 1, 2, 3, ...]
           ↓
        [Postgres cluster with replicas]
           ↓
        [Redis for caching]
```

Requires:
- Load balancer (nginx, AWS ALB)
- Shared session/cache store (Redis)
- Database replication
- Async task queue (Celery + Redis)

**Diagram:**
```
[Load Balancer]
    ↓
    ├→ [FastAPI-1] ──→ [Postgres Primary]
    ├→ [FastAPI-2] ──→ [Postgres Replica]
    └→ [FastAPI-3] ──→ [Postgres Replica]

[Task Queue] ← [Background Workers]
[Redis] ← [Caching]
```

### Capacity Planning

Current system:
- **RPS**: ~10-20 (depending on API latency)
- **Concurrent users**: ~10-20
- **Cost**: ~$15/day (OpenAI API)
- **Storage**: ~10GB per 1M tickets

Scaling to 10,000 RPS:
- Need ~500 FastAPI instances (or 1 server with 500 workers)
- Need database sharding (split by user_id or region)
- Cost: ~$15,000/day (OpenAI API)

---

### Senior Engineer's Questions:

> "How do you monitor scalability? What metrics would you track?"

**Answer:**
- **Response latency**: p50, p95, p99 (median, 95th, 99th percentile)
  ```
  Grafana dashboard:
  - Average latency
  - 95th percentile latency (what power users experience)
  - Error rate (% of requests that failed)
  ```

- **System resources**:
  - CPU usage
  - Memory usage
  - Disk I/O
  - Network bandwidth

- **Business metrics**:
  - RPS (requests per second)
  - Cost per request
  - Availability (uptime %)

> "How would you load test this system?"

**Answer:** Use a tool like Apache JMeter or `locust`:
```python
from locust import HttpUser, task

class TicketUser(HttpUser):
    @task
    def classify(self):
        self.client.post(
            "/classify",
            json={"ticket_text": "I was charged twice"},
            headers={"Authorization": f"Bearer {token}"}
        )

# Run with:
# locust -f locustfile.py -u 1000 -r 100 http://localhost:8000
# Simulates 1000 users, spawn rate 100/sec
```

Observe:
- How does latency increase as users increase?
- At what point does the system break?
- Which component is the bottleneck (CPU, DB, API)?

> "The database becomes a bottleneck at 1000 RPS. How do you scale it?"

**Answer:**
1. **Replicas**: Add read replicas for `/tickets` queries (read-heavy)
2. **Sharding**: Split logs by `user_id % num_shards` (distributes load)
3. **Caching**: Redis caches recent logs (avoids DB queries)
4. **Archiving**: Move old logs to S3 (cheaper storage, slower access)

```
Current:
[Postgres Primary] ← All writes (logs)

Scaled:
[Postgres Primary] ← All writes
     ↓
[Postgres Replica-1, 2, 3] ← Read `/tickets` queries
[Redis] ← Cache hot data
[S3] ← Archive old logs
```

---

## Closing Questions

These are the toughest questions a senior engineer might ask:

### 1. **Why This Project?**
> "Why did you choose to build a ticket router instead of a CRUD app or a real-time chat?"

**Good answer:** 
- Ticket routing is a realistic business problem
- Demonstrates LLM integration (critical skill for 2024+)
- Combines frontend (Streamlit), backend (FastAPI), database, auth, testing
- Shows tradeoff decisions (zero-shot vs few-shot, JWT vs sessions, etc.)

### 2. **What Would You Change?**
> "If you had 2 more weeks, what would you improve?"

**Good answer:**
- Async everywhere (API calls, DB, logging)
- Fine-tune on real support tickets for better accuracy
- A/B testing framework (compare model versions)
- Monitoring/alerting (track accuracy, latency, costs)
- Rate limiting (prevent abuse)
- Refresh tokens (better auth)
- Database migrations (Alembic)
- Admin dashboard (view logs, manage categories)

### 3. **Production Readiness**
> "Is this production-ready? What's missing?"

**Good answer:**
- ✓ Auth (JWT, bcrypt)
- ✓ Error handling (retries, fallbacks, logging)
- ✓ Input validation (Pydantic)
- ✓ Testing (15 tests)
- ✗ Monitoring/observability (no Prometheus, no logs to ELK)
- ✗ Rate limiting (could DoS the API)
- ✗ HTTPS/TLS (transport security)
- ✗ CORS (cross-origin requests)
- ✗ Database backups (for data durability)
- ✗ Secrets rotation (change API keys periodically)
- ✗ Compliance (SOC 2, GDPR, data retention)

### 4. **Security Audit**
> "Walk me through a security audit of this code."

**Good answer:**
- ✓ Secrets in .env, not hardcoded
- ✓ Passwords hashed (bcrypt)
- ✓ SQL injection prevented (parameterized queries)
- ✓ XSS prevented (Streamlit auto-escapes)
- ✓ JWT tokens signed
- ✗ No HTTPS (credentials in plaintext over HTTP)
- ✗ No rate limiting (brute-force `/login`)
- ✗ No CSRF protection (but not vulnerable because we use JWT, not cookies)
- ✗ No input size limits (except 5000 char truncation)
- ✗ No audit logging (who did what and when?)

### 5. **Biggest Mistake**
> "What's the biggest mistake you made building this?"

**Good answer:** (Be honest)
- Not using async everywhere (limits scalability)
- Mocking the API in tests (doesn't catch model changes)
- Not implementing monitoring (don't know how the system performs)
- Using Streamlit for frontend (great for demos, but limited for production UIs)

### 6. **You Have $100k Runway, What's Next?**
> "Imagine you have $100k and 3 months to productionize this. What do you do?"

**Good answer:**
- $10k: Infrastructure (AWS, monitoring, CI/CD)
- $20k: Engineering (async, fine-tuning, monitoring)
- $30k: Compliance (security audit, GDPR, SOC 2)
- $20k: Hiring (1-2 engineers to help)
- $10k: Customer support, documentation

Priorities:
1. Accuracy (fine-tune model on real data)
2. Reliability (monitoring, alerting)
3. Scalability (async, load testing)
4. Security (audit, compliance)

---

## Study Guide

If you want to prepare for a senior engineer interview or code review on this project:

1. **Read the code** (understand every line)
2. **Run the system** (test it end-to-end)
3. **Modify the code** (add features, fix bugs)
4. **Answer the questions** above (out loud, as if in an interview)
5. **Explain the tradeoffs** (why this over that)
6. **Think about scale** (what breaks at 10,000 RPS?)
7. **Challenge yourself** (would a senior engineer approve this for production?)

Good luck! 🚀

