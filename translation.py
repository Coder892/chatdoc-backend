from fastapi import APIRouter, HTTPException, Depends
from bson import ObjectId
from database import documents_collection
from auth import get_current_user
from models import TranslationRequest
import google.genai as genai
import os
from dotenv import load_dotenv

# =================================================
# LOAD ENV
# =================================================
load_dotenv()

router = APIRouter(prefix="/translate", tags=["Translation"])

# =================================================
# GEMINI CLIENT
# =================================================
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
if not GEMINI_API_KEY:
    raise RuntimeError("GEMINI_API_KEY not found in environment")

client = genai.Client(api_key=GEMINI_API_KEY)

# =================================================
# TRANSLATE DOCUMENT
# =================================================
@router.post("/")
async def translate_document(
    req: TranslationRequest,
    current_user=Depends(get_current_user)
):
    email = current_user["email"]

    # ---------------------------------------------
    # 1️⃣ VALIDATE DOCUMENT SELECTION
    # ---------------------------------------------
    if not req.document_id:
        raise HTTPException(
            status_code=400,
            detail="No document selected for translation"
        )

    # ---------------------------------------------
    # 2️⃣ FETCH DOCUMENT FROM DB
    # ---------------------------------------------
    try:
        document = documents_collection.find_one({
            "_id": ObjectId(req.document_id),
            "uploaded_by": email
        })
    except Exception:
        raise HTTPException(
            status_code=400,
            detail="Invalid document ID format"
        )

    if not document:
        raise HTTPException(
            status_code=404,
            detail="Document not found or access denied"
        )

    # ---------------------------------------------
    # 3️⃣ DECIDE TEXT BASED ON SCOPE
    # ---------------------------------------------
    if req.scope == "full":
        text = document.get("content", "").strip()

        if not text:
            raise HTTPException(
                status_code=400,
                detail="Document content is empty"
            )

    elif req.scope == "selected":
        if not req.selected_text or not req.selected_text.strip():
            raise HTTPException(
                status_code=400,
                detail="No selected text provided"
            )
        text = req.selected_text.strip()

    elif req.scope == "section":
        raise HTTPException(
            status_code=400,
            detail="Section-based translation not implemented yet"
        )

    else:
        raise HTTPException(
            status_code=400,
            detail="Invalid translation scope"
        )

    # ---------------------------------------------
    # 4️⃣ PREPARE PROMPT
    # ---------------------------------------------
    prompt = f"""
    Translate the following content to {req.target_language}.
    Preserve meaning, tone, and terminology.
    Do not add explanations.

    TEXT:
    {text[:12000]}
    """

    # ---------------------------------------------
    # 5️⃣ CALL GEMINI
    # ---------------------------------------------
    try:
        response = client.models.generate_content(
            model="gemini-2.5-flash-lite",
            contents=prompt
        )
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail="AI translation service failed"
        )

    translated_text = getattr(response, "text", "").strip()

    if not translated_text:
        raise HTTPException(
            status_code=500,
            detail="Empty translation result"
        )

    # ---------------------------------------------
    # 6️⃣ RETURN RESULT
    # ---------------------------------------------
    return {
        "translated_text": translated_text
    }
