import { useState } from "react";
import { ArrowRight, Sparkles } from "lucide-react";
import { data, date, Fields, Facts } from "./DeskControls";
import { DraftNote } from "./Intelligence";
function CampusFields({ spaces, services, cats }) {
  const [service, selectService] = useState("");
  const [block, choose] = useState(""),
    [dept, setDept] = useState(""),
    [room, setRoom] = useState("");
  const places = spaces.filter((x) => x.location === block);
  const rooms = places.filter((x) => x.department === dept);
  const selected = rooms.find((x) => x.room === room);
  const options = services.filter((s) =>
    s.sites.some(
      (x) => x.location === block && x.department === dept && x.room === room,
    ),
  );
  const choice = options.find((x) => x.name === service);
  return (
    <section className="campus">
      <h3>
        <span className="step-no">01</span> Location &amp; service
      </h3>
      <label>
        Block or facility
        <select
          name="location"
          required
          value={block}
          onChange={(e) => {
            choose(e.target.value);
            selectService("");
            setDept("");
            setRoom("");
          }}
        >
          <option value="">Select campus location</option>
          {[...new Set<string>(spaces.map((x) => x.location))].map((x) => (
            <option key={x}>{x}</option>
          ))}
        </select>
      </label>
      <label>
        Department or service
        <select
          name="department"
          required
          disabled={!block}
          value={dept}
          onChange={(e) => {
            setDept(e.target.value);
            selectService("");
            setRoom("");
          }}
        >
          <option value="">Select department</option>
          {[...new Set<string>(places.map((x) => x.department))].map((x) => (
            <option key={x}>{x}</option>
          ))}
        </select>
      </label>
      <label>
        Room or facility
        <select
          name="room"
          required
          disabled={!dept}
          value={room}
          onChange={(e) => {
            setRoom(e.target.value);
            selectService("");
          }}
        >
          <option value="">Select room or facility</option>
          {rooms.map((x) => (
            <option key={x.room}>{x.room}</option>
          ))}
        </select>
      </label>
      {selected && (
        <>
          <label>
            Campus service
            <select
              required
              aria-label="Campus service"
              value={service}
              onChange={(e) => selectService(e.target.value)}
            >
              <option value="">Select the affected service</option>
              {options.map((s) => (
                <option key={s.name}>{s.name}</option>
              ))}
              <option value="custom">Other campus service</option>
            </select>
          </label>
          {choice && (
            <>
              <input type="hidden" name="affected_system" value={choice.name} />
              <input type="hidden" name="category" value={choice.category} />
              <small>{choice.category}</small>
            </>
          )}
          {service === "custom" && (
            <Fields fields="category affected_system" cats={cats} />
          )}
        </>
      )}
      {selected && (
        <a href={selected.source} target="_blank" rel="noreferrer">
          View CU location source ↗
        </a>
      )}
    </section>
  );
}

export function ReportTicket({ me, busy, api, task, back, open }) {
  return (
    <article className="report-frame">
      <form
        onSubmit={(e) => {
          const body = data(e);
          task(async () =>
            open((await api("/incidents", "POST", body)).incident_id),
          );
        }}
      >
        <CampusFields
          spaces={me.spaces || []}
          services={me.services || []}
          cats={me.categories}
        />
        <section className="report-data">
          <h3>
            <span className="step-no">02</span> Incident details
          </h3>
          <Fields fields="title severity description" cats={me.categories} />
          <small>
            Describe what you observed and any deadlines. Leave out passwords,
            student IDs, bank details and private documents.
          </small>
        </section>
        <div className="report-actions">
          <button type="button" className="plain" onClick={back}>
            Cancel
          </button>
          <button disabled={busy}>
            Create incident
            <ArrowRight size={16} />
          </button>
        </div>
      </form>
    </article>
  );
}

