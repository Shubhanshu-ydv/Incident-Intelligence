"""CU Punjab public locations with synthetic IT incidents, never real incident claims."""

import csv
import json
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent
OUT = BASE / "campus_data"
UNIVERSITY = "Chandigarh University · Gharuan, Punjab"
CARE = "dsaa/students-welfare.php"
FAQ = "dsaa/attached_assets/student%20care%20faqs.pdf"
# Only the first three fields represent the published site. Service names are scenario labels.
directory = [
    (
        "A1",
        "Admissions",
        "Study Loan Help Desk",
        "Education loan requests",
        "admissions/assets/brochures/education-loan-2025.pdf#page=13",
    ),
    ("A2", "Student Care", "515", "Student support tickets", CARE),
    ("B1", "Scholarships", "204", "Scholarship applications", "scholarship/"),
    ("B1", "Registrar", "207", "Student registration", FAQ + "#page=2"),
    (
        "B1",
        "International Exchange",
        "209",
        "Exchange applications",
        "international/inbound-exchange.php",
    ),
    ("B2", "Uniform Services", "301", "Uniform issue records", FAQ + "#page=7"),
    ("B3", "Accounts", "Accounts Office", "Fee payments", FAQ),
    ("B3", "Student Care", "204", "Support appointments", CARE),
    ("B3", "Student Welfare", "Student Info Desk", "Student enquiries", CARE),
    ("C2", "Student Care", "210", "Walk-in support", CARE),
    (
        "C3 Annexe",
        "Student Wellbeing",
        "Centre for Student Wellbeing",
        "Appointment scheduling",
        CARE,
    ),
    (
        "D1",
        "Event Services",
        "Auditorium",
        "Conference presentations",
        "conference/srishti-irtthi/schedule.php",
    ),
    ("D4", "Student Care", "111", "Student service requests", CARE),
    ("DD1", "Student Care", "214", "Support appointments", CARE),
    ("DD3", "Student Care", "315", "Student enquiries", CARE),
    ("E1", "Student Care", "105", "North Campus support", CARE),
    (
        "E1",
        "University Institute of Computing",
        "North Campus",
        "Computing workshops",
        "uic/computing/activities.php",
    ),
    (
        "3A",
        "Research and Development",
        "210",
        "3D printing lab",
        "research/additive-lab.php",
    ),
    (
        "3A",
        "Research and Development",
        "211",
        "SEM lab",
        "technology-business-incubator/sem-lab.php",
    ),
    (
        "3A",
        "Technology Business Incubator",
        "TBI Department",
        "Startup mentoring",
        "technology-business-incubator/contact-us.php",
    ),
]
directory.append(
    (
        "Central Library",
        "Library Services",
        "Knowledge Resource Centre",
        "Library services",
        "e-library/",
    )
)
for name, page in [
    ("Nek Chand", "boys"),
    ("Zakir", "boys"),
    ("Sukhna", "girls"),
    ("Tagore", "girls"),
]:
    directory.append(
        (
            name + " Hostel",
            "Hostel Services",
            "Residence",
            "Hostel services",
            f"dsaa/cu-hostel/{page}-hostels.php",
        )
    )
SPACES = [
    dict(
        location=b,
        department=d,
        room=r,
        service=s,
        source="https://www.cuchd.in/" + url,
    )
    for b, d, r, s, url in directory
]


def records():
    return json.loads((OUT / "incidents.json").read_text(encoding="utf8"))


def prepare(c):
    c.execute(
        (BASE.parent / "migrations" / "003_campus.sql").read_text(encoding="utf-8-sig")
    )
    c.execute("alter table campus_spaces add column if not exists source text")
    c.execute(
        """insert into campus_spaces(location,department,room,source)
      select location,department,room,source from jsonb_to_recordset(%s::jsonb) as x(location text,department text,room text,source text)
      on conflict(location,department,room) do update set source=excluded.source""",
        (json.dumps(SPACES),),
    )


def enforce(c):
    c.execute(
        "alter table incidents alter column room set not null,alter column department set not null"
    )
    c.execute(
        """create or replace function public.cu_space_check() returns trigger language plpgsql set search_path='' as $$
    begin
      if not exists(select from public.campus_spaces s where (s.location,s.department,s.room)=(new.location,new.department,new.room) and s.source is not null)
      then raise exception 'Unknown campus space' using errcode='23503';end if;return new;
    end $$;
    create or replace trigger check_cu_space before insert or update of location,department,room on incidents for each row execute function public.cu_space_check()"""
    )


# Reporting choices are independent of the offline labels or resolution text.
def directory_services():
    with (BASE / "university_scenarios.psv").open(encoding="utf8") as f:
        return [
            {
                "name": x["service"],
                "category": x["category"],
                "sites": [SPACES[int(i)] for i in x["locations"].split()],
            }
            for x in csv.DictReader(f, delimiter="|")
        ]


SERVICES = directory_services()
CATEGORIES = sorted({s["category"] for s in SERVICES})
