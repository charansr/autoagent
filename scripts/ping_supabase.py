"""
Pings the Supabase Postgres instance to keep it from auto-pausing.
Run from the project root whenever you want:
    python scripts/ping_supabase.py
"""
import asyncio
import os
from dotenv import load_dotenv
import asyncpg

load_dotenv()


async def main():
    database_url = os.environ["DATABASE_URL"]
    conn = await asyncpg.connect(database_url)
    try:
        await conn.fetchval("SELECT 1")
        print("Supabase is awake.")
    finally:
        await conn.close()


if __name__ == "__main__":
    asyncio.run(main())
