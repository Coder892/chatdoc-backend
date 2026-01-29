from fastapi import APIRouter, Depends, UploadFile, File
from database import users_collection
from models import ProfileUpdate
from auth import get_current_user

import os
import uuid

UPLOAD_DIR = "uploads"
os.makedirs(UPLOAD_DIR, exist_ok=True)

router = APIRouter(prefix="/profile", tags=["User Profile"])


# =================================================
# GET LOGGED-IN USER PROFILE
# =================================================
@router.get("/")
def get_profile(current_user=Depends(get_current_user)):
    # Convert ObjectId to string
    current_user["_id"] = str(current_user["_id"])

    # Remove sensitive field
    current_user.pop("password", None)

    # Ensure defaults (avoid nulls on frontend)
    if "language" not in current_user or current_user["language"] is None:
        current_user["language"] = "en"

    if "profile_image" not in current_user:
        current_user["profile_image"] = None

    return current_user


# =================================================
# 🔹 ADD THIS: STANDARD /me ENDPOINT (CRITICAL)
# =================================================
@router.get("/me")
def get_profile_me(current_user=Depends(get_current_user)):
    # Convert ObjectId to string
    current_user["_id"] = str(current_user["_id"])

    # Remove sensitive field
    current_user.pop("password", None)

    # Ensure defaults
    if "language" not in current_user or current_user["language"] is None:
        current_user["language"] = "en"

    if "profile_image" not in current_user:
        current_user["profile_image"] = None

    return current_user


# =================================================
# UPDATE PROFILE (NAME / LANGUAGE)
# =================================================
@router.put("/update")
def update_profile(
    data: ProfileUpdate,
    current_user=Depends(get_current_user)
):
    # 🔒 IMPORTANT: remove None values
    update_data = {
        key: value
        for key, value in data.dict().items()
        if value is not None
    }

    if not update_data:
        return {"message": "No changes provided"}

    users_collection.update_one(
        {"email": current_user["email"]},
        {"$set": update_data}
    )

    return {"message": "Profile updated successfully"}


# =================================================
# UPLOAD PROFILE PHOTO
# =================================================
@router.post("/upload-photo")
def upload_photo(
    file: UploadFile = File(...),
    current_user=Depends(get_current_user)
):
    filename = f"{uuid.uuid4()}_{file.filename}"
    path = os.path.join(UPLOAD_DIR, filename)

    with open(path, "wb") as f:
        f.write(file.file.read())

    users_collection.update_one(
        {"email": current_user["email"]},
        {"$set": {"profile_image": path}}
    )

    return {"image_url": path}
