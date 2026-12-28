"""Local only. Promote one existing confirmed account on an unadministered installation."""

from getpass import getpass
import psycopg
from app.db.config import check

if __name__ == "__main__":
    email = getpass("Confirmed email of initial administrator: ").strip()
    try:
        with psycopg.connect(**check()) as db:
            db.execute("lock table ii_profiles in share row exclusive mode")
            promoted = db.execute(
                """update ii_profiles p set role='Admin'
                from auth.users u where p.id=u.id and lower(u.email)=lower(%s)
                and u.email_confirmed_at is not null
                and not exists(select from ii_profiles where role='Admin') returning p.id""",
                (email,),
            ).fetchall()
            if len(promoted) != 1:
                raise ValueError()
            db.execute(
                "insert into audit(action,target) values('initial admin',%s)",
                (str(promoted[0][0]),),
            )
        print("Administrator initialized.")
    except Exception as e:
        print(
            "No change confirmed. Check account confirmation and existing administrators.",
            type(e).__name__,
        )
