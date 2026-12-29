import React, { useState, useEffect } from "react";
import {
  MessagesSquare,
  TriangleAlert,
  ChartColumn,
  MapPin,
  Sparkles,
  ArrowUpRight,
  SendHorizontal,
} from "lucide-react";
import { Unit } from "./Design";
import { CaseSource, LibraryNotes } from "./Intelligence";
import { Bars } from "./DeskControls";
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
          <strong>Atlas–01</strong>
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
  if (
    topics.length === 1 &&
    topics[0] === "causes" &&
    info.reply.style !== "plain"
  )
    suggestions.unshift(["plain", "Explain in simple words"]);
  if (
    ((info.intent === "recommend" && info.operations?.includes("lookup")) ||
      (info.proposed === "evidence" && info.state?.ticket)) &&
    info.reply?.style !== "full"
  )
    suggestions.splice(2, 0, ["full", "Full investigation"]);
  return suggestions
    .filter(([key]) => !topics.includes(key))
    .slice(0, 3)
    .map(([, question]) => question);
}

function AnswerSources({ message, onOpen }) {
  const sources = message.sources.filter(
    (x) =>
      !message.presentation?.table ||
      message.sources.length <= 10 ||
      x.startsWith("SOP-"),
  );
  const links = sources.map((x) => (
    <button className="plain" key={x} onClick={() => onOpen(x)}>
      {x}
    </button>
  ));
  if (sources.length <= 2) return <>{links}</>;
  return (
    <details className="evidence-log">
      <summary>View sources ({sources.length})</summary>
      <div className="line">{links}</div>
    </details>
  );
}

