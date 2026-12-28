import {Revision} from "./Intelligence";
import React, { useState, useEffect, useRef } from "react";
import {
  Search,
  ArrowUpRight,
  ArrowRight,
  X,
  Plus,
  ChevronRight,
  Sparkles,
  MapPin,
  History,
  BookOpen,
  Layers,
  Inbox,
  CircleAlert,
  CircleCheck,
  Timer,
} from "lucide-react";
import { Unit } from "./Design";

export const views = {
  All: "All incidents",
  Active: "Active",
  Resolved: "History",
  Verified: "Verified resolutions",
  Vendor: "Vendor pending",
  Interim: "Workaround only",
  Unconfirmed: "Closed without verified fix",
  Pending: "Pending review",
};
export const headings = {
  Overview: "Campus overview",
  Incidents: "Incidents",
  Analytics: "Analytics",
  Assistant: "AI assistant",
  Users: "User management",
  System: "System",
  Settings: "Account settings",
  Procedures: "Procedures",
  Report: "Report incident",
};
export const navigation = [
  ["Workspace", ["Overview", "Incidents", "Assistant"]],
  ["Insights & guidance", ["Analytics", "Procedures"]],
  ["Administration", ["Users", "System"]],
] as const;

export function Finder({ api, go, admin, queue, close }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [term, input] = useState(""),
    [items, set] = useState<any[]>([]),
    [status, message] = useState("");
  const text = term.trim();
  useEffect(() => {
    const node = dialog.current;
    node.showModal();
    return () => node.close();
  }, []);
  useEffect(() => {
    let live = true;
    set([]);
    message(text ? "Searching…" : "");
    if (!text) return;
    const timeout = setTimeout(async () => {
      try {
        const response = await api(
          "/incidents?paginated=true&q=" + encodeURIComponent(text),
        );
        if (live) {
          set(response.items.slice(0, 5));
          message(response.total === 0 ? "No matching incidents." : "");
        }
      } catch {
        if (live) message("Search unavailable. Try again.");
      }
    }, 250);
    return () => {
      live = false;
      clearTimeout(timeout);
    };
  }, [text]);
  const commands = [
    ["Report incident", Plus, () => go("Report")],
    ["Active incidents", Inbox, () => queue("Active")],
    ["Critical incidents", CircleAlert, () => queue("Active", "Critical")],
    ["Incident history", History, () => queue("Resolved")],
    ["Verified resolutions", BookOpen, () => queue("Verified")],
    ...Object.entries(headings)
      .filter(
        ([name]) =>
          name !== "Report" && (admin || !["Users", "System"].includes(name)),
      )
      .map(([name, title]) => [title, ArrowUpRight, () => go(name)]),
  ].filter(([label]) =>
    String(label).toLowerCase().includes(text.toLowerCase()),
  );
  return (
    <dialog
      className="finder"
      ref={dialog}
      aria-label="Search workspace"
      onCancel={close}
      onClick={(e) => {
        if (e.target === dialog.current) close();
      }}
      onKeyDown={(e) => {
        if (e.key === "ArrowDown" || e.key === "ArrowUp") {
          e.preventDefault();
          const options = Array.from(
            dialog.current.querySelectorAll<HTMLElement>(
              "input,button[data-result]",
            ),
          );
          options[
            (options.indexOf(document.activeElement as HTMLElement) +
              (e.key === "ArrowDown" ? 1 : -1) +
              options.length) %
              options.length
          ]?.focus();
        }
      }}
    >
      <div>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (text) {
              queue("All", "", "", text);
              close();
            }
          }}
        >
          <Search size={20} />
          <input
            autoFocus
            placeholder="Find an incident or jump to a page"
            aria-label="Search workspace"
            maxLength={120}
            value={term}
            onChange={(e) => input(e.target.value)}
          />
          <button
            type="button"
            className="tool"
            aria-label="Close search"
            onClick={close}
          >
            <X size={16} />
          </button>
        </form>
        <div className="results">
          {text && (
            <>
              <small>Incidents</small>
              {status && <p role="status">{status}</p>}
              {items.map((r) => (
                <button
                  data-result
                  key={r.incident_id}
                  onClick={() => {
                    go("Detail", r.incident_id);
                    close();
                  }}
                >
                  <span className="mono">{r.incident_id}</span>
                  <span>{r.title}</span>
                  <ChevronRight size={16} />
                </button>
              ))}
              <button
                data-result
                onClick={() => {
                  queue("All", "", "", text);
                  close();
                }}
              >
                <Search size={16} />
                Search all incidents for “{text}”
              </button>
            </>
          )}
          {!!commands.length && <small>Jump to</small>}
          {commands.map(([name, Icon, action]: any) => (
            <button
              data-result
              key={name}
              onClick={() => {
                action();
                close();
              }}
            >
              <Icon size={16} />
              {name}
            </button>
          ))}
        </div>
      </div>
    </dialog>
  );
}

