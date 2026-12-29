import { useState } from "react";
import { ChevronsLeft, ChevronsRight, Search, X } from "lucide-react";
import { views } from "./Workspace";
import { date } from "./DeskControls";
const initialFilters = {
  block: "",
  dept: "",
  priority: "",
  sort: "severity",
  q: "",
  page: 0,
  view: "All",
};
const emptyPage = { page: 0, total: 0, page_size: 25 };

export function useIncidentList(screen: string) {
  const [rows, fill] = useState<any[]>([]);
  const [paging, setPaging] = useState(emptyPage);
  const [filters, setFilters] = useState(initialFilters);
  const [draft, setDraft] = useState("");
  const { block, dept, priority, sort, q, page, view } = filters;
  const path =
    "/incidents?" +
    new URLSearchParams({
      paginated: "true",
      view: screen === "Overview" ? "Active" : view,
      priority,
      sort,
      page: String(page),
      q,
      block,
      department: dept,
    });
  function update(change: Partial<typeof initialFilters>) {
    setFilters((previous) => ({ ...previous, page: 0, ...change }));
  }
  function restore(name: string, options: Partial<typeof initialFilters>) {
    setFilters({
      block: options.block || "",
      dept: options.dept || "",
      priority: options.priority || "",
      sort: options.sort || (name === "Overview" ? "severity" : "recent"),
      q: options.q || "",
      page: options.page || 0,
      view: options.view || "All",
    });
    setDraft(options.q || "");
    fill([]);
    setPaging(emptyPage);
  }
  function receive({ items, total, page_size, page: current }) {
    const last = Math.max(0, Math.ceil(total / page_size) - 1);
    if (current > last) {
      update({ page: last });
      return;
    }
    fill(items);
    setPaging({ total, page_size, page: current });
  }
  return {
    filters,
    rows,
    paging,
    draft,
    setDraft,
    update,
    restore,
    receive,
    path,
    changeSort: (sort: string) => update({ sort }),
  };
}

export function IncidentList({ inventory, admin, me, busy, open }) {
  const {
    filters: { view, block, dept, priority, sort, q },
    rows,
    paging,
    draft,
    setDraft,
    update,
  } = inventory;
  const offset = (page: number) => update({ page });
  const pages = Math.ceil(paging.total / paging.page_size);
  const start = paging.page * paging.page_size;
  const formatCount = (n: number) => n.toLocaleString("en-US");
  const pager = paging.total > 0 && (
    <div className="inventory-pager">
      <span aria-live="polite">
        Showing {formatCount(start + 1)}–{formatCount(start + rows.length)} of{" "}
        {formatCount(paging.total)}{" "}
        {paging.total === 1 ? "incident" : "incidents"}
      </span>
      <div className="page-actions">
        <button
          className="plain"
          title="First page"
          aria-label="First page"
          disabled={busy || paging.page === 0}
          onClick={() => offset(0)}
        >
          <ChevronsLeft size={17} />
        </button>
        <button
          disabled={busy || paging.page === 0}
          onClick={() => offset(paging.page - 1)}
        >
          Previous
        </button>
        <span>
          Page <b>{paging.page + 1}</b> of <b>{pages}</b>
        </span>
        <button
          disabled={busy || paging.page >= pages - 1}
          onClick={() => offset(paging.page + 1)}
        >
          Next
        </button>
        <button
          className="plain"
          title="Last page"
          aria-label="Last page"
          disabled={busy || paging.page >= pages - 1}
          onClick={() => offset(pages - 1)}
        >
          <ChevronsRight size={17} />
        </button>
      </div>
    </div>
  );
  return (
    <article className="inventory">
      <div className="saved-views">
        {Object.entries(views)
          .filter(([key]) => key !== "Pending" || admin)
          .map(([key, title]) => (
            <button
              key={key}
              aria-pressed={view === key}
              onClick={() => {
                update({ view: key });
              }}
            >
              {title}
            </button>
          ))}
      </div>
      <form
        className="list-tools"
        onSubmit={(e) => {
          e.preventDefault();
          update({ q: draft.trim() });
        }}
      >
        <div className="quick-find">
          <input
            type="search"
            value={draft}
            maxLength={120}
            aria-label="Search incidents"
            placeholder="ID, service, room…"
            onChange={(e) => {
              setDraft(e.target.value);
              if (!e.target.value) {
                update({ q: "" });
              }
            }}
          />
          <button aria-label="Search">
            <Search size={16} />
          </button>
        </div>
        <select
          aria-label="Filter block"
          value={block}
          onChange={(e) => {
            update({ block: e.target.value, dept: "" });
          }}
        >
          <option value="">All locations</option>
          {[...new Set<string>((me?.spaces || []).map((x) => x.location))].map(
            (x) => (
              <option key={x}>{x}</option>
            ),
          )}
        </select>
        <select
          aria-label="Filter department"
          value={dept}
          onChange={(e) => {
            update({ dept: e.target.value });
          }}
        >
          <option value="">All departments</option>
          {[
            ...new Set<string>(
              (me?.spaces || [])
                .filter((x) => !block || x.location === block)
                .map((x) => x.department),
            ),
          ]
            .sort()
            .map((x) => (
              <option key={x}>{x}</option>
            ))}
        </select>
        <select
          aria-label="Severity"
          value={priority}
          onChange={(e) => {
            update({ priority: e.target.value });
          }}
        >
          <option value="">All severities</option>
          {["Critical", "High", "Medium", "Low"].map((x) => (
            <option key={x}>{x}</option>
          ))}
        </select>
        <select
          aria-label="Sort incidents"
          value={sort}
          onChange={(e) => {
            update({ sort: e.target.value });
          }}
        >
          <option value="recent">Newest first</option>
          <option value="severity">Priority first</option>
          <option value="oldest">Oldest first</option>
        </select>
      </form>
      {(q || priority || block || dept) && (
        <div className="reset-row">
          <span>
            Filtered by {[q, priority, block, dept].filter(Boolean).join(" · ")}
          </span>
          <button
            className="text-btn"
            onClick={() => {
              setDraft("");
              update({ priority: "", dept: "", block: "", q: "" });
            }}
          >
            <X size={14} />
            Clear filters
          </button>
        </div>
      )}
      {pager}
      <div className="scroll incident-table">
        <table>
          <thead>
            <tr>
              {["Incident", "Severity", "Status", "Location", "Reported"].map(
                (x) => (
                  <th key={x}>{x}</th>
                ),
              )}
            </tr>
          </thead>
          <tbody>
            {rows.slice(0, paging.page_size).map((r) => (
              <tr key={r.incident_id}>
                <td>
                  <button className="link" onClick={() => open(r.incident_id)}>
                    {r.title}
                  </button>
                  <small>
                    {r.incident_id} · {r.affected_system}{" "}
                    {r.is_synthetic ? " · Synthetic" : ""}
                  </small>
                  {r.root_cause && <p>{r.root_cause}</p>}
                </td>
                <td>
                  <span className={"pill " + r.severity}>{r.severity}</span>
                </td>
                <td>
                  <span className={"status-dot " + r.status}>{r.status}</span>
                  {r.disposition && r.disposition !== "confirmed" && (
                    <small>{r.outcome_summary.split(" · ")[0]}</small>
                  )}
                </td>
                <td>
                  {r.location} · {r.room}
                  <small>{r.department}</small>
                </td>
                <td>{date(r.reported_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {!rows.length && !busy && <p>No matching incidents.</p>}
      {pages > 1 && pager}
    </article>
  );
}
