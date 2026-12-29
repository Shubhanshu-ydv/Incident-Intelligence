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
} from "./Workspace";
import { ArrowLeft, PanelLeftClose, PanelLeftOpen } from "lucide-react";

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
} from "lucide-react";
import { connect, request } from "./api";
import { LibraryNotes, Signals, CaseBrowser } from "./Intelligence";
import "./style.css";
import "./workspace.css";
import "./companion.css";
import { GroqUsage } from "./GroqUsage";
import { Assistant, useConversation } from "./Assistant";
import { IncidentList, useIncidentList } from "./IncidentList";
import { ReportTicket, TicketDetails } from "./Ticket";
import { Grid, Fields, Bars, data } from "./DeskControls";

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
try {
  document.documentElement.dataset.theme =
    localStorage.getItem("atlas-theme") === "dark" ? "dark" : "light";
} catch {}
function Login({ auth, recovery = false, done = () => {} }) {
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
        const { error } = await auth.auth.resetPasswordForEmail(email.trim(), {
          redirectTo: window.location.origin,
        });
        msg(
          error
            ? "Could not request a reset. Please try again later."
            : "If this address is registered, check your inbox for a reset link.",
        );
        return;
      }
      if (recovery) {
        const { error } = await auth.auth.updateUser({ password });
        if (error) {
          msg(error.message);
          return;
        }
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
              Atlas<span>.</span>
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
              <h2>
                {recovery
                  ? "Set password"
                  : forgot
                    ? "Reset password"
                    : signup
                      ? "Create an account"
                      : "Welcome back"}
              </h2>
              <p>
                {recovery
                  ? "Choose a new IncidentAtlas password."
                  : forgot
                    ? "Enter your account email to receive a reset link."
                    : signup
                      ? "Use an email you can verify."
                      : "Sign in to your campus incident workspace."}
              </p>
            </div>
            {!recovery && (
              <label>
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
              </label>
            )}
            {!forgot && (
              <label htmlFor="login-password">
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
                    autoComplete={
                      signup || recovery ? "new-password" : "current-password"
                    }
                  />
                  <button
                    className="peek"
                    type="button"
                    aria-label={
                      showPass ? "Hide characters" : "Show characters"
                    }
                    onClick={() => reveal(!showPass)}
                  >
                    {showPass ? <EyeOff size={18} /> : <Eye size={18} />}
                  </button>
                </span>
              </label>
            )}
            {!recovery && !signup && !forgot && (
              <button
                type="button"
                className="text-btn"
                onClick={() => {
                  setForgot(true);
                  msg("");
                }}
              >
                Forgot password?
              </button>
            )}
            {message && <p role="status">{message}</p>}
            <button className="auth-action" disabled={busy}>
              {busy
                ? "Please wait…"
                : recovery
                  ? "Save password"
                  : forgot
                    ? "Send reset link"
                    : signup
                      ? "Register"
                      : "Sign in"}{" "}
              <ArrowRight size={19} />
            </button>
            {forgot ? (
              <button
                type="button"
                className="text-btn"
                onClick={() => {
                  setForgot(false);
                  msg("");
                }}
              >
                Back to sign in
              </button>
            ) : recovery ? (
              <button
                type="button"
                className="text-btn"
                onClick={() => auth.auth.signOut({ scope: "local" })}
              >
                Cancel and sign out
              </button>
            ) : (
              <div className="auth-alt">
                {signup ? "Already registered?" : "New to IncidentAtlas?"}{" "}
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
              </div>
            )}
            <div className="auth-note">
              <ShieldCheck size={19} />
              <span>
                Use a unique IncidentAtlas password. Never enter your university
                password.
              </span>
            </div>
          </form>
        </div>
      </div>
    </main>
  );
}
function Desk({ token, auth }) {
  const [menu, toggleMenu] = useState(false);
  const [finder, showFinder] = useState(false),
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

  const [screen, screenTo] = useState("Overview"),
    [me, profile] = useState<any>(),
    [metric, metrics] = useState<any>(),
    [ticket, detail] = useState<any>(),
    [people, users] = useState<any[]>([]),
    [sys, system] = useState<any>(),
    [error, notice] = useState(""),
    [busy, loading] = useState(false),
    [version, reload] = useState(0),
    [id, choose] = useState(""),
    [sops, procedures] = useState<any[]>([]);
  const api = (path, method = "GET", body?) =>
    request(path, token, method, body);
  const refresh = () => reload((v) => v + 1);
  const inventory = useIncidentList(screen);
  const {
    rows,
    path,
    changeSort,
    filters: { sort },
  } = inventory;
  const conversation = useConversation({ api, task, refresh, busy, screen });
  const {
    sid,
    active,
    messages,
    resetCompanion,
    focus,
    session,
    history,
    threads,
  } = conversation;
  const [diagnosticCases, setDiagnosticCases] = useState<any[]>([]);
  const [library, setLibrary] = useState<any[]>([]);
  const [sopSearch, findSop] = useState("");
  const admin = me?.role === "Admin",
    t = ticket;
  // Preserve the exact list state when opening an incident, including the page and scroll position.
  function go(name, key = "", options: any = {}, restore = false) {
    if (!restore && me) {
      const previous = {
        name: screen,
        key: id,
        ...inventory.filters,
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
    inventory.restore(name, options);
    choose(key);
    if (name === "Assistant" && ("active" in options || "sid" in options)) {
      focus(options.active || "");
      session(options.sid || "");
      history([]);
    }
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
      jobs.push(get(path, inventory.receive));
    if (screen === "Detail") jobs.push(get("/incidents/" + id, detail));
    if (admin && ["Detail", "Users"].includes(screen))
      jobs.push(get("/users", users));
    if (screen === "System" && admin) jobs.push(get("/system", system));
    if (screen === "Procedures")
      jobs.push(
        get("/sops", procedures),
        get("/knowledge", setLibrary),
        get("/casebook", setDiagnosticCases),
      );
    if (screen === "Assistant") {
      jobs.push(get("/sessions", threads));
      if (sid) jobs.push(get("/sessions/" + sid, history));
    }
    task(() => Promise.all(jobs));
    return () => {
      valid = false;
    };
  }, [screen, version, me, screen === "Detail" ? id : null, path, sid]);
  const open = (x) => go("Detail", x);
  const investigate = (x = "") => go("Assistant", "", { active: x, sid: "" });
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
              {screen === "Overview" && me.role !== "User" && (
                <Signals {...{ token, open, mutate, version }} />
              )}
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

              {screen === "Incidents" && (
                <IncidentList {...{ inventory, admin, me, busy, open }} />
              )}
              {screen === "Report" && (
                <ReportTicket {...{ me, busy, api, task, back, open }} />
              )}
              {screen === "Detail" && t && (
                <TicketDetails
                  {...{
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
                  }}
                />
              )}
              {screen === "Assistant" && (
                <Assistant
                  {...{ conversation, api, task, busy, notice, go, open }}
                />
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
                  <CaseBrowser cases={diagnosticCases} />
                  <LibraryNotes rows={library} admin={admin} mutate={mutate} />
                  <Playbooks
                    mutate={mutate}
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
  const [recovery, recover] = useState(false);
  const [auth, set] = useState<any>(),
    [session, change] = useState<any>(),
    [failure, fail] = useState(false);
  useEffect(() => {
    connect()
      .then((a) => {
        set(a);
        a.auth.onAuthStateChange((event, s) => {
          if (event === "PASSWORD_RECOVERY") recover(true);
          if (!s) recover(false);
          change(s);
        });
      })
      .catch(() => fail(true));
  }, []);
  if (failure)
    return (
      <article>
        Cannot reach the IncidentAtlas API.{" "}
        <button onClick={() => location.reload()}>Retry</button>
      </article>
    );
  return !auth || session === undefined ? (
    <progress />
  ) : session && recovery ? (
    <Login auth={auth} recovery done={() => recover(false)} />
  ) : session ? (
    <Desk key={session.user.id} token={session.access_token} auth={auth} />
  ) : (
    <Login auth={auth} />
  );
}
createRoot(document.getElementById("root")!).render(<App />);
