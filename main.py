import time
from typing import Optional

from fastapi import Depends, FastAPI, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from auth import (
    create_access_token,
    get_current_user,
    hash_password,
    verify_password,
)
from classifier import classify
from database import get_db, init_db
from models import TicketLog, User

app = FastAPI(title="Smart Ticket Routing")


@app.on_event("startup")
def on_startup():
    # If the database is unreachable at startup we log a warning but let the API
    # come up anyway, so the classifier can still be demoed. (A1' resilience.)
    try:
        init_db()
    except Exception as e:  # pragma: no cover - depends on external DB
        print(f"[startup] WARNING: could not initialize database: {e}")


# --- Request/response shapes (Pydantic validates these automatically) -------
class TicketRequest(BaseModel):
    ticket_text: str
    use_few_shot: bool = False


class TicketResponse(BaseModel):
    category: str
    priority: str
    assigned_team: str
    confidence: float
    reasoning: Optional[str] = Field(
        default=None, description="Reasoning for the classification, max 12 words"
    )
    processing_ms: float = Field(
        description="Time spent classifying this ticket, in milliseconds"
    )


class RegisterRequest(BaseModel):
    username: str
    password: str


class LoginRequest(BaseModel):
    username: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    username: str


# --- Auth endpoints ---------------------------------------------------------
@app.post("/register", response_model=TokenResponse)
def register(req: RegisterRequest, db: Session = Depends(get_db)):
    """Create a new user account and return a JWT token.

    The password is hashed with bcrypt before storing; the plaintext password is never persisted.
    Returns HTTP 409 if the username is already taken.
    """
    username = req.username.strip()
    if not username or not req.password:
        raise HTTPException(status_code=400, detail="Username and password are required.")

    existing = db.query(User).filter(User.username == username).first()
    if existing:
        raise HTTPException(status_code=409, detail="That username is already taken.")

    user = User(username=username, hashed_password=hash_password(req.password))
    db.add(user)
    db.commit()

    token = create_access_token(username)
    return TokenResponse(access_token=token, username=username)


@app.post("/login", response_model=TokenResponse)
def login(req: LoginRequest, db: Session = Depends(get_db)):
    """Authenticate a user and return a JWT token.

    The password is verified against the stored bcrypt hash. Returns HTTP 401 if
    the username doesn't exist or the password is incorrect (no distinction for security).
    """
    user = db.query(User).filter(User.username == req.username.strip()).first()
    if user is None or not verify_password(req.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password.",
        )

    token = create_access_token(user.username)
    return TokenResponse(access_token=token, username=user.username)


# --- App endpoints ----------------------------------------------------------
@app.get("/health")
def health_check():
    """Simple health check; no auth required."""
    return {"status": "ok"}


@app.post("/classify", response_model=TicketResponse)
def classify_ticket(
    ticket_request: TicketRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Classify a single support ticket and log it to the database.

    Returns: Category, priority, assigned team, confidence score, and reasoning.
    Processing time is included in the response. Database logging failures do not
    block the response (best-effort resilience).

    Requires: Valid JWT bearer token in Authorization header.
    """
    start = time.perf_counter()
    result = classify(ticket_request.ticket_text, use_few_shot=ticket_request.use_few_shot)
    elapsed_ms = (time.perf_counter() - start) * 1000

    try:
        log_entry = TicketLog(
            query=ticket_request.ticket_text,
            response=result,
            user_id=current_user.id,
        )
        db.add(log_entry)
        db.commit()
    except Exception as e:  # pragma: no cover - depends on external DB
        db.rollback()
        print(f"[classify] WARNING: could not log ticket: {e}")

    return TicketResponse(**result, processing_ms=elapsed_ms)


class BatchRequest(BaseModel):
    tickets: list[str]
    use_few_shot: bool = False


class BatchResponse(BaseModel):
    results: list[TicketResponse]
    total_ms: float = Field(description="Total time to classify all tickets")


@app.post("/classify/batch", response_model=BatchResponse)
def classify_batch(
    batch_request: BatchRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Classify multiple tickets in one request (sequential, not concurrent).

    Useful for demos and batch operations. Each ticket is logged separately.
    Returns all results with per-ticket and total processing times.

    Requires: Valid JWT bearer token in Authorization header.
    """
    start = time.perf_counter()
    results = []

    for ticket_text in batch_request.tickets:
        start_ticket = time.perf_counter()
        result = classify(ticket_text, use_few_shot=batch_request.use_few_shot)
        elapsed_ms = (time.perf_counter() - start_ticket) * 1000

        try:
            log_entry = TicketLog(
                query=ticket_text, response=result, user_id=current_user.id
            )
            db.add(log_entry)
            db.commit()
        except Exception as e:  # pragma: no cover
            db.rollback()
            print(f"[batch] WARNING: could not log ticket: {e}")

        results.append(TicketResponse(**result, processing_ms=elapsed_ms))

    total_ms = (time.perf_counter() - start) * 1000
    return BatchResponse(results=results, total_ms=total_ms)


@app.get("/tickets")
def list_tickets(
    limit: int = 20,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Retrieve the logged classification history for the current user.

    Returns the most recent tickets (up to `limit`) with their classifications.
    Requires: Valid JWT bearer token in Authorization header.
    """
    logs = (
        db.query(TicketLog)
        .filter(TicketLog.user_id == current_user.id)
        .order_by(TicketLog.id.desc())
        .limit(limit)
        .all()
    )
    return [
        {
            "id": log.id,
            "query": log.query,
            "response": log.response,
            "created_at": log.created_at,
        }
        for log in logs
    ]
