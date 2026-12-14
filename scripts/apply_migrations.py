"""Apply pending SQL migrations in supabase/migrations/ using a schema_migrations tracking table."""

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
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS public.schema_migrations (
                    filename TEXT PRIMARY KEY,
                    applied_at TIMESTAMPTZ NOT NULL DEFAULT now()
                );
                """
            )
            # Bootstrap tracking for already-applied 0001-0003 if organizations/validation_runs exist
            cur.execute("SELECT to_regclass('public.organizations'), to_regclass('public.artifacts'), to_regclass('public.validation_runs');")
            orgs, arts, runs = cur.fetchone()
            for name, exists in [
                ("0001_initial_foundation.sql", orgs is not None),
                ("0002_s2_vault_and_rls.sql", arts is not None),
                ("0003_s3_recovery_runs.sql", runs is not None),
            ]:
                if exists:
                    cur.execute(
                        "INSERT INTO public.schema_migrations (filename) VALUES (%s) ON CONFLICT DO NOTHING;",
                        (name,),
                    )

            cur.execute("SELECT filename FROM public.schema_migrations;")
            applied = {row[0] for row in cur.fetchall()}

            for mf in sql_files:
                if mf.name in applied:
                    print(f"Skipping already-applied {mf.name}")
                    continue
                print(f"Applying {mf.as_posix()}...")
                cur.execute(mf.read_text(encoding="utf-8"))
                cur.execute("INSERT INTO public.schema_migrations (filename) VALUES (%s);", (mf.name,))

            cur.execute(
                "SELECT tablename, rowsecurity FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename;"
            )
            print("Public tables & RLS:", cur.fetchall())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