export function TicketDetails({
  t,
  me,
  id,
  people,
  investigate,
  open,
  api,
  task,
  notice,
  mutate,
  go,
}) {
  const admin = me.role === "Admin";
  const base = "/incidents/" + id;
  const canEdit =
    t && (admin || (me.role === "Analyst" && t.assigned === me.id));

  return (
    <div className="ticket-grid">
      <div>
        {" "}
        <article>
          <div className="row">
            <h2>{t.title}</h2>
            <button onClick={() => investigate(id)}>
              <Sparkles size={16} />
              Investigate
            </button>
          </div>
          <div className="detail-labels">
            <span className={"pill " + t.severity}>{t.severity}</span>{" "}
            <span className={"status-dot " + t.status}>{t.status}</span>
            <span>{t.category}</span>
            {t.is_synthetic && <span className="status-tag">Synthetic</span>}
          </div>
          <p>{t.description}</p>
          {!t.is_synthetic && <p>{t.symptoms.join(" • ")}</p>}
          {canEdit && !t.is_synthetic && (
            <details>
              <summary>Edit report</summary>
              <form onSubmit={(e) => mutate(base, data(e), "PATCH")}>
                <input
                  required
                  name="title"
                  maxLength={250}
                  defaultValue={t.title}
                />
                <textarea
                  required
                  name="description"
                  maxLength={3000}
                  defaultValue={t.description}
                />
                <button>Save changes</button>
              </form>
            </details>
          )}
        </article>
        {t.resolution ? (
          <article>
            <h3>
              {t.resolution.verified
                ? "Verified resolution"
                : t.history_context
                  ? "Closed without a verified fix"
                  : "Awaiting review"}
            </h3>
            <Facts record={t.resolution} />
            {t.resolution.verified && !t.is_synthetic && me.role !== "User" && (
              <DraftNote
                submit={(body, form) =>
                  task(async () => {
                    await api(base + "/knowledge", "POST", body);
                    form.reset();
                    notice("Submitted for administrator review");
                  })
                }
              />
            )}
            {admin && !t.history_edition && !t.resolution.verified && (
              <button onClick={() => mutate(base + "/verify")}>
                Verify resolution
              </button>
            )}
          </article>
        ) : (
          canEdit &&
          !t.history_edition &&
          t.status === "Resolved" && (
            <article>
              <form
                onSubmit={(e) =>
                  mutate(base + "/resolution", {
                    ...data(e),
                    successful: true,
                  })
                }
              >
                <h3>Record resolution</h3>
                <Fields
                  fields="root_cause diagnostic_steps resolution_steps failed_attempts prevention_steps outcome"
                  cats={[]}
                />
                <label>
                  <input type="checkbox" required /> I confirmed a successful
                  outcome
                </label>
                <button>Submit for review</button>
              </form>
            </article>
          )
        )}
      </div>
      <article className="inspector">
        <h3>Incident details</h3>
        <dl>
          {[
            ["Service", t.affected_system],
            ["Location", t.location + " · " + t.room],
            ["Department", t.department],
            [
              "Assigned to",
              people.find((u) => u.id === t.assigned)?.email ||
                (t.assigned ? "Assigned" : "Unassigned"),
            ],
            ["Reported", date(t.reported_at)],
            ["Impact", t.impact],
            ...(t.history_context
              ? [
                  ["Reported by", t.history_context.role],
                  ...(t.history_context.summary
                    ? [["Outcome", t.history_context.summary]]
                    : []),
                  ...(t.history_context.interim
                    ? [["Temporary arrangement", t.history_context.interim]]
                    : []),
                  [
                    "Case history",
                    [
                      t.history_context.reopened && "Reopened",
                      t.history_context.partial && "Partial recovery",
                      t.history_context.incomplete && "Incomplete report",
                      t.history_context.misdiagnosis &&
                        "Initial diagnosis revised",
                    ]
                      .filter(Boolean)
                      .join(" · ") || "Standard resolution",
                  ],
                ]
              : []),
          ].map(([key, value]) => (
            <div key={key}>
              <dt>{key}</dt>
              <dd>{value || "—"}</dd>
            </div>
          ))}
        </dl>
        {!!t.related?.length && (
          <section>
            <h3>Same outage</h3>
            {t.related.map((r: any) => (
              <button key={r.incident_id} onClick={() => open(r.incident_id)}>
                {r.incident_id} · {r.affected_system}
              </button>
            ))}
          </section>
        )}
        <div className="detail-actions">
          {admin && !t.history_edition && (
            <select
              aria-label="Assign"
              value={t.assigned || ""}
              onChange={(e) =>
                mutate(base, { assigned: e.target.value }, "PATCH")
              }
            >
              <option value="" disabled>
                Assign to…
              </option>
              {people
                .filter((x) => x.role !== "User")
                .map((x) => (
                  <option key={x.id} value={x.id}>
                    {x.email}
                  </option>
                ))}
            </select>
          )}
          {canEdit && !t.history_edition && !t.resolution && (
            <select
              aria-label="Status"
              value={t.status}
              onChange={(e) =>
                mutate(base, { status: e.target.value }, "PATCH")
              }
            >
              {["Open", "Investigating", "Resolved"].map((x) => (
                <option key={x}>{x}</option>
              ))}
            </select>
          )}
          {admin && !t.history_edition && (
            <button
              className="plain danger"
              onClick={() =>
                confirm("Permanently delete " + id + " and its resolution?") &&
                task(async () => {
                  await api(base, "DELETE");
                  go("Incidents");
                })
              }
            >
              Delete
            </button>
          )}
        </div>
      </article>
      <div className="timeline">
        {" "}
        <article>
          <h3>Timeline</h3>
          {!t.history_context && (
            <>
              <p>{date(t.reported_at)} · Reported</p>
              {t.resolved_at && <p>{date(t.resolved_at)} · Resolved</p>}
            </>
          )}
          {t.timeline.map((x) => (
            <p key={x.id}>
              <small>
                {date(x.created_at)} · {x.kind}
              </small>
              {x.body}
            </p>
          ))}
          <form
            onSubmit={(e) => {
              mutate(base + "/comments", data(e));
              e.currentTarget.reset();
            }}
          >
            <textarea name="body" required placeholder="Add a comment" />
            <button>Comment</button>
          </form>
        </article>
      </div>
    </div>
  );
}
