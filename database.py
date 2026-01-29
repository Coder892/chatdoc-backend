from pymongo import MongoClient

# =====================================
# MongoDB Connection (MongoDB Compass)
# =====================================
client = MongoClient("mongodb://localhost:27017")

# IMPORTANT:
# Database name MUST match MongoDB Compass exactly
# If Compass shows "chatdoc", keep this as-is
db = client["chatdoc"]

# =====================================
# Collections used in the project
# =====================================
users_collection = db["users"]
documents_collection = db["documents"]
chats_collection = db["chats"]
summaries_collection = db["summaries"]
translations_collection = db.translations


# =====================================
# Indexes (✅ REQUIRED for Session History)
# =====================================

# Fast lookup for user-specific chats
chats_collection.create_index("user_email")

# Group chats by document
chats_collection.create_index("document_id")

# Group chats by session
chats_collection.create_index("session_id")

# Sort chats by time
chats_collection.create_index("created_at")
