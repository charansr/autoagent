"""Integration tests run against whatever DATABASE_URL points at (Supabase, the local compose
database, or CI), so they seed what they need instead of assuming data is already there."""

import uuid


async def ensure_user(pool) -> str:
    existing = await pool.fetchval("SELECT id FROM users LIMIT 1")
    if existing:
        return str(existing)
    user_id = str(uuid.uuid4())
    await pool.execute(
        "INSERT INTO users (id, email) VALUES ($1::uuid, $2)", user_id, f"{user_id}@example.test"
    )
    return user_id
