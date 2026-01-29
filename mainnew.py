from fastapi import FastAPI, HTTPException, UploadFile, File, Depends, Body
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

import os
import shutil
import uuid
from datetime import datetime
import fitz

from dotenv import load_dotenv
import google.genai as genai

from bson import ObjectId
from docx import Document

from models import (
    UserSignup,
    UserLogin,
    ChatRequest,
    ChatResponse,
    TranslationRequest,
    SummarizationRequest
)

from database import users_collection, documents_collection, chats_collection
from auth import authenticate_user, create_access_token, get_password_hash, get_current_user
from profile import router as profile_router
from summarize import build_summary_prompt


# =================================================
# ENV + GEMINI
# =================================================
load_dotenv()
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
client = genai.Client(api_key=GEMINI_API_KEY)

# =================================================
# APP
# =================================================
app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# =================================================
# ROOT
# =================================================
@app.get("/")
def root():
    return {"status": "ChatDoc backend running"}

# =================================================
# AUTH
# =================================================
@app.post("/signup")
def signup(user: UserSignup):
    if users_collection.find_one({"email": user.email}):
        raise HTTPException(status_code=400, detail="Email already registered")

    users_collection.insert_one({
        "name": user.name,
        "email": user.email,
        "password": get_password_hash(user.password[:72]),
        "language": "en"
    })
    return {"message": "User created successfully"}


@app.post("/login")
def login(user: UserLogin):
    db_user = authenticate_user(user.email, user.password)
    if not db_user:
        raise HTTPException(status_code=401, detail="Invalid credentials")

    token = create_access_token({"sub": user.email})
    return {"access_token": token, "token_type": "bearer"}

# =================================================
# FILE UPLOAD
# =================================================
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
UPLOAD_DIR = os.path.join(BASE_DIR, "uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)

ALLOWED_EXTENSIONS = ["pdf", "docx", "txt"]

@app.post("/upload")
async def upload_document(file: UploadFile = File(...), current_user=Depends(get_current_user)):
    email = current_user["email"]

    ext = file.filename.split(".")[-1].lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=400, detail="Unsupported file format")

    unique_name = f"{uuid.uuid4()}_{file.filename}"
    path = os.path.join(UPLOAD_DIR, unique_name)

    with open(path, "wb") as f:
        shutil.copyfileobj(file.file, f)

    text = ""
    if ext == "pdf":
        pdf = fitz.open(path)
        for page in pdf:
            text += page.get_text()
        pdf.close()
    elif ext == "txt":
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            text = f.read()
    elif ext == "docx":
        doc = Document(path)
        for p in doc.paragraphs:
            text += p.text + "\n"

    documents_collection.insert_one({
        "filename": file.filename,
        "stored_filename": unique_name,
        "filetype": ext.upper(),
        "content": text,
        "status": "Processed",
        "uploaded_by": email,
        "uploaded_at": datetime.utcnow(),
        "summaries": [],
        "translations": []
    })

    return {"message": "Document uploaded successfully"}

# =================================================
# 🔥 DELETE DOCUMENT (FIXED)
# =================================================
@app.delete("/documents/{document_id}")
def delete_document(document_id: str, current_user=Depends(get_current_user)):
    email = current_user["email"]

    document = documents_collection.find_one({
        "_id": ObjectId(document_id),
        "uploaded_by": email
    })

    if not document:
        raise HTTPException(status_code=404, detail="Document not found")

    # 1️⃣ Delete file from uploads folder
    stored_filename = document.get("stored_filename")
    if stored_filename:
        file_path = os.path.join(UPLOAD_DIR, stored_filename)
        if os.path.exists(file_path):
            os.remove(file_path)

    # 2️⃣ Delete related chats
    chats_collection.delete_many({
        "document_id": document_id,
        "email": email
    })

    # 3️⃣ Delete document from MongoDB
    documents_collection.delete_one({"_id": ObjectId(document_id)})

    return {"message": "Document deleted successfully"}
# =================================================
# CHAT HISTORY
# =================================================
@app.get("/chat/history/{document_id}")
def get_chat_history(document_id: str, current_user=Depends(get_current_user)):
    email = current_user["email"]

    # Verify document ownership
    document = documents_collection.find_one({
        "_id": ObjectId(document_id),
        "uploaded_by": email
    })

    if not document:
        raise HTTPException(status_code=404, detail="Document not found")

    # Get chat history
    chats = chats_collection.find(
        {"document_id": document_id, "email": email}
    ).sort("created_at", 1)

    messages = []
    for chat in chats:
        messages.append({
            "role": "user",
            "content": chat["question"],
            "created_at": chat["created_at"]
        })
        messages.append({
            "role": "bot",
            "content": chat["reply"],
            "created_at": chat["created_at"]
        })

    return {"messages": messages}


