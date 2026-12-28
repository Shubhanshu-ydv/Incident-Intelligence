import React, { useEffect, useState } from "react";
import { Activity } from "lucide-react";
import { request } from "./api";

type WindowCount = { left: number; limit: number; reset: number | null };
type ModelUsage = {
  model: string;
  observed?: number;
  status?: number;
  tokens?: WindowCount;
  requests?: WindowCount;
  retry?: number;
};
type Usage = {
  models: ModelUsage[];
  now: number;
  used: number;
  cap: number;
  cooldown: number;
};

function duration(seconds: number) {
  const t = Math.max(0, Math.ceil(seconds));
  if (t >= 3600)
    return Math.floor(t / 3600) + "h " + Math.floor((t % 3600) / 60) + "m";
  if (t >= 60) return Math.floor(t / 60) + "m " + (t % 60) + "s";
  return t + "s";
}

function Meter({
  label,
  value,
  now,
}: {
  label: string;
  value?: WindowCount;
  now: number;
}) {
  if (!value)
    return (
      <div className="qm">
        <strong>{label}</strong>
        <div>Waiting for Groq to report this limit</div>
      </div>
    );
  const expired = value.reset != null && value.reset <= now;
  const warn = !expired && value.left <= value.limit * 0.2;
  return (
    <div className={"qm" + (expired ? " past" : warn ? " warn" : "")}>
      <div className="qspread">
        <span>{label}</span>
        <span>
          <strong>{value.left.toLocaleString()}</strong> /{" "}
          {value.limit.toLocaleString()} left
        </span>
      </div>
      <progress
        aria-label={label + " remaining at last response"}
        value={value.left}
        max={value.limit}
      />
      <div className="qnote">
        {expired
          ? "Reset time passed · Last reading shown"
          : value.reset == null
            ? "Reset time unavailable"
            : "Resets in " + duration(value.reset - now)}
        {warn && (
          <b> · {value.left === 0 ? "Limit reached" : "80% or more used"}</b>
        )}
      </div>
    </div>
  );
}

export function GroqUsage({
  initial,
  token,
}: {
  initial: Usage;
  token: string;
}) {
  const [sample, setSample] = useState({ data: initial, at: Date.now() });
  const [clock, tick] = useState(Date.now());
  const [offline, setOffline] = useState(false);
  useEffect(() => {
    setSample({ data: initial, at: Date.now() });
    setOffline(false);
  }, [initial]);
  useEffect(() => {
    let mounted = true,
      waiting = false;
    const update = async () => {
      if (document.hidden || waiting) return;
      waiting = true;
      try {
        const data = await request("/system/groq", token);
        if (mounted) {
          setSample({ data, at: Date.now() });
          setOffline(false);
        }
      } catch {
        if (mounted) setOffline(true);
      } finally {
        waiting = false;
      }
    };
    const countdown = setInterval(() => tick(Date.now()), 1000);
    const poll = setInterval(update, 15000);
    document.addEventListener("visibilitychange", update);
    return () => {
      mounted = false;
      clearInterval(countdown);
      clearInterval(poll);
      document.removeEventListener("visibilitychange", update);
    };
  }, [token]);
  const { data, at } = sample;
  const now = data.now + Math.max(0, clock - at) / 1000;
  return (
    <article className="qpanel">
      <div className="qspread">
        <h3>
          <Activity size={18} /> Groq limits
        </h3>
        <span className="qnote">
          {offline
            ? "Refresh failed · Showing saved readings"
            : "Checks saved readings every 15s"}
        </span>
      </div>
      <p>
        Remaining quota at each model’s last response. New Groq calls update
        these readings.
      </p>
      <div className="qmodels">
        {data.models.map((m) => {
          const router = m.model.endsWith("-20b");
          const updated = m.observed
            ? new Date(m.observed * 1000).toLocaleString("en-IN", {
                day: "numeric",
                month: "short",
                hour: "2-digit",
                minute: "2-digit",
                second: "2-digit",
                timeZone: "Asia/Kolkata",
              })
            : "";
          return (
            <section key={m.model} aria-label={m.model}>
              <div className="qspread">
                <strong>{router ? "GPT-OSS 20B" : "GPT-OSS 120B"}</strong>
                <span className="qtag">
                  {router ? "Question planning" : "Answer generation"}
                </span>
              </div>
              <div className="qnote">
                {updated
                  ? "Last response · " + updated + " IST"
                  : "No response recorded yet"}
              </div>
              {m.status === 429 ? (
                <div className="qalert">
                  Last request rate limited
                  {m.retry && m.retry > now
                    ? " · Retry in " + duration(m.retry - now)
                    : ""}
                </div>
              ) : m.status >= 400 ? (
                <div className="qalert">Last response · HTTP {m.status}</div>
              ) : null}
              <Meter label="Tokens per minute" value={m.tokens} now={now} />
              <Meter label="Requests per day" value={m.requests} now={now} />
            </section>
          );
        })}
      </div>
      <div className="qfoot">
        <b>App safety cap</b> · {data.used} of {data.cap} Groq attempts used
        today in this server process. The counter restarts with the server.
        {data.used >= data.cap && (
          <div className="qalert">App cap reached. Groq calls are paused.</div>
        )}
        {data.cooldown > now && (
          <div className="qalert">
            Groq cooldown · {duration(data.cooldown - now)} remaining
          </div>
        )}
      </div>
    </article>
  );
}
