"""Apply SQL migrations in supabase/migrations/ to DATABASE_URL and verify RLS + storage bucket."""

from __future__ import annotations

import re
from pathlib import Path

import psycopg
from dotenv import dotenv_values


def main() -> int:
    env = dotenv_values(".env")
    db_url = env.get("DATABASE_URL", "").strip()
    if not db_url:
        raise RuntimeError("DATABASE_URL is not set in .env")
    db_url = re.sub(r":\[([^\]]+)\]@", r":\1@", db_url)

    migrations_dir = Path("supabase/migrations")
    sql_files = sorted(migrations_dir.glob("*.sql"))
    with psycopg.connect(db_url, autocommit=True) as conn:
        with conn.cursor() as cur:
            for mf in sql_files:
                print(f"Applying {mf.as_posix()}...")
                cur.execute(mf.read_text(encoding="utf-8"))

            cur.execute(
                "SELECT tablename, rowsecurity FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename;"
            )
            print("Public tables & RLS:", cur.fetchall())

            cur.execute("SELECT id, public FROM storage.buckets WHERE id = 'recovery-artifacts';")
            print("Storage bucket:", cur.fetchall())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
