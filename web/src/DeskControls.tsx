import React from "react";
export const date = (x: any) =>
  new Date(x).toLocaleString("en-IN", {
    timeZone: "Asia/Kolkata",
    dateStyle: "medium",
    timeStyle: "short",
  }) + " IST";
const label = (s: string) => s.replaceAll("_", " ");
export const data = (e: any) => {
  e.preventDefault();
  return Object.fromEntries(new FormData(e.currentTarget)) as Record<
    string,
    string
  >;
};
export function Grid({ rows }) {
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
export function Bars({ title, rows }) {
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
export function Fields({ fields, cats }) {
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
export function Facts({ record }) {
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