# =================================================
# CHAT  (🔥 RESUME CHAT ENABLED)
# =================================================
@app.post("/chat", response_model=ChatResponse)
async def chat_with_ai(data: ChatRequest, current_user=Depends(get_current_user)):
    email = current_user["email"]

    document = documents_collection.find_one({
        "_id": ObjectId(data.document_id),
        "uploaded_by": email
    })

    if not document:
        raise HTTPException(status_code=404, detail="Document not found")

    # =================================================
    # 🔥 FETCH PREVIOUS CHAT HISTORY (FOR RESUME)
    # =================================================
    previous_chats = chats_collection.find(
        {
            "document_id": data.document_id,
            "email": email
        }
    ).sort("created_at", 1).limit(10)   # last 10 exchanges only

    conversation_context = ""
    for chat in previous_chats:
        conversation_context += f"""
User: {chat['question']}
Assistant: {chat['reply']}
"""

    # =================================================
    # 🔥 FINAL PROMPT WITH MEMORY
    # =================================================
    prompt = f"""
You are continuing a previous conversation with the user.
Respond naturally without repeating old answers.

PREVIOUS CONVERSATION:
{conversation_context}

DOCUMENT CONTEXT:
{document.get("content", "")[:12000]}

NEW QUESTION:
{data.message}
"""

    response = client.models.generate_content(
        model="gemini-2.5-flash-lite",
        contents=prompt
    )

    reply = getattr(response, "text", "Unable to generate response")

    # =================================================
    # STORE CHAT
    # =================================================
    chats_collection.insert_one({
        "document_id": data.document_id,
        "email": email,
        "question": data.message,
        "reply": reply,
        "created_at": datetime.utcnow()
    })

    return ChatResponse(reply=reply)

# =================================================
# SUMMARIZATION
# =================================================
@app.post("/summarize")
async def summarize_document(data: SummarizationRequest, current_user=Depends(get_current_user)):
    email = current_user["email"]

    document = documents_collection.find_one({
        "_id": ObjectId(data.document_id),
        "uploaded_by": email
    })

    prompt = build_summary_prompt(document["content"], data.summary_type)

    response = client.models.generate_content(
        model="gemini-2.5-flash-lite",
        contents=prompt
    )

    summary = getattr(response, "text", "")

    documents_collection.update_one(
        {"_id": ObjectId(data.document_id)},
        {"$push": {"summaries": {
            "summary_type": data.summary_type,
            "summary": summary,
            "created_at": datetime.utcnow()
        }}}
    )

    return {"summary": summary}

# =================================================
# TRANSLATION (FIXED – FULL + SELECTED + MULTI-LANGUAGE)
# =================================================
@app.post("/translate")
async def translate_document(
    data: TranslationRequest,
    current_user=Depends(get_current_user)
):
    email = current_user["email"]

    # 1️⃣ Fetch document
    document = documents_collection.find_one({
        "_id": ObjectId(data.document_id),
        "uploaded_by": email
    })

    if not document:
        raise HTTPException(status_code=404, detail="Document not found")

    # 2️⃣ Decide text based on scope
    if data.scope == "full":
        text_to_translate = document.get("content", "")

    elif data.scope == "selected":
        if not data.selected_text or not data.selected_text.strip():
            raise HTTPException(
                status_code=400,
                detail="Selected text is required for selected-text translation"
            )
        text_to_translate = data.selected_text

    else:
        raise HTTPException(status_code=400, detail="Invalid translation scope")

    if not text_to_translate.strip():
        raise HTTPException(status_code=400, detail="Nothing to translate")

    # 3️⃣ Language mapping (🔥 REQUIRED CHANGE)
    LANGUAGE_MAP = {
        "en": "English",
        "hi": "Hindi",
        "zh": "Mandarin Chinese"
    }

    target_language = LANGUAGE_MAP.get(
        data.target_language,
        data.target_language
    )

    # 4️⃣ Gemini prompt
    prompt = f"""
You are a professional document translator.

Translate the following content into {target_language}.
Preserve meaning, tone, and terminology.

CONTENT:
{text_to_translate[:12000]}
"""

    response = client.models.generate_content(
        model="gemini-2.5-flash-lite",
        contents=prompt
    )

    translation = getattr(response, "text", "")

    # 5️⃣ Save translation history (NON-DESTRUCTIVE)
    documents_collection.update_one(
        {"_id": ObjectId(data.document_id)},
        {"$push": {"translations": {
            "scope": data.scope,
            "target_language": data.target_language,
            "target_language_name": target_language,
            "translation": translation,
            "created_at": datetime.utcnow()
        }}}
    )

    return {"translated_text": translation}


