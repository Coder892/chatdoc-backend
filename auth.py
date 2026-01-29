from passlib.context import CryptContext
from jose import jwt, JWTError
from datetime import datetime, timedelta

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer

from database import users_collection


# ================= PASSWORD HASHING =================
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

SECRET_KEY = "chatdoc-secret-key"
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 30


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """
    Verify a plaintext password against a bcrypt hash.
    """
    plain_password = plain_password.strip()
    plain_password = plain_password[:72]  # bcrypt limit
    return pwd_context.verify(plain_password, hashed_password)


def get_password_hash(password: str) -> str:
    """
    Hash a password using bcrypt.
    """
    password = password.strip()
    password = password[:72]  # bcrypt limit
    return pwd_context.hash(password)


# ================= AUTHENTICATION =================
def authenticate_user(email: str, password: str):
    """
    Authenticate user credentials.
    Returns full user document if valid.
    """
    # ✅ FIX 1: normalize email (case-insensitive login)
    email = email.strip().lower()

    user = users_collection.find_one({"email": email})
    if not user:
        return None

    if not verify_password(password, user["password"]):
        return None

    return user


# ================= JWT TOKEN =================
def create_access_token(data: dict) -> str:
    """
    Create a JWT access token.
    """
    to_encode = data.copy()

    # ✅ FIX 2: ensure "sub" is present (required for auth)
    if "sub" not in to_encode:
        raise ValueError("Token payload must include 'sub'")

    expire = datetime.utcnow() + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    to_encode.update({"exp": expire})

    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)


# ================= CURRENT USER DEPENDENCY =================
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="login")


def get_current_user(token: str = Depends(oauth2_scheme)) -> dict:
    """
    Extract and return the full user object from JWT token.
    """
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or expired token",
        headers={"WWW-Authenticate": "Bearer"},
    )

    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])

        # ✅ FIX 3: read email from "sub"
        email: str | None = payload.get("sub")
        if email is None:
            raise credentials_exception

        # ✅ FIX 4: normalize email again
        email = email.strip().lower()

    except JWTError:
        raise credentials_exception

    user = users_collection.find_one({"email": email})
    if user is None:
        raise credentials_exception

    return user  # ✅ FULL USER OBJECT (includes language)
    

# ================= OPTIONAL HELPER (ADDED, NOT USED YET) =================
def get_user_language(user: dict) -> str:
    """
    Safely get user's preferred language.
    Defaults to English if not set.
    """
    return user.get("language", "en")
