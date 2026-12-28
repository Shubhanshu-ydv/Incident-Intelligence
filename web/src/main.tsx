import React, { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { Brand, Mast, Unit, Stats, OverviewCharts } from "./Design";
import {
  Dashboard,
  Directory,
  Finder,
  Playbooks,
  Trend,
  headings,
  navigation,
  views,
} from "./Workspace";
import {
  TriangleAlert,
  MapPin,
  SendHorizontal,
  ArrowLeft,
  MessagesSquare,
  PanelLeftClose,
  PanelLeftOpen,
} from "lucide-react";

import {
  Eye,
  EyeOff,
  Mail,
  LockKeyhole,
  ArrowRight,
  ShieldCheck,
  Menu,
  X,
  PanelsTopLeft,
  Inbox,
  Sparkles,
  Library,
  ChartColumn,
  Users,
  Server,
  Settings,
  Plus,
  LogOut,
  ArrowUpRight,
  Search,
  ChevronRight,
  ChevronsLeft,
  ChevronsRight,
} from "lucide-react";
import { connect, request } from "./api";
import {DraftNote, LibraryNotes, Signals, CaseSource, CaseBrowser} from "./Intelligence";
import "./style.css";
import "./workspace.css";
import "./companion.css";
import { GroqUsage } from "./GroqUsage";
const links = {
  Overview: PanelsTopLeft,
  Incidents: Inbox,
  Assistant: Sparkles,
  Procedures: Library,
  Analytics: ChartColumn,
  Users,
  System: Server,
  Settings,
};
const date = (x: any) =>
  new Date(x).toLocaleString("en-IN", {
    timeZone: "Asia/Kolkata",
    dateStyle: "medium",
    timeStyle: "short",
  }) + " IST";
const label = (s: string) => s.replaceAll("_", " ");
const data = (e: any) => {
  e.preventDefault();
  return Object.fromEntries(new FormData(e.currentTarget)) as Record<
    string,
    string
  >;
};
try {
  document.documentElement.dataset.theme =
    localStorage.getItem("iq-theme") === "dark" ? "dark" : "light";
} catch {}
function Login({ auth, recovery=false, done=()=>{} }) {
  const [forgot, setForgot] = useState(false);
  const [showPass, reveal] = useState(false);
  const [signup, toggle] = useState(false),
    [message, msg] = useState(""),
    [busy, set] = useState(false);
  async function submit(e) {
    const { email, password } = data(e);
    set(true);
    try {
      if (forgot) {
        const {error}=await auth.auth.resetPasswordForEmail(email.trim(),{redirectTo:window.location.origin});
        msg(error ? "Could not request a reset. Please try again later." : "If this address is registered, check your inbox for a reset link.");
        return;
      }
      if(recovery){
        const {error}=await auth.auth.updateUser({password});
        if(error){msg(error.message);return;}
        done();
        return;
      }
      const { error } = await (signup
        ? auth.auth.signUp({ email, password })
        : auth.auth.signInWithPassword({ email, password }));
      msg(
        error?.message ||
          (signup ? "Check your email to confirm your registration." : ""),
      );
    } catch {
      msg("Connection unavailable");
    } finally {
      set(false);
    }
  }
  return (
    <main className="login">
      <div className="login-nav">
        <Brand />
        <Mast />
      </div>
      <div className="auth-frame">
        <section className="poster grid-paper">
          <div className="poster-head">
            <div className="eyebrow">
              <i /> Campus IT / Service desk
            </div>
            <h1>
              Incident
              <br />
              Intelligence<span>.</span>
            </h1>
          </div>
          <Unit />
          <div className="corners" aria-hidden="true">
            <b>+</b>
            <b>+</b>
            <b>+</b>
            <b>+</b>
          </div>
        </section>
        <div className="auth-sheet">
          <form onSubmit={submit}>
            <div className="eyebrow">
              <i /> {signup ? "Registration" : "Workspace access"}
            </div>
            <div className="auth-title">
              <h2>{recovery ? "Set password" : forgot ? "Reset password" : signup ? "Create an account" : "Welcome back"}</h2>
              <p>
                {recovery ? "Choose a new IncidentIQ password." : forgot ? "Enter your account email to receive a reset link." : signup
                  ? "Use an email you can verify."
                  : "Sign in to your campus incident workspace."}
              </p>
            </div>
            {!recovery && <label>
              Email
              <span className="input-wrap">
                <Mail size={18} />
                <input
                  type="email"
                  placeholder="you@example.com"
                  required
                  name="email"
                  autoComplete="email"
                />
              </span>
            </label>}
            {!forgot && <label htmlFor="login-password">
              Password
              <span className="input-wrap">
                <LockKeyhole size={18} />
                <input
                  id="login-password"
                  type={showPass ? "text" : "password"}
                  placeholder="Enter your password"
                  required
                  minLength={8}
                  name="password"
                  autoComplete={signup || recovery ? "new-password" : "current-password"}
                />
                <button
                  className="peek"
                  type="button"
                  aria-label={showPass ? "Hide characters" : "Show characters"}
                  onClick={() => reveal(!showPass)}
                >
                  {showPass ? <EyeOff size={18} /> : <Eye size={18} />}
                </button>
              </span>
            </label>}
            {!recovery && !signup && !forgot && <button type="button" className="text-btn" onClick={()=>{setForgot(true);msg("");}}>Forgot password?</button>}
            {message && <p role="status">{message}</p>}
            <button className="auth-action" disabled={busy}>
              {busy ? "Please wait…" : recovery ? "Save password" : forgot ? "Send reset link" : signup ? "Register" : "Sign in"}{" "}
              <ArrowRight size={19} />
            </button>
            {forgot ? <button type="button" className="text-btn" onClick={()=>{setForgot(false);msg("");}}>Back to sign in</button> : recovery ? <button type="button" className="text-btn" onClick={()=>auth.auth.signOut({scope:"local"})}>Cancel and sign out</button> : <div className="auth-alt">
              {signup ? "Already registered?" : "New to IncidentIQ?"}{" "}
              <button
                type="button"
                className="text-btn"
                onClick={() => {
                  toggle(!signup);
                  reveal(false);
                  msg("");
                }}
              >
                {signup ? "Back to sign in" : "Create an account"}{" "}
                <ArrowUpRight size={15} />
              </button>
            </div>}
            <div className="auth-note">
              <ShieldCheck size={19} />
              <span>
                Use a unique IncidentIQ password. Never enter your university
                password.
              </span>
            </div>
          </form>
        </div>
      </div>
    </main>
  );
}
function Grid({ rows }) {
  return (
    <div className="scroll">
      {rows.length ? (
        <table>
          <thead>
            <tr>
              {Object.keys(rows[0]).map((k) => (
                <th key={k}>{label(k)}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((r, i) => (
              <tr key={i}>
                {Object.values(r).map((x, j) => (
                  <td key={j}>{String(x ?? "—")}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <p>No entries yet.</p>
      )}
    </div>
  );
}
function Bars({ title, rows }) {
  const max = Math.max(...rows.map((x) => x.n));
  return (
    <article>
      <h3>{title}</h3>
      {!rows.length && <p>No recorded values.</p>}
      {rows.map((x) => (
        <div className="bar" key={x.label}>
          <span>{x.label}</span>
          <div>
            <i className={x.label} style={{ width: (100 * x.n) / max + "%" }} />
          </div>
          <b>{x.n}</b>
        </div>
      ))}
    </article>
  );
}
function Fields({ fields, cats }) {
  return (
    <>
      {fields.split(" ").map((k) => (
        <label key={k}>
          {label(k)}
          {k === "category" || k === "severity" ? (
            <select name={k}>
              {(k === "category"
                ? cats
                : ["Medium", "Low", "High", "Critical"]
              ).map((x) => (
                <option key={x}>{x}</option>
              ))}
            </select>
          ) : ["title", "location", "department", "affected_system"].includes(
              k,
            ) ? (
            <input required name={k} maxLength={250} />
          ) : (
            <textarea
              name={k}
              required={k !== "failed_attempts"}
              maxLength={k === "failed_attempts" ? 2000 : 3000}
            />
          )}
        </label>
      ))}
    </>
  );
}
function Facts({ record }) {
  return (
    <dl>
      {Object.entries(record).map(([k, v]) => (
        <React.Fragment key={k}>
          <dt>{label(k)}</dt>
          <dd>
            {Array.isArray(v)
              ? v.join(" • ") || "None recorded"
              : String(v ?? "—")}
          </dd>
        </React.Fragment>
      ))}
    </dl>
  );
}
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
function Companion({ mood, expanded, context }) {
  const state = {
    ready: "Ready",
    typing: "Following along",
    thinking: "Thinking",
    answered: "Answer ready",
  }[mood];
  return (
    <div
      className={"companion " + (expanded ? "welcome" : "docked")}
      data-state={mood}
    >
      <Unit compact mood={mood} />
      <div className="companion-copy">
        <div className="robot-status">
          <strong>IQ–01</strong>
          <span className="signal" aria-hidden="true">
            {[0, 1, 2, 3, 4, 5, 6].map((i) => (
              <i key={i} style={{ animationDelay: -0.14 * i + "s" }} />
            ))}
          </span>
          <span role="status">{state}</span>
        </div>
        {expanded && (
          <h2>
            {context
              ? "How can we resolve " + context
              : "What would you like to investigate"}
            <em>?</em>
          </h2>
        )}
        <p>
          {expanded ? (
            "Compare campus incidents, trace causes or find verified fixes."
          ) : (
            <>
              {context && <b>{context} · </b>}Verify recommendations before
              acting.
            </>
          )}
        </p>
      </div>
    </div>
  );
}
function nextQuestions({ presentation: info }) {
  if (info?.choices) return info.choices;
  if (!info?.matches?.length || info.followups === false) return [];
  const topics = info.reply?.parts ?? [];
  const suggestions = [
    ["fixes", "What worked?"],
    ["failures", "What failed?"],
    ["duration", "Average time?"],
    ["causes", "What were the causes?"],
    ["prevention", "How can we prevent this?"],
  ];
  if (topics.length === 1 && topics[0] === "causes" && info.reply.style !== "plain")
    suggestions.unshift(["plain", "Explain in simple words"]);
  if (((info.intent === "recommend" && info.operations?.includes("lookup")) || (info.proposed==="evidence" && info.state?.ticket)) && info.reply?.style !== "full")
    suggestions.splice(2, 0, ["full", "Full investigation"]);
  return suggestions.filter(([key]) => !topics.includes(key)).slice(0, 3).map(([,question]) => question);
}

function AnswerSources({ message, onOpen }) {
  const sources = message.sources.filter(
    (x) => !message.presentation?.table || message.sources.length <= 10 || x.startsWith("SOP-"),
  );
  const links = sources.map((x) => (
    <button className="plain" key={x} onClick={() => onOpen(x)}>{x}</button>
  ));
  if (sources.length <= 2) return <>{links}</>;
  return (
    <details className="evidence-log">
      <summary>View sources ({sources.length})</summary>
      <div className="line">{links}</div>
    </details>
  );
}

function EvidenceSummary({ support }: {support?: {events:number,agree:number,assessment:string}}) {
  if (!support || !support.events) return null;
  const { events, agree, assessment } = support;
  const label = assessment === "conflicting" ? "Mixed evidence" : assessment === "limited" ? "Limited evidence" : "Consistent evidence";
  return (
    <div className={"evidence-summary "+assessment}>
      <strong>{label}</strong>
      <span>{events===1?"Only one matching event was found.":`${agree} of ${events} distinct events share the most common recorded cause.`}</span>
      <span>Historical agreement doesn’t confirm the current cause.</span>
    </div>
  );
}

function AssistantReply({ message, onSource }) {
  const { planner, table, bars, filters, steps } = message.presentation ?? {};
  const [page, setPage] = useState(0);
  const size = 10;
  const total = table?.rows.length || 0;
  const first = page * size;
  const sections = message.answer.split("\n\n");
  const generated =
    Boolean(message.provider) &&
    sections.some((x) => x.startsWith("AI assessment\n"));
  const structured =
    generated ||
    (message.presentation?.reply && sections.length > 1 && !table) ||
    sections.some((x) => x.startsWith("Evidence summary\n"));
  const mode = message.presentation?.planning_mode;
  const status = {
    primary: "AI online", backup: "Backup AI active",
    offline: "Local evidence mode", unvalidated: "Plan not validated"
  }[mode as string];
  const attribution = message.presentation?.composed ? message.provider + " · AI evidence summary" : generated
    ? message.provider + (message.presentation?.bounded ? " · AI evidence selection" : " · AI analysis")
    : message.provider
      ? message.provider + " · Case ranking only"
      : "Direct evidence";
  return (
    <>
      <small>
        {status && <span className={"planning-status " + mode}>{status}</span>}
        {message.route} ·{" "}
        {message.route === "CLARIFY"
          ? "Clarification"
          : message.route === "NONE"
            ? "Help"
            : attribution}
        {planner &&
          (planner === "Local"
            ? " · Local planning"
            : (mode ? " · Planned by " : " · Planning assistance from ") + planner)}
      </small>
      {(message.presentation?.reply?.parts?.includes("causes") || message.presentation?.reply?.style==="full") &&
        <EvidenceSummary support={message.presentation?.support} />}
      {!!steps?.length && (
        <details className="evidence-log">
          <summary>How this answer was generated</summary>
          <ol>
            {message.presentation.planning_attempts?.map((a:any,i:number)=>
              <li key={"provider-"+i}>{a.provider}{a.model && a.provider==="GROQ" ? " ("+a.model.split("/").pop()+")" : ""} · {a.result==="ok" ? "Plan accepted" : a.result}</li>)}
            {message.presentation.generation_attempts?.map((a:any,i:number)=>
              <li key={"writer-"+i}>{a.provider} · Evidence writer · {a.result==="ok" ? "Accepted" : a.result}</li>)}
            {steps.map((step, i) => (
              <li key={i}>{step}</li>
            ))}
          </ol>
          {message.presentation.elapsed_ms && <small>
            Planning {message.presentation.elapsed_ms.planning} ms · Execution {message.presentation.elapsed_ms.execution} ms
          </small>}
        </details>
      )}
      {filters && Object.keys(filters).length > 0 && (
        <div className="applied-filters">
          Filtered by{" "}
          {Object.entries(filters)
            .map(
              ([k, v]) => k.replaceAll("_", " ") + " " + (v === "yes" ? "" : v),
            )
            .join(" · ")}
        </div>
      )}
      {structured ? (
        <p className="brief">
          {sections.map((section, i) => {
            const [heading, ...lines] = section.split("\n");
            return (
              <span className="brief-section" key={i}>
                <span className={i === 0 ? "brief-title" : "brief-heading"}>
                  {heading}
                </span>
                {lines.map((line, j) => (
                  <span key={j}>{line}</span>
                ))}
              </span>
            );
          })}
        </p>
      ) : (
        <p>{message.answer}</p>
      )}
      {message.presentation?.case_example && <CaseSource record={message.presentation.case_example}/>}
      {!!message.presentation?.library?.length && <LibraryNotes compact rows={message.presentation.library}/>}
        {bars?.length > 1 && <Bars title="Incident counts" rows={bars} />}
      {table && (
        <div
          className="scroll answer-table"
          role="region"
          aria-label="Incident results"
          tabIndex={0}
        >
          <table>
            <thead>
              <tr>
                {table.headers.map((h) => (
                  <th scope="col" key={h}>
                    {h}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {table.rows.slice(first, first + size).map((row, i) => (
                <tr key={i}>
                  {row.map((value, j) => (
                    <td key={j}>
                      {table.headers[j] === "Incident" &&
                      onSource &&
                      message.sources.includes(value) ? (
                        <button
                          type="button"
                          className="link"
                          onClick={() => onSource(value)}
                        >
                          {value}
                        </button>
                      ) : table.headers[j] === "Severity" ? (
                        <span className={"severity " + value}>{value}</span>
                      ) : (
                        value
                      )}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {total > size && (
        <div className="result-pager">
          <button
            className="plain"
            disabled={!page}
            onClick={() => setPage(page - 1)}
          >
            Previous
          </button>
          <span aria-live="polite">
            {first + 1}–{Math.min(total, first + size)} of {total} · Page{" "}
            {page + 1} of {Math.ceil(total / size)}
          </span>
          <button
            className="plain"
            disabled={first + size >= total}
            onClick={() => setPage(page + 1)}
          >
            Next
          </button>
        </div>
      )}
    </>
  );
}
function Desk({ token, auth }) {
  const [menu, toggleMenu] = useState(false);
  const [finder, showFinder] = useState(false),
    [sort, changeSort] = useState("severity"),
    [priority, setPriority] = useState(""),
    [draft, setDraft] = useState(""),
    [section, showSection] = useState("Usage");
  const [compact, collapse] = useState(false);
  const restoreScroll = React.useRef(0);
  const [backLabel, backTo] = useState("");
  const pending = React.useRef(0);
  useEffect(() => {
    const close = (e) => {
      if (e.key === "Escape") toggleMenu(false);
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        toggleMenu(false);
        showFinder((v) => !v);
      }
    };
    window.addEventListener("keydown", close);
    return () => window.removeEventListener("keydown", close);
  }, []);

  const [block, setBlock] = useState(""),
    [dept, setDept] = useState("");
  const [screen, screenTo] = useState("Overview"),
    [me, profile] = useState<any>(),
    [rows, fill] = useState<any[]>([]),
    [paging, setPaging] = useState({ page: 0, total: 0, page_size: 25 }),
    [metric, metrics] = useState<any>(),
    [ticket, detail] = useState<any>(),
    [people, users] = useState<any[]>([]),
    [sys, system] = useState<any>(),
    [sessions, threads] = useState<any[]>([]),
    [sid, session] = useState(""),
    [active, focus] = useState(""),
    [messages, history] = useState<any[]>([]),
    [error, notice] = useState(""),
    [busy, loading] = useState(false),
    [version, reload] = useState(0),
    [q, search] = useState(""),
    [page, offset] = useState(0),
    [view, filter] = useState("All"),
    [id, choose] = useState(""),
    [sops, procedures] = useState<any[]>([]);
  const api = (path, method = "GET", body?) =>
    request(path, token, method, body);
  const archived =
    !!sid && sessions.find((x) => x.id === sid)?.archived;
  const [diagnosticCases,setDiagnosticCases]=useState<any[]>([]);
  const [library,setLibrary]=useState<any[]>([]);
  const [sopSearch, findSop] = useState("");
  const admin = me?.role === "Admin",
    t = ticket;
  // Preserve the exact list state when opening an incident, including the page and scroll position.
  function go(name, key = "", options: any = {}, restore = false) {
    if (!restore && me) {
      const previous = {
        name: screen,
        key: id,
        block,
        dept,
        view,
        priority,
        q,
        page,
        sort,
        sid,
        active,
        sopSearch,
        section,
        scroll: window.scrollY,
        backLabel,
        user: me.id,
      };
      window.history.replaceState(previous, "");
      window.history.pushState(
        { name, key, ...options, user: me.id, backLabel: screen },
        "",
        "#/" + name.toLowerCase() + (key ? "/" + encodeURIComponent(key) : ""),
      );
    }
    backTo(restore ? options.backLabel || "" : screen);
    restoreScroll.current = restore ? options.scroll || 0 : 0;
    toggleMenu(false);
    showFinder(false);
    resetCompanion();
    screenTo(name);
    window.scrollTo(0, 0);
    findSop(options.sopSearch || "");
    showSection(options.section || "Usage");
    setBlock(options.block || "");
    setDept(options.dept || "");
    setPriority(options.priority || "");
    changeSort(options.sort || (name === "Overview" ? "severity" : "recent"));
    choose(key);
    search(options.q || "");
    setDraft(options.q || "");
    offset(options.page || 0);
    filter(options.view || "All");
    if (name === "Assistant" && ("active" in options || "sid" in options)) {
      focus(options.active || "");
      session(options.sid || "");
      history([]);
    }
    fill([]);
    setPaging({ page: 0, total: 0, page_size: 25 });
    detail(null);
    notice("");
    reload((v) => v + 1);
  }
  function queue(
    view = "All",
    priority = "",
    block = "",
    q = "",
    sort = "recent",
  ) {
    go("Incidents", "", { view, priority, block, q, sort });
  }
  const back = () => (backLabel ? window.history.back() : go("Overview"));
  useEffect(() => {
    if (!me) return;
    function restore() {
      const state = window.history.state;
      if (
        state?.user === me.id &&
        (state.name === "Detail" || Object.hasOwn(headings, state.name)) &&
        (admin || !["System", "Users"].includes(state.name))
      ) {
        go(state.name, state.key || "", state, true);
      } else go("Overview", "", {}, true);
    }
    if (window.history.state?.user === me.id) restore();
    window.history.scrollRestoration = "manual";
    window.addEventListener("popstate", restore);
    return () => {
      window.removeEventListener("popstate", restore);
      window.history.scrollRestoration = "auto";
    };
  }, [me?.id]);
  useEffect(() => {
    if (
      !busy &&
      restoreScroll.current &&
      (rows.length || ticket || messages.length || sops.length)
    ) {
      const y = restoreScroll.current;
      const frame = requestAnimationFrame(() => {
        window.scrollTo(0, y);
        restoreScroll.current = 0;
      });
      return () => cancelAnimationFrame(frame);
    }
  }, [busy, rows, ticket, messages, sops]);
  async function task(fn) {
    pending.current++;
    loading(true);
    notice("");
    try {
      await fn();
    } catch (e) {
      notice(e.message);
    } finally {
      if (--pending.current === 0) loading(false);
    }
  }
  const refresh = () => reload((v) => v + 1);
  const mutate = (path, body = {}, method = "POST") =>
    task(async () => {
      await api(path, method, body);
      refresh();
    });
  useEffect(() => {
    task(async () => profile(await api("/me")));
  }, [token]);
  useEffect(() => {
    if (!me) return;
    let valid = true;
    const get = async (path, set) => {
      const r = await api(path);
      if (valid) set(r);
    };
    const jobs = [];
    if (["Overview", "Analytics"].includes(screen))
      jobs.push(get("/metrics", metrics));
    if (["Overview", "Incidents"].includes(screen))
      jobs.push(
        get(
          "/incidents?paginated=true&view=" +
            (screen === "Overview" ? "Active" : view) +
            "&priority=" +
            priority +
            "&sort=" +
            sort +
            "&page=" +
            page +
            "&q=" +
            encodeURIComponent(q) +
            "&block=" +
            encodeURIComponent(block) +
            "&department=" +
            encodeURIComponent(dept),
          ({ items, total, page_size, page: current }) => {
            const last = Math.max(0, Math.ceil(total / page_size) - 1);
            if (current > last) {
              offset(last);
              return;
            }
            fill(items);
            setPaging({ total, page_size, page: current });
          },
        ),
      );
    if (screen === "Detail") jobs.push(get("/incidents/" + id, detail));
    if (admin && ["Detail", "Users"].includes(screen))
      jobs.push(get("/users", users));
    if (screen === "System" && admin) jobs.push(get("/system", system));
    if (screen === "Procedures") jobs.push(get("/sops", procedures),get("/knowledge", setLibrary),get("/casebook", setDiagnosticCases));
    if (screen === "Assistant") {
      jobs.push(get("/sessions", threads));
      if (sid) jobs.push(get("/sessions/" + sid, history));
    }
    task(() => Promise.all(jobs));
    return () => {
      valid = false;
    };
  }, [
    screen,
    version,
    me,
    screen === "Detail" ? id : null,
    page,
    q,
    view,
    sid,
    block,
    dept,
    sort,
    priority,
  ]);
  const open = (x) => go("Detail", x);
  const investigate = (x = "") => go("Assistant", "", { active: x, sid: "" });
  const base = "/incidents/" + id;
  const chatScroll = React.useRef<HTMLDivElement>(null);
  const [asking, setAsking] = useState(""),
    [writing, setWriting] = useState(false),
    [answered, setAnswered] = useState(false),
    [serviceError,setServiceError]=useState(false);
  const generation = React.useRef(0);
  function resetCompanion() {
    generation.current++;
    setServiceError(false);
    setAsking("");
    setWriting(false);
    setAnswered(false);
  }
  function ask(raw: string, input?: HTMLInputElement) {
    const question = raw.trim();
    if (!question || busy || asking) return;
    const current = generation.current;
    setServiceError(false);
    setAsking(question);
    setAnswered(false);
    task(async () => {
      try {
        const m = await api("/chat", "POST", {
          question,
          session_id: sid || null,
          active: sid ? null : active || null,
        });
        if (generation.current !== current) return;
        if (input) input.value = "";
        setWriting(false);
        setAnswered(true);
        focus("");
        session(m.session_id);
        history((old) => [...old, m]);
        refresh();
      } catch (e) {
        if (generation.current===current && (e instanceof TypeError || (e instanceof Error && /timeout|unavailable|failed to fetch|aborted/i.test(e.message)))) setServiceError(true);
        throw e;
      } finally {
        if (generation.current === current) setAsking("");
      }
    });
  }
  useEffect(() => {
    if (asking && chatScroll.current)
      chatScroll.current.scrollTop = chatScroll.current.scrollHeight;
  }, [asking]);
  const selectChat = (value: string) => {
    resetCompanion();
    focus("");
    session(value);
    history([]);
  };
  useEffect(() => {
    if (screen === "Assistant" && messages.length) {
      const region = chatScroll.current;
      const newest = region?.querySelector<HTMLElement>(".message:last-child");
      if (newest) region.scrollTop = newest.offsetTop - 16;
    }
  }, [screen, messages]);
  const canEdit =
    t && (admin || (me.role === "Analyst" && t.assigned === me.id));
  const pages = Math.ceil(paging.total / paging.page_size);
  const start = paging.page * paging.page_size;
  const formatCount = (n: number) => n.toLocaleString("en-US");
  const pager = screen !== "Overview" && paging.total > 0 && (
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
  const list = (
    <article className="inventory">
      <div className="saved-views">
        {Object.entries(views)
          .filter(([key]) => key !== "Pending" || admin)
          .map(([key, title]) => (
            <button
              key={key}
              aria-pressed={view === key}
              onClick={() => {
                filter(key);
                offset(0);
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
          search(draft.trim());
          offset(0);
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
                search("");
                offset(0);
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
            setBlock(e.target.value);
            setDept("");
            offset(0);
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
            setDept(e.target.value);
            offset(0);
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
            setPriority(e.target.value);
            offset(0);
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
            changeSort(e.target.value);
            offset(0);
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
              setPriority("");
              setDept("");
              setBlock("");
              setDraft("");
              search("");
              offset(0);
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
            {rows
              .slice(0, screen === "Overview" ? 6 : paging.page_size)
              .map((r) => (
                <tr key={r.incident_id}>
                  <td>
                    <button
                      className="link"
                      onClick={() => open(r.incident_id)}
                    >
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
                    {r.disposition && r.disposition!=="confirmed" && <small>{r.outcome_summary.split(" · ")[0]}</small>}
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
  return (
    <div
      className={
        "shell" + (menu ? " menu-open" : "") + (compact ? " narrow" : "")
      }
    >
      {finder && me && (
        <Finder
          api={api}
          admin={admin}
          go={go}
          queue={queue}
          close={() => showFinder(false)}
        />
      )}
      {menu && (
        <button
          className="scrim"
          onClick={() => toggleMenu(false)}
          aria-label="Close navigation"
        />
      )}
      <aside id="workspace-nav" aria-label="Workspace navigation">
        <div className="side-brand">
          <Brand />
          <button
            className="tool mobile"
            onClick={() => toggleMenu(false)}
            aria-label="Close menu"
          >
            <X size={18} />
          </button>
        </div>
        {navigation.map(([title, items]) =>
          title === "Administration" && !admin ? null : (
            <nav key={title} aria-label={title}>
              <small>{title}</small>
              {items.map((name) => {
                const Icon = links[name],
                  selected =
                    screen === name ||
                    (name === "Incidents" &&
                      ["Detail", "Report"].includes(screen));
                return (
                  <button
                    className={"nav-link " + (selected ? "selected" : "")}
                    key={name}
                    aria-current={selected ? "page" : undefined}
                    title={name}
                    aria-label={name}
                    onClick={() => go(name)}
                  >
                    <Icon size={18} />
                    <span>{name}</span>
                  </button>
                );
              })}
            </nav>
          ),
        )}
        <footer>
          <button
            className={"nav-link " + (screen === "Settings" ? "selected" : "")}
            title="Settings"
            aria-label="Settings"
            onClick={() => go("Settings")}
          >
            <Settings size={17} />
            <span>Settings</span>
          </button>
          <div className="profile">
            <div>{me?.email?.charAt(0).toUpperCase()}</div>
            <div>
              <small title={me?.email}>{me?.email}</small>
              <span>{me?.role}</span>
            </div>
          </div>
          <button
            title="Sign out"
            aria-label="Sign out"
            onClick={() => {
              window.history.replaceState(null, "", location.pathname);
              auth.auth.signOut({ scope: "local" });
            }}
          >
            <LogOut size={16} />
            <span>Sign out</span>
          </button>
        </footer>
      </aside>
      <main data-screen={screen}>
        <div className="topline">
          <button
            className="tool mobile"
            aria-label="Menu"
            aria-controls="workspace-nav"
            aria-expanded={menu}
            onClick={() => toggleMenu(true)}
          >
            <Menu size={20} />
          </button>
          <button
            className="tool collapse"
            onClick={() => collapse(!compact)}
            title={compact ? "Expand navigation" : "Collapse navigation"}
            aria-label={compact ? "Expand navigation" : "Collapse navigation"}
          >
            {compact ? (
              <PanelLeftOpen size={17} />
            ) : (
              <PanelLeftClose size={17} />
            )}
          </button>
          <button
            className="search-launch"
            aria-label="Search workspace"
            onClick={() => showFinder(true)}
          >
            <Search size={17} />
            <span>Search incidents or pages</span>
            <kbd>Ctrl K</kbd>
          </button>
          <Mast />
          {screen !== "Report" && (
            <button
              className="new-report"
              onClick={() => go("Report")}
              aria-label="Report incident"
            >
              <Plus size={17} />
              <span>Report incident</span>
            </button>
          )}
        </div>
        <div className="content">
          <header className="section-heading">
            {["Detail", "Report"].includes(screen) ||
            (["Assistant", "Procedures"].includes(screen) &&
              backLabel &&
              backLabel !== screen) ? (
              <button className="text-btn back" onClick={back}>
                <ArrowLeft size={15} />
                Back to{" "}
                {backLabel === "Detail" ? "incident" : backLabel || "overview"}
              </button>
            ) : (
              <div className="eyebrow">
                <i />{" "}
                {screen === "Overview"
                  ? "Chandigarh University / Gharuan"
                  : screen === "System" || screen === "Users"
                    ? "Administration"
                    : "Workspace"}
              </div>
            )}
            <div className="row">
              <h1>
                {screen === "Detail" ? id : headings[screen]}
                <span>.</span>
              </h1>
              {screen === "Overview" && (
                <span className="daystamp">
                  {new Date().toLocaleDateString("en-IN", {
                    timeZone: "Asia/Kolkata",
                    weekday: "long",
                    day: "numeric",
                    month: "long",
                    year: "numeric",
                  })}
                </span>
              )}
              {screen === "Assistant" && (
                <button onClick={() => investigate()}>
                  <Plus size={16} />
                  New chat
                </button>
              )}
            </div>
          </header>
          {error && <div role="alert">{error}</div>}
          {busy && <progress />}
          {me && (
            <>
              {screen === "Overview" && me.role !== "User" && <Signals {...{token,open,mutate,version}}/>}
              {screen === "Overview" && metric && (
                <Dashboard
                  {...{
                    metric,
                    rows,
                    queue,
                    open,
                    investigate,
                    sort,
                    changeSort,
                    go,
                  }}
                />
              )}
              {screen === "Analytics" && metric && (
                <>
                  <Stats metric={metric} />
                  <Trend metric={metric} />
                  <OverviewCharts
                    metric={metric}
                    more={() => queue("All")}
                    action="Browse incidents"
                  />
                  <div className="columns analytics-grid">
                    {["Block", "Category", "Department", "Service"].map((k) => (
                      <Bars
                        key={k}
                        title={k === "Block" ? "Campus locations" : k}
                        rows={[...metric[k]].sort((a, b) => b.n - a.n)}
                      />
                    ))}
                  </div>
                </>
              )}
              {["Overview", "Analytics"].includes(screen) && (
                <div className="campus-note">All times in IST</div>
              )}
              {screen === "Incidents" && list}
              {screen === "Report" && (
                <article className="report-frame">
                  <form
                    onSubmit={(e) => {
                      const body = data(e);
                      task(async () =>
                        open(
                          (await api("/incidents", "POST", body)).incident_id,
                        ),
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
                      <Fields
                        fields="title severity description"
                        cats={me.categories}
                      />
                      <small>
                        Describe what you observed and any deadlines. Leave out
                        passwords, student IDs, bank details and private
                        documents.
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
              )}
              {screen === "Detail" && t && (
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
                        <span className={"pill " + t.severity}>
                          {t.severity}
                        </span>{" "}
                        <span className={"status-dot " + t.status}>
                          {t.status}
                        </span>
                        <span>{t.category}</span>
                        {t.is_synthetic && (
                          <span className="status-tag">Synthetic</span>
                        )}
                      </div>
                      <p>{t.description}</p>
                      {!t.is_synthetic && <p>{t.symptoms.join(" • ")}</p>}
                      {canEdit && !t.is_synthetic && (
                        <details>
                          <summary>Edit report</summary>
                          <form
                            onSubmit={(e) => mutate(base, data(e), "PATCH")}
                          >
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
                            : t.history_context ? "Closed without a verified fix" : "Awaiting review"}
                        </h3>
                        <Facts record={t.resolution} />
                          {t.resolution.verified && !t.is_synthetic && me.role!=="User" && <DraftNote submit={(body,form)=>task(async()=>{
                            await api(base+"/knowledge","POST",body);
                            form.reset();notice("Submitted for administrator review");
                          })}/>}
                        {admin && !t.history_edition && !t.resolution.verified && (
                          <button onClick={() => mutate(base + "/verify")}>
                            Verify resolution
                          </button>
                        )}
                      </article>
                    ) : (
                      canEdit && !t.history_edition &&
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
                              <input type="checkbox" required /> I confirmed a
                              successful outcome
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
                        ...(t.history_context ? [
                          ["Reported by", t.history_context.role],
                          ...(t.history_context.summary ? [["Outcome", t.history_context.summary]] : []),
                          ...(t.history_context.interim ? [["Temporary arrangement", t.history_context.interim]] : []),
                          ["Case history", [t.history_context.reopened && "Reopened", t.history_context.partial && "Partial recovery", t.history_context.incomplete && "Incomplete report", t.history_context.misdiagnosis && "Initial diagnosis revised"].filter(Boolean).join(" · ") || "Standard resolution"]
                        ] : []),
                      ].map(([key, value]) => (
                        <div key={key}>
                          <dt>{key}</dt>
                          <dd>{value || "—"}</dd>
                        </div>
                      ))}
                    </dl>
                    {!!t.related?.length && <section><h3>Same outage</h3>{t.related.map((r:any) => <button key={r.incident_id} onClick={() => open(r.incident_id)}>{r.incident_id} · {r.affected_system}</button>)}</section>}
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
                            confirm(
                              "Permanently delete " +
                                id +
                                " and its resolution?",
                            ) &&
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
                      {!t.history_context && <><p>{date(t.reported_at)} · Reported</p>
                      {t.resolved_at && <p>{date(t.resolved_at)} · Resolved</p>}</>}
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
                        <textarea
                          name="body"
                          required
                          placeholder="Add a comment"
                        />
                        <button>Comment</button>
                      </form>
                    </article>
                  </div>
                </div>
              )}
              {screen === "Assistant" && (
                <div className="conversation">
                  <article className="threads">
                    <h3>
                      <MessagesSquare size={16} /> Conversations
                    </h3>
                    <select
                      aria-label="Conversation"
                      value={sid}
                      onChange={(e) => selectChat(e.target.value)}
                    >
                      <option value="">New conversation</option>
                      {sessions.map((x) => (
                        <option key={x.id} value={x.id}>
                          {x.archived ? "Archived · " : ""}
                          {x.title}
                        </option>
                      ))}
                    </select>
                    <div>
                      {sessions.length === 0 && (
                        <p className="subtle">
                          Your recent conversations will appear here.
                        </p>
                      )}
                      {sessions.map((x) => (
                        <button
                          key={x.id}
                          aria-current={sid === x.id ? "true" : undefined}
                          title={x.title}
                          onClick={() => selectChat(x.id)}
                        >
                          <span>{x.title || "Conversation"}</span>
                          <small>
                            {x.archived
                              ? "Archived"
                              : x.active || "Campus"}{" "}
                            ·{" "}
                            {new Date(x.created_at).toLocaleDateString(
                              "en-GB",
                              { day: "numeric", month: "short" },
                            )}
                          </small>
                        </button>
                      ))}
                    </div>
                  </article>
                  <article className="chat-panel">
                    {archived ? (
                      <p>
                        Archived conversation from the previous dataset. Start a
                        new chat to investigate current incidents.
                      </p>
                    ) : (
                      <Companion
                        mood={
                          asking
                            ? "thinking"
                            : writing
                              ? "typing"
                              : answered
                                ? "answered"
                                : "ready"
                        }
                        expanded={!messages.length && !sid}
                        context={
                          active || sessions.find((x) => x.id === sid)?.active
                        }
                      />
                    )}
                    <div ref={chatScroll} className="chat-flow">
                      {!archived && !sid && !active && !asking && (
                        <div className="suggestions">
                          {[
                            [
                              TriangleAlert,
                              "Show the 10 most severe incidents",
                            ],
                            [ChartColumn, "Show monthly incident trends"],
                            [MapPin, "Which block has the most incidents?"],
                            [Sparkles, "How can we resolve LIVE-001?"],
                          ].map(([Icon, question]: [any, string]) => (
                            <button
                              className="plain"
                              key={question}
                              disabled={busy}
                              onClick={() => ask(question)}
                            >
                              <Icon size={17} />
                              <span>{question}</span>
                              <ArrowUpRight size={16} />
                            </button>
                          ))}
                        </div>
                      )}
                      {serviceError && <div role="alert"><span className="planning-status down">Service unavailable</span> Your question could not be completed. Try again.</div>}
                      {messages.map((m) => (
                        <section className="message" key={m.id}>
                          <b>{m.question}</b>
                          <AssistantReply
                            message={m}
                            onSource={archived ? null : open}
                          />
                          {!archived && m === messages.at(-1) && !asking && (
                            <div className="line reply-options">
                              {nextQuestions(m).map((choice: string) => (
                                <button
                                  key={choice}
                                  className="plain"
                                  disabled={busy}
                                  onClick={() => ask(choice)}
                                >
                                  {choice}
                                </button>
                              ))}
                            </div>
                          )}
                          <div className="line">
                            {!archived && (
                              <AnswerSources
                                message={m}
                                onOpen={(x) => x.startsWith("SOP-") ? go("Procedures", x) : open(x)}
                              />
                            )}
                            {["Helpful", "Unhelpful"].map((x, i) => (
                              <button
                                key={x}
                                onClick={() =>
                                  task(async () => {
                                    await api(
                                      "/feedback/" + m.id + "?helpful=" + !i,
                                      "POST",
                                    );
                                    notice("Feedback saved");
                                  })
                                }
                              >
                                {x}
                              </button>
                            ))}
                          </div>
                        </section>
                      ))}
                      {asking && (
                        <div className="pending-question">
                          <b>{asking}</b>
                          <span>Waiting for a response…</span>
                        </div>
                      )}
                    </div>
                    {!archived && (
                      <form
                        className="line compose"
                        onSubmit={(e) => {
                          e.preventDefault();
                          const input = e.currentTarget.querySelector("input");
                          ask(input.value, input);
                        }}
                      >
                        <input
                          readOnly={!!asking}
                          onChange={(e) => setWriting(!!e.target.value.trim())}
                          key={active + sid}
                          required
                          name="question"
                          defaultValue={active ? "How can we resolve it?" : ""}
                          placeholder="Ask about incidents…"
                          aria-label="Ask about campus incidents"
                        />
                        <button disabled={busy}>
                          <SendHorizontal size={16} />
                          Ask
                        </button>
                      </form>
                    )}
                  </article>
                </div>
              )}
              {screen === "Procedures" && (
                <>
                  {admin && (
                    <article>
                      <details>
                        <summary>Publish a procedure</summary>
                        <form
                          onSubmit={(e) => {
                            mutate("/sops", data(e));
                            e.currentTarget.reset();
                          }}
                        >
                          <Fields
                            fields="title category applicability diagnostic_steps recommended_actions verification escalation"
                            cats={me.categories}
                          />
                          <button>Publish</button>
                        </form>
                      </details>
                    </article>
                  )}
                  <CaseBrowser cases={diagnosticCases}/>
                  <LibraryNotes rows={library} admin={admin} mutate={mutate}/>
                    <Playbooks mutate={mutate}
                    sops={sops}
                    selected={id}
                    choose={choose}
                    query={sopSearch}
                    search={findSop}
                    remove={
                      admin
                        ? (s) => {
                            if (confirm("Remove this procedure?"))
                              mutate("/sops/" + s.sop_id, {}, "DELETE");
                          }
                        : null
                    }
                  />
                </>
              )}
              {screen === "Users" && admin && (
                <Directory
                  people={people}
                  me={me}
                  change={(uid, role) =>
                    mutate("/users/" + uid + "?role=" + role, {}, "PATCH")
                  }
                />
              )}
              {screen === "System" && admin && sys && (
                <>
                  <div className="saved-views system-views">
                    {["Usage", "Audit log"].map((name) => (
                      <button
                        key={name}
                        aria-pressed={section === name}
                        onClick={() => showSection(name)}
                      >
                        {name}
                      </button>
                    ))}
                  </div>
                  {section === "Usage" ? (
                    <>
                      {sys.groq && (
                        <GroqUsage initial={sys.groq} token={token} />
                      )}
                      <article>
                        <div className="plot-title">
                          <h3>Semantic index</h3>
                          <span className="status-tag">
                            <i /> External AI{" "}
                            {sys.enabled === "true" ? "on" : "off"}
                          </span>
                        </div>
                        <p>
                          {sys.index.ready} of {sys.index.total} documents
                          indexed.
                        </p>
                        {Object.entries(sys.cooldowns).map(
                          ([provider, seconds]) => (
                            <p key={provider}>
                              {provider} cooldown · {String(seconds)} seconds
                            </p>
                          ),
                        )}
                        <h3>Provider usage today · IST</h3>
                        <Grid rows={sys.usage} />
                      </article>
                    </>
                  ) : (
                    <article>
                      <h3>Audit log</h3>
                      <Grid rows={sys.audit} />
                    </article>
                  )}
                </>
              )}
              {screen === "Settings" && (
                <article>
                  <div className="account">
                    <h3>Account</h3>
                    <p>
                      {me.email} · {me.role}
                    </p>
                  </div>
                  <h3>Change password</h3>
                  <form
                    onSubmit={(e) => {
                      const { password } = data(e);
                      task(async () => {
                        const { error } = await auth.auth.updateUser({
                          password,
                        });
                        notice(error?.message || "Password updated");
                      });
                    }}
                  >
                    <label>
                      New password
                      <input
                        type="password"
                        name="password"
                        minLength={8}
                        required
                      />
                    </label>
                    <button>Update password</button>
                  </form>
                </article>
              )}
            </>
          )}
        </div>
      </main>
    </div>
  );
}
function App() {
  const [recovery,recover]=useState(false);
  const [auth, set] = useState<any>(),
    [session, change] = useState<any>(),
    [failure, fail] = useState(false);
  useEffect(() => {
    connect()
      .then((a) => {
        set(a);
        a.auth.onAuthStateChange((event, s) => {
          if(event==="PASSWORD_RECOVERY") recover(true);
          if(!s) recover(false);
          change(s);
        });
      })
      .catch(() => fail(true));
  }, []);
  if (failure)
    return (
      <article>
        Cannot reach the Incident Intelligence API.{" "}
        <button onClick={() => location.reload()}>Retry</button>
      </article>
    );
  return !auth || session === undefined ? (
    <progress />
  ) : session && recovery ? <Login auth={auth} recovery done={()=>recover(false)} /> : session ? (
    <Desk key={session.user.id} token={session.access_token} auth={auth} />
  ) : (
    <Login auth={auth} />
  );
}
createRoot(document.getElementById("root")!).render(<App />);
