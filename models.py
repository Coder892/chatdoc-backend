from pydantic import BaseModel, EmailStr
from typing import Optional, Literal


# =========================
# AUTH MODELS
# =========================

class UserSignup(BaseModel):
    name: str
    email: EmailStr
    password: str


class UserLogin(BaseModel):
    email: EmailStr
    password: str


class TokenData(BaseModel):
    email: Optional[EmailStr] = None


# =========================
# DOCUMENT MODELS
# =========================

class Document(BaseModel):
    id: Optional[str]          # for dashboard delete
    filename: str
    filetype: str
    status: str


# =========================
# CHAT MODELS
# =========================

class ChatRequest(BaseModel):
    document_id: str
    message: str
    session_id: Optional[str] = None


class ChatResponse(BaseModel):
    reply: str
    session_id: Optional[str] = None


# =========================
# SUMMARIZATION MODELS (UNCHANGED)
# =========================

class SummarizationRequest(BaseModel):
    document_id: str
    summary_type: Literal["full", "section", "paragraph"]


class SummarizationResponse(BaseModel):
    document_id: str
    summary_type: Literal["full", "section", "paragraph"]
    summary: str


# =========================
# PROFILE MODELS
# =========================

class ProfileUpdate(BaseModel):
    name: Optional[str] = None
    language: Optional[Literal["en", "hi"]] = None


# =========================
# TRANSLATION MODELS
# =========================

class TranslationRequest(BaseModel):
    document_id: str
    target_language: str
    scope: Literal["full", "selected"]
    selected_text: Optional[str] = None