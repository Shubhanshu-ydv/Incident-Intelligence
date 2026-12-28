import React, { useEffect, useRef, useState } from "react";
import {
  Sun,
  Moon,
  MapPin,
  Clock3,
  Boxes,
  Radio,
  TriangleAlert,
  CircleCheck,
  Timer,
  ChevronRight,
} from "lucide-react";
import "@fontsource-variable/space-grotesk";
import "@fontsource-variable/orbitron";
import "@fontsource/ibm-plex-mono/latin-500.css";

export function Brand() {
  return (
    <div className="brand">
      <img src="/atlas.svg" width={34} height={34} alt="" />
      Incident<span>Atlas</span>
    </div>
  );
}

function Clock() {
  const [now, set] = useState(new Date());
  useEffect(() => {
    const id = setInterval(() => set(new Date()), 1000);
    return () => clearInterval(id);
  }, []);
  return (
    <span className="clock">
      <Clock3 size={15} />
      {now.toLocaleTimeString("en-GB", { timeZone: "Asia/Kolkata" })} IST
    </span>
  );
}
export function Mast() {
  const [dark, set] = useState(
    () => document.documentElement.dataset.theme === "dark",
  );
  return (
    <div className="mast">
      <div className="campus-id">
        <MapPin size={17} />
        <span>Chandigarh University</span>
        <i>/</i> Gharuan
      </div>
      <div className="tools">
        <Clock />
        <button
          className="tool"
          title={dark ? "Switch to light mode" : "Switch to dark mode"}
          aria-label={dark ? "Switch to light mode" : "Switch to dark mode"}
          onClick={() => {
            document.documentElement.dataset.theme = dark ? "light" : "dark";
            set(!dark);
            try {
              localStorage.setItem(
                "atlas-theme",
                document.documentElement.dataset.theme,
              );
            } catch {}
          }}
        >
          {dark ? <Sun size={18} /> : <Moon size={17} />}
        </button>
      </div>
    </div>
  );
}

export function Unit({ compact = false, mood = "" }) {
  const canvas = useRef<HTMLCanvasElement>(null),
    [ready, set] = useState(false);
  useEffect(() => {
    let dispose: () => void,
      alive = true;
    const el = canvas.current;
    if (!window.WebGL2RenderingContext) return;
    const lost = () => set(false);
    const restored = () => set(true);
    el.addEventListener("webglcontextlost", lost);
    el.addEventListener("webglcontextrestored", restored);
    import("./unit")
      .then(({ mount }) => {
        if (!alive) return;
        dispose = mount(canvas.current, () => set(true));
      })
      .catch(() => {
        if (alive) set(false);
      });
    return () => {
      alive = false;
      el.removeEventListener("webglcontextlost", lost);
      el.removeEventListener("webglcontextrestored", restored);
      dispose?.();
    };
  }, []);
  useEffect(() => {
    canvas.current?.dispatchEvent(new Event("expression"));
  }, [mood]);
  function spin(delta: number) {
    const target = canvas.current;
    target?.dispatchEvent(
      delta
        ? new CustomEvent("rotate-unit", { detail: delta })
        : new Event("reset-unit"),
    );
  }
  return (
    <div className={"stage" + (compact ? " compact" : "")}>
      <div className="orrery" aria-hidden="true">
        <div />
        <div />
        <div />
        <i />
        <b />
      </div>
      <div className="unit-shadow" />
      <div
        className="unit"
        style={{ backgroundImage: ready ? "none" : "url(/atlas-unit.png)" }}
      >
        <canvas
          ref={canvas}
          data-mood={mood}
          tabIndex={ready ? 0 : -1}
          aria-label={
            "Atlas-01 campus assistant. Drag or use arrow keys to rotate. Home resets." +
            (mood ? " Tap or press Enter to wave." : "")
          }
          role="img"
          onKeyDown={(e) => {
            if (mood && e.key === "Enter")
              e.currentTarget.dispatchEvent(new Event("wave"));
            if (["ArrowLeft", "ArrowRight", "Home"].includes(e.key)) {
              e.preventDefault();
              spin(e.key === "Home" ? 0 : e.key === "ArrowLeft" ? -0.52 : 0.52);
            }
          }}
          onDoubleClick={() => spin(0)}
        />
      </div>
      {!compact && (
        <>
          <span className="unit-caption">
            Atlas–01<span>Campus assistant</span>
          </span>
          <div className="unit-marks" aria-hidden="true">
            +<i />+<i />+
          </div>
        </>
      )}
    </div>
  );
}
const info = [
  ["total", "Total incidents", Boxes],
  ["active", "Active", Radio],
  ["critical", "Critical · all", TriangleAlert],
  ["resolved", "Resolved", CircleCheck],
  ["mttr", "Avg. resolution", Timer],
] as const;
export function Stats({ metric }) {
  return (
    <section className="metrics">
      {info.map(([k, l, Icon]) => (
        <article key={k}>
          <small>
            <Icon size={16} />
            {l}
          </small>
          <strong>
            {metric[k] == null
              ? "—"
              : Number(metric[k]).toLocaleString("en-US")}
          </strong>
          {k === "mttr" && <span> min</span>}
        </article>
      ))}
    </section>
  );
}
export function OverviewCharts({ metric, more, action = "View analytics" }) {
  const colors = {
    Critical: "#ff6122",
    High: "#ffad62",
    Medium: "#989da3",
    Low: "#d7d8d8",
  };
  const dist = metric.Severity.slice().sort(
    (a, b) =>
      Object.keys(colors).indexOf(a.label) -
      Object.keys(colors).indexOf(b.label),
  );
  let point = 0;
  const arcs = dist
    .filter((x) => x.n)
    .map((x) => {
      const start = point;
      point += (360 * x.n) / metric.total;
      return (
        colors[x.label] +
        " " +
        start +
        "deg " +
        Math.max(start, point - 1.4) +
        "deg, var(--panel) " +
        Math.max(start, point - 1.4) +
        "deg " +
        point +
        "deg"
      );
    });
  const cats = metric.Category.slice()
    .sort((a, b) => b.n - a.n)
    .slice(0, 5);
  return (
    <div className="columns visual">
      <article>
        <div className="plot-title">
          <h3>Severity breakdown</h3>
          <small>All incidents</small>
        </div>
        <div className="severity-plot">
          <div
            className="donut"
            style={{
              background: arcs.length
                ? "conic-gradient(" + arcs.join(",") + ")"
                : "var(--line)",
            }}
          >
            <div>
              <b>{Number(metric.total).toLocaleString("en-US")}</b>
              <small>Total</small>
            </div>
          </div>
          <div className="legend">
            {dist.map((item) => (
              <div key={item.label}>
                <i style={{ background: colors[item.label] }} />
                {item.label}
                <b>{item.n}</b>
                <span>{((item.n * 100) / metric.total).toFixed(1)}%</span>
              </div>
            ))}
          </div>
        </div>
      </article>
      <article>
        <div className="plot-title">
          <h3>Top categories</h3>
          <button className="text-btn" onClick={more}>
            {action} <ChevronRight size={15} />
          </button>
        </div>
        <div className="top-cats">
          {cats.map((x) => (
            <div key={x.label} className="bar">
              <span>{x.label}</span>
              <div>
                <i style={{ width: (100 * x.n) / cats[0].n + "%" }} />
              </div>
              <b>{x.n}</b>
            </div>
          ))}
        </div>
      </article>
    </div>
  );
}