export function Dashboard({
  metric,
  rows,
  queue,
  open,
  investigate,
  sort,
  changeSort,
  go,
}) {
  const tiles = [
    ["total", "Total incidents", Layers, () => queue("All")],
    ["active", "Active", Inbox, () => queue("Active")],
    [
      "active_critical",
      "Active critical",
      CircleAlert,
      () => queue("Active", "Critical"),
    ],
    ["resolved", "Resolved", CircleCheck, () => queue("Resolved")],
    ["mttr", "Avg. resolution", Timer, () => go("Analytics")],
  ] as const;
  const locations = metric.Block.slice()
    .sort((a, b) => b.n - a.n)
    .slice(0, 4);
  return (
    <>
      <section className="metrics dash-stats">
        {tiles.map(([key, name, Icon, onClick]) => (
          <article key={key}>
            <button onClick={onClick}>
              <small>
                <Icon size={16} />
                {name}
                <ArrowUpRight size={14} />
              </small>
              <strong>
                {metric[key] == null
                  ? "—"
                  : Number(metric[key]).toLocaleString("en-US")}
              </strong>
              {key === "mttr" && <span> min</span>}
            </button>
          </article>
        ))}
      </section>
      <div className="home-grid">
        <article className="queue">
          <div className="plot-title">
            <h3>
              Active incidents <span className="count">{metric.active}</span>
            </h3>
            <select
              value={sort}
              onChange={(e) => changeSort(e.target.value)}
              aria-label="Sort active incidents"
            >
              <option value="severity">Priority first</option>
              <option value="recent">Newest first</option>
              <option value="oldest">Oldest first</option>
            </select>
          </div>
          <div className="queue-list">
            {rows.slice(0, 7).map((r) => (
              <button
                className="queue-item"
                key={r.incident_id}
                onClick={() => open(r.incident_id)}
              >
                <span className={"priority-line " + r.severity} />
                <span className="queue-copy">
                  <b>{r.title}</b>
                  <small>
                    <span className="mono">{r.incident_id}</span>
                    <span>{r.location}</span>
                    <span>{r.affected_system}</span>
                  </small>
                </span>
                <span className="queue-status">
                  <span className={"pill " + r.severity}>{r.severity}</span>
                  <small>{r.status}</small>
                </span>
                <ChevronRight size={16} />
              </button>
            ))}
            {metric.active === 0 && <p>All caught up. No active incidents.</p>}
          </div>
          <button
            className="text-btn browse"
            onClick={() => queue("Active", "", "", "", sort)}
          >
            View all active incidents <ArrowRight size={16} />
          </button>
        </article>
        <div className="home-rail">
          <article className="copilot grid-paper">
            <Unit compact />
            <div>
              <div className="eyebrow">
                <i />
                Atlas–01
              </div>
              <h3>AI assistant</h3>
              <p>Compare incidents and find verified fixes.</p>
              <button className="ink" onClick={() => investigate()}>
                <Sparkles size={15} />
                Ask assistant
              </button>
            </div>
          </article>
          <article className="location-card">
            <div className="plot-title">
              <h3>Top locations</h3>
              <MapPin size={17} />
            </div>
            <p>All reports by campus location</p>
            {locations.map((x) => (
              <button key={x.label} onClick={() => queue("All", "", x.label)}>
                <span>{x.label}</span>
                <b>{x.n}</b>
                <i style={{ width: (x.n * 100) / locations[0].n + "%" }} />
              </button>
            ))}
            <button className="text-btn browse" onClick={() => go("Analytics")}>
              Open analytics <ArrowRight size={15} />
            </button>
          </article>
        </div>
      </div>
    </>
  );
}

