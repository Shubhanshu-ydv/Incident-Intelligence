import sys
from app.db.config import check, psycopg, root


def apply_grounding(c):
    c.execute((root / "migrations" / "011_grounding.sql").read_text(encoding="utf8"))


def main(action):
    with psycopg.connect(**check()) as c:
        count, users = c.execute(
            "select (select count(*) from pg_class where relnamespace='public'::regnamespace and relkind in ('r','v','p','m')), (select count(*) from auth.users)"
        ).fetchone()
        print(
            "Project matches. Public relations:",
            count,
            "Auth users:",
            users,
            flush=True,
        )
        if action == "apply":
            if count or users:
                raise ValueError("nonempty")
            c.execute(
                (root / "migrations" / "001_schema.sql").read_text(encoding="utf-8-sig")
            )
            c.execute(
                (root / "migrations" / "002_department.sql").read_text(
                    encoding="utf-8-sig"
                )
            )
        if action in ("apply", "upgrade-visibility"):
            c.execute(
                (root / "migrations" / "012_visibility.sql").read_text(encoding="utf8")
            )
        if action in ("apply", "upgrade-functions"):
            c.execute(
                (root / "migrations" / "013_function_access.sql").read_text(
                    encoding="utf8"
                )
            )
        if action == "upgrade-grounding":
            apply_grounding(c)
        if action in ("apply", "seed"):
            from scripts.campus_seed import seed

            seed(c)
        if action in ("apply", "upgrade-chat"):
            c.execute(
                (root / "migrations" / "005_chat.sql").read_text(encoding="utf-8-sig")
            )
        if action in ("apply", "upgrade-chat", "upgrade-quota"):
            c.execute(
                (root / "migrations" / "006_groq_limits.sql").read_text(
                    encoding="utf-8-sig"
                )
            )

        if action == "stage-cases":
            from data.casebook import install

            install(c)
        if action in ("enable-cases", "disable-cases", "apply"):
            from data.casebook import switch

            switch(c, action != "disable-cases")
        if action in ("apply", "upgrade-intelligence"):
            import csv

            c.execute(
                (root / "migrations" / "007_intelligence.sql").read_text(
                    encoding="utf8"
                )
            )
            with (root / "data" / "case_library.psv").open(encoding="utf8") as f:
                rows = list(csv.DictReader(f, delimiter="|"))
            with c.cursor() as cur:
                cur.executemany(
                    """insert into ii_knowledge(key,service,symptom,finding,action,outcome,synthetic,published)
                values(%s,%s,%s,%s,%s,%s,true,true) on conflict(key) do nothing""",
                    [
                        (
                            f"KB-CU{i:03}",
                            r["service"],
                            r["symptom"],
                            r["finding"],
                            r["action"],
                            r["outcome"],
                        )
                        for i, r in enumerate(rows, 1)
                    ],
                )

    if action == "apply":
        from data.incident_history.release import stage, switch as switch_history

        stage()
        with psycopg.connect(**check()) as c:
            switch_history(c, "CU-4.0")
        from data.resolution_outcomes.release import main as install_outcomes

        install_outcomes("stage")
        install_outcomes("enable")
        main("upgrade-grounding")


if __name__ == "__main__":
    try:
        main(sys.argv[1] if len(sys.argv) > 1 else "check")
    except Exception as e:
        print(type(e).__name__, getattr(e, "sqlstate", None), "operation stopped")
        sys.exit(1)