function EvidenceSummary({
  support,
}: {
  support?: { events: number; agree: number; assessment: string };
}) {
  if (!support || !support.events) return null;
  const { events, agree, assessment } = support;
  const label =
    assessment === "conflicting"
      ? "Mixed evidence"
      : assessment === "limited"
        ? "Limited evidence"
        : "Consistent evidence";
  return (
    <div className={"evidence-summary " + assessment}>
      <strong>{label}</strong>
      <span>
        {events === 1
          ? "Only one matching event was found."
          : `${agree} of ${events} distinct events share the most common recorded cause.`}
      </span>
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
  const notice =
    message.presentation?.synthetic_guidance &&
    sections[0].startsWith("Synthetic examples")
      ? sections.shift()
      : null;
  const generated =
    Boolean(message.provider) &&
    sections.some((x) => x.startsWith("AI assessment\n"));
  const structured =
    generated ||
    (message.presentation?.reply && sections.length > 1 && !table) ||
    sections.some((x) => x.startsWith("Evidence summary\n"));
  const mode = message.presentation?.planning_mode;
  const status = {
    primary: "AI online",
    backup: "Backup AI active",
    offline: "Local evidence mode",
    unvalidated: "Plan not validated",
  }[mode as string];
  const attribution = message.presentation?.composed
    ? message.provider + " · AI evidence summary"
    : generated
      ? message.provider +
        (message.presentation?.bounded
          ? " · AI evidence selection"
          : " · AI analysis")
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
            : (mode ? " · Planned by " : " · Planning assistance from ") +
              planner)}
      </small>
      {(message.presentation?.reply?.parts?.includes("causes") ||
        message.presentation?.reply?.style === "full") && (
        <EvidenceSummary support={message.presentation?.support} />
      )}
      {!!steps?.length && (
        <details className="evidence-log">
          <summary>How this answer was generated</summary>
          <ol>
            {message.presentation.planning_attempts?.map(
              (a: any, i: number) => (
                <li key={"provider-" + i}>
                  {a.provider}
                  {a.model && a.provider === "GROQ"
                    ? " (" + a.model.split("/").pop() + ")"
                    : ""}{" "}
                  · {a.result === "ok" ? "Plan accepted" : a.result}
                </li>
              ),
            )}
            {message.presentation.generation_attempts?.map(
              (a: any, i: number) => (
                <li key={"writer-" + i}>
                  {a.provider} · Evidence writer ·{" "}
                  {a.result === "ok" ? "Accepted" : a.result}
                </li>
              ),
            )}
            {steps.map((step, i) => (
              <li key={i}>{step}</li>
            ))}
          </ol>
          {message.presentation.elapsed_ms && (
            <small>
              Planning {message.presentation.elapsed_ms.planning} ms · Execution{" "}
              {message.presentation.elapsed_ms.execution} ms
            </small>
          )}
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
      {notice && (
        <div className="guidance-note" role="note">
          {notice}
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
        <p>{sections.join("\n\n")}</p>
      )}
      {message.presentation?.case_example && (
        <CaseSource record={message.presentation.case_example} />
      )}
      {!!message.presentation?.library?.length && (
        <LibraryNotes compact rows={message.presentation.library} />
      )}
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

export function useConversation({ api, task, refresh, busy, screen }) {
  const [sessions, threads] = useState<any[]>([]),
    [sid, session] = useState(""),
    [active, focus] = useState(""),
    [messages, history] = useState<any[]>([]);
  const archived = !!sid && sessions.find((x) => x.id === sid)?.archived;
  const chatScroll = React.useRef<HTMLDivElement>(null);
  const [asking, setAsking] = useState(""),
    [writing, setWriting] = useState(false),
    [answered, setAnswered] = useState(false),
    [serviceError, setServiceError] = useState(false);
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
        if (
          generation.current === current &&
          (e instanceof TypeError ||
            (e instanceof Error &&
              /timeout|unavailable|failed to fetch|aborted/i.test(e.message)))
        )
          setServiceError(true);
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
    const region = chatScroll.current;
    const newest = region?.querySelector<HTMLElement>(".message:last-child");
    if (screen !== "Assistant" || !region || !newest) return;

    // Preserve the start of the latest answer when the layout reflows.
    // Leave the scroll position alone if the reader has moved into history.
    const showLatest = () => {
      region.scrollTop = Math.max(0, newest.offsetTop - 12);
    };
    showLatest();
    let width = region.clientWidth;
    let following = true;
    const trackPosition = () => {
      if (width !== region.clientWidth) return;
      following =
        region.scrollTop + region.clientHeight >= region.scrollHeight - 16 ||
        Math.abs(region.scrollTop - newest.offsetTop) <= 24;
    };
    const resize = new ResizeObserver(() => {
      if (width === region.clientWidth) return;
      width = region.clientWidth;
      if (following) showLatest();
    });
    region.addEventListener("scroll", trackPosition, { passive: true });
    resize.observe(region);
    return () => {
      resize.disconnect();
      region.removeEventListener("scroll", trackPosition);
    };
  }, [screen, messages]);

  return {
    threads,
    history,
    resetCompanion,
    session,
    focus,
    sid,
    active,
    messages,
    sessions,
    archived,
    selectChat,
    asking,
    writing,
    answered,
    serviceError,
    ask,
    chatScroll,
    setWriting,
  };
}

export function Assistant({ conversation, api, task, busy, notice, go, open }) {
  const {
    sid,
    active,
    messages,
    sessions,
    archived,
    selectChat,
    asking,
    writing,
    answered,
    serviceError,
    ask,
    chatScroll,
    setWriting,
  } = conversation;
  return (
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
                {x.archived ? "Archived" : x.active || "Campus"} ·{" "}
                {new Date(x.created_at).toLocaleDateString("en-GB", {
                  day: "numeric",
                  month: "short",
                })}
              </small>
            </button>
          ))}
        </div>
      </article>
      <article className="chat-panel">
        {archived ? (
          <p>
            Archived conversation from the previous dataset. Start a new chat to
            investigate current incidents.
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
            context={active || sessions.find((x) => x.id === sid)?.active}
          />
        )}
        <div ref={chatScroll} className="chat-flow">
          {!archived && !sid && !active && !asking && (
            <div className="suggestions">
              {[
                [TriangleAlert, "Show the 10 most severe incidents"],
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
          {serviceError && (
            <div role="alert">
              <span className="planning-status down">Service unavailable</span>{" "}
              Your question could not be completed. Try again.
            </div>
          )}
          {messages.map((m) => (
            <section className="message" key={m.id}>
              <b>{m.question}</b>
              <AssistantReply message={m} onSource={archived ? null : open} />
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
                    onOpen={(x) =>
                      x.startsWith("SOP-") ? go("Procedures", x) : open(x)
                    }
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
  );
}