export function Trend({ metric }) {
  const series = ["Reported", "Resolved"];
  const months = [
    ...new Set<string>(
      series.flatMap((key) => metric[key].map((row) => row.label)),
    ),
  ].sort();
  const max = Math.max(...series.flatMap((k) => metric[k].map((x) => x.n)), 1);
  return (
    <article className="trend">
      <div className="plot-title">
        <h3>Monthly activity</h3>
        <div className="trend-key">
          <span>Reported</span>
          <span>Resolved</span>
        </div>
      </div>
      <div className="trend-scroll">
        <div className="months">
          {months.map((m) => (
            <div className="month" key={m}>
              <div>
                {series.map((k) => {
                  const n = metric[k].find((x) => x.label === m)?.n ?? 0;
                  return (
                    <i
                      key={k}
                      title={k + " in " + m + " · " + n}
                      style={{ height: (n * 100) / max + "%" }}
                    >
                      <b>{n}</b>
                    </i>
                  );
                })}
              </div>
              <small>
                {new Date(m + "-01T00:00:00Z").toLocaleDateString("en-GB", {
                  month: "short",
                  year: "2-digit",
                  timeZone: "UTC",
                })}
              </small>
            </div>
          ))}
        </div>
      </div>
    </article>
  );
}

export function Playbooks({ mutate, sops, selected, choose, query, search, remove }) {
  const [category, set] = useState("");
  const matches = sops.filter(
    (s) =>
      (!category || s.category === category) &&
      [s.sop_id, s.category, s.title, s.applicability]
        .join(" ")
        .toLowerCase()
        .includes(query.toLowerCase()),
  );
  const current = matches.find((s) => s.sop_id === selected) ?? matches[0];
  return (
    <div className="guide-layout">
      <article className="guide-menu">
        <input
          type="search"
          aria-label="Find a campus procedure"
          placeholder="Find a procedure…"
          value={query}
          onChange={(e) => search(e.target.value)}
        />
        <select
          aria-label="Procedure category"
          value={category}
          onChange={(e) => set(e.target.value)}
        >
          <option value="">All categories</option>
          {[...new Set<string>(sops.map((x) => x.category))].sort().map((c) => (
            <option key={c}>{c}</option>
          ))}
        </select>
        <small>{matches.length} procedures</small>
        <div>
          {matches.map((s) => (
            <button
              key={s.sop_id}
              aria-current={current === s ? "true" : undefined}
              onClick={() => choose(s.sop_id)}
            >
              <span>{s.title.split(" · ")[0]}</span>
              <small>{s.sop_id}</small>
            </button>
          ))}
        </div>
      </article>
      {current ? (
        <article className="reading">
          <div className="eyebrow">
            <i />
            {current.sop_id} / {current.category}
          </div>
          <h2>{current.title}</h2>
          <p className="subtle">Campus service procedures · {current.version}</p>
          {remove && <Revision current={current} mutate={mutate}/>}
          {[
            ["applicability", "When to use"],
            ["diagnostic_steps", "Diagnostic steps"],
            ["recommended_actions", "Recommended actions"],
            ["verification", "Verify recovery"],
            ["escalation", "Escalation"],
          ].map(([key, title]) => (
            <section key={key}>
              <h3>{title}</h3>
              {Array.isArray(current[key]) ? (
                <ol>
                  {current[key].map((x, i) => (
                    <li key={i}>{x}</li>
                  ))}
                </ol>
              ) : (
                <p>{current[key]}</p>
              )}
            </section>
          ))}
          {remove && (
            <button className="danger plain" onClick={() => remove(current)}>
              Remove procedure
            </button>
          )}
        </article>
      ) : (
        <article>No matching procedures.</article>
      )}
    </div>
  );
}
export function Directory({ people, me, change }) {
  const [query, set] = useState(""),
    [role, filter] = useState("");
  const results = people.filter(
    (p) =>
      (!role || role === p.role) &&
      p.email?.toLowerCase().includes(query.toLowerCase()),
  );
  return (
    <article>
      <div className="row">
        <h3>
          Members <span className="count">{results.length}</span>
        </h3>
        <input
          type="search"
          aria-label="Find member"
          placeholder="Search email…"
          value={query}
          onChange={(e) => set(e.target.value)}
        />
        <select
          aria-label="Filter roles"
          value={role}
          onChange={(e) => filter(e.target.value)}
        >
          {["", "User", "Analyst", "Admin"].map((k) => (
            <option key={k} value={k}>
              {k || "All roles"}
            </option>
          ))}
        </select>
      </div>
      {results.map((u) => (
        <div className="member" key={u.id}>
          <b>
            {u.email}
            {u.id === me.id ? " (you)" : ""}
          </b>
          <select
            aria-label={"Role for " + u.email}
            disabled={u.id === me.id}
            value={u.role}
            onChange={(e) => change(u.id, e.target.value)}
          >
            {["User", "Admin", "Analyst"].map((k) => (
              <option key={k}>{k}</option>
            ))}
          </select>
        </div>
      ))}
      {!results.length && <p>No matching accounts.</p>}
    </article>
  );
}
