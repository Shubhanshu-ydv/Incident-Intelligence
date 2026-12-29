"""Parameterized filters and projections for authorized incident records."""

groups = {
    "category": "category",
    "department": "department",
    "severity": "severity",
    "location": "location",
    "block": "location",
    "hostel": "location",
    "service": "affected_system",
    "status": "status",
    "month": "to_char(reported_at,'YYYY-MM')",
}


def conditions(f, population=None):
    terms = ["true"]
    args = []
    if population is not None:
        terms.append("i.incident_id=any(%s)")
        args.append(population)
    for k, v in f.items():
        if k == "locations":
            terms.append("i.location=any(%s)")
            args.append(v.split(","))
        if k in (
            "category",
            "severity",
            "status",
            "incident_id",
            "location",
            "affected_system",
        ):
            if k == "status" and v == "all":
                continue
            if v == "active":
                terms.append("i.status<>'Resolved'")
            else:
                terms.append("i." + k + "=%s")
                args.append(v)
        if k == "service_prefix":
            terms.append("i.affected_system ilike %s")
            args.append(v + "%")
        if k == "residence":
            terms.append("i.department='Hostel Services'")
        if k == "network":
            terms.append(
                "i.affected_system in ('Lab network','Student Wi-Fi','Hostel Wi-Fi')"
            )
        if k == "wifi":
            terms.append("i.affected_system ilike %s")
            args.append("%wi-fi%")
        if k == "scholarship":
            terms.append(
                "i.affected_system in ('Scholarship portal','Fee concessions')"
            )
        if k == "room":
            terms.append("i.room=%s")
            args.append(v)
        if k == "department":
            terms.append("lower(i.department)=%s")
            args.append(v)
        if k == "verified":
            terms.append(
                "exists(select from resolutions r where r.incident_id=i.incident_id and r.verified and i.status='Resolved')"
            )
        if k == "failed":
            terms.append(
                "exists(select from resolutions r where r.incident_id=i.incident_id and r.verified and i.status='Resolved' and cardinality(failed_attempts)>0)"
            )
        if k == "period":
            terms.append(
                {
                    "last": "reported_at>=date_trunc('month',now())-interval '1 month' and reported_at<date_trunc('month',now())",
                    "this": "reported_at>=date_trunc('month',now())",
                    "today": "reported_at>=current_date",
                }[v]
            )
        if k in ("from", "to"):
            terms.append(
                "reported_at>=%s::date"
                if k == "from"
                else "reported_at<%s::date+interval '1 day'"
            )
            args.append(v)
    return " and ".join(terms), args


def structured(db, p):
    where, args = conditions(p.filters, p.population)
    if p.intent == "rank":
        return db.execute(
            f"""select incident_id, severity, status, location, affected_system, title
                from incidents i where {where}
                order by case severity when 'Critical' then 1 when 'High' then 2
                         when 'Medium' then 3 when 'Low' then 4 else 5 end,
                         reported_at desc, incident_id limit %s""",
            [*args, p.limit],
        ).fetchall()
    col = {
        "count": "count(*)",
        "average": "round(avg(extract(epoch from (resolved_at-reported_at))/60),2)",
        "group": groups[p.filters.get("group", "category")] + " as label,count(*) as n",
        "lookup": "incident_id,title,status,severity,location,department,room,category,description,affected_system,reported_at",
    }[p.intent]
    if p.filters.get("group") == "department":
        where += " and department is not null"
    tail = {
        "group": " group by 1 order by n desc,label",
        "lookup": (
            " order by reported_at asc,incident_id"
            if p.order == "oldest"
            else " order by reported_at desc,incident_id"
        )
        + (
            ""
            if p.focus == "all" or p.population is not None
            else f" limit {min(max(int(p.limit), 1), 50)}"
        ),
    }.get(p.intent, "")
    return db.execute(
        f"select {col} from incidents i where {where}" + tail, args
    ).fetchall()