# =================================================
# DOCUMENT LIST
# =================================================
@app.get("/documents")
def get_documents(current_user=Depends(get_current_user)):
    email = current_user["email"]

    docs = documents_collection.find(
        {"uploaded_by": email},
        {"content": 0}
    ).sort("_id", -1)

    return [{
        "id": str(doc["_id"]),
        "filename": doc["filename"],
        "filetype": doc["filetype"],
        "status": doc["status"],
        "summary_count": len(doc.get("summaries", [])),
        "translation_count": len(doc.get("translations", []))
    } for doc in docs]

# =================================================
# DASHBOARD STATS
# =================================================
@app.get("/dashboard/stats")
def dashboard_stats(current_user=Depends(get_current_user)):
    email = current_user["email"]

    return {
        "documents": documents_collection.count_documents({"uploaded_by": email}),
        "chats": chats_collection.count_documents({"email": email}),
        "summaries": documents_collection.count_documents({"uploaded_by": email, "summaries.0": {"$exists": True}}),
        "translations": documents_collection.count_documents({"uploaded_by": email, "translations.0": {"$exists": True}})
    }

# =================================================
# PROFILE + STATIC
# =================================================
app.include_router(profile_router)
app.mount("/uploads", StaticFiles(directory="uploads"), name="uploads")

# =================================================
# 🔥 SESSION HISTORY (ADDED – NO DELETION)
# =================================================
@app.get("/sessions")
def get_sessions(current_user=Depends(get_current_user)):
    email = current_user["email"]

    pipeline = [
        {"$match": {"email": email}},
        {"$group": {
            "_id": "$document_id",
            "last_chat_time": {"$max": "$created_at"}
        }},
        {"$sort": {"last_chat_time": -1}}
    ]

    sessions = list(chats_collection.aggregate(pipeline))
    result = []

    for s in sessions:
        doc = documents_collection.find_one({"_id": ObjectId(s["_id"])})
        if doc:
            result.append({
                "document_id": s["_id"],
                "filename": doc.get("custom_title", doc["filename"]),
                "last_chat_time": s["last_chat_time"]
            })

    return result


@app.get("/sessions/{document_id}")
def get_session_chats(document_id: str, current_user=Depends(get_current_user)):
    email = current_user["email"]

    chats = chats_collection.find(
        {"document_id": document_id, "email": email}
    ).sort("created_at", 1)

    response = []
    for c in chats:
        response.append({
            "role": "user",
            "message": c["question"],
            "created_at": c["created_at"]
        })
        response.append({
            "role": "assistant",
            "message": c["reply"],
            "created_at": c["created_at"]
        })

    return response


@app.put("/sessions/{document_id}")
def rename_session(
    document_id: str,
    payload: dict = Body(...),
    current_user=Depends(get_current_user)
):
    email = current_user["email"]

    documents_collection.update_one(
        {"_id": ObjectId(document_id), "uploaded_by": email},
        {"$set": {"custom_title": payload.get("title")}}
    )

    return {"message": "Session renamed"}


@app.delete("/sessions/{document_id}")
def delete_session(document_id: str, current_user=Depends(get_current_user)):
    email = current_user["email"]

    chats_collection.delete_many({
        "document_id": document_id,
        "email": email
    })

    return {"message": "Session deleted"}
# =================================================
# DOCUMENT CONTENT (FOR PREVIEW & SELECTION)
# =================================================
@app.get("/documents/{document_id}/content")
def get_document_content(
    document_id: str,
    current_user=Depends(get_current_user)
):
    email = current_user["email"]

    document = documents_collection.find_one({
        "_id": ObjectId(document_id),
        "uploaded_by": email
    })

    if not document:
        raise HTTPException(status_code=404, detail="Document not found")

    return {
        "content": document.get("content", "")
    }
import os

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 8000))
    )
