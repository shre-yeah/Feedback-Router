"""User authentication: password hashing + JWT bearer tokens.

The big picture
---------------
1. A user registers with a username + password. We NEVER store the raw
   password — we store a bcrypt *hash* of it (a one-way scramble). Even if the
   database leaks, the real passwords stay secret.
2. On login we hash the submitted password and compare it to the stored hash.
   Match -> we hand back a JWT (JSON Web Token): a small signed string that
   proves "this person logged in as <username>".
3. The frontend keeps that token and sends it on every future request in the
   `Authorization: Bearer <token>` header.
4. Protected endpoints depend on `get_current_user`, which verifies the token's
   signature + expiry and loads the matching user from the database.

Why JWT (and not server-side sessions)?
- Stateless: the server doesn't need to remember who is logged in — the signed
  token carries that proof. Simpler to run, and it plays nicely with a separate
  Streamlit frontend that just stores the token and replays it.

Secrets
- JWT_SECRET (the signing key) is read from the environment (.env), never
  hardcoded. Anyone who knows it could forge tokens, so it must stay private.
"""

import os
from datetime import datetime, timedelta, timezone

import bcrypt
from jose import jwt
from jose.exceptions import JWTError
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from database import get_db
from models import User

# --- Configuration (all from environment, with safe local defaults) ---------
JWT_SECRET = os.getenv("JWT_SECRET", "dev-only-insecure-secret-change-me")
JWT_ALGORITHM = "HS256"
TOKEN_EXPIRE_HOURS = int(os.getenv("TOKEN_EXPIRE_HOURS", "24"))

# HTTPBearer pulls the token out of the "Authorization: Bearer <token>" header.
security = HTTPBearer(auto_error=True)


# --- Password hashing -------------------------------------------------------
def hash_password(plain_password: str) -> str:
    """Turn a raw password into a bcrypt hash suitable for storing in the DB."""
    hashed = bcrypt.hashpw(plain_password.encode("utf-8"), bcrypt.gensalt())
    return hashed.decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Return True if the raw password matches the stored bcrypt hash."""
    try:
        return bcrypt.checkpw(
            plain_password.encode("utf-8"), hashed_password.encode("utf-8")
        )
    except ValueError:
        # Malformed hash in the DB -> treat as a failed login rather than crash.
        return False


# --- JWT tokens -------------------------------------------------------------
def create_access_token(username: str) -> str:
    """Create a signed token that proves the holder logged in as `username`."""
    expire = datetime.now(timezone.utc) + timedelta(hours=TOKEN_EXPIRE_HOURS)
    payload = {"sub": username, "exp": expire}
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)


def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    db: Session = Depends(get_db),
) -> User:
    """FastAPI dependency: verify the token and return the logged-in User.

    Add it to an endpoint like:
        @app.post("/classify")
        def classify_ticket(..., current_user: User = Depends(get_current_user)):

    Raises HTTP 401 if the token is missing, invalid, expired, or the user no
    longer exists.
    """
    invalid = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or expired login. Please sign in again.",
        headers={"WWW-Authenticate": "Bearer"},
    )

    token = credentials.credentials
    try:
        payload = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
        username = payload.get("sub")
    except JWTError:
        raise invalid

    if not username:
        raise invalid

    user = db.query(User).filter(User.username == username).first()
    if user is None:
        raise invalid

    return user
