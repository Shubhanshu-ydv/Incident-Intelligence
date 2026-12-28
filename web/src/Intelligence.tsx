import React, {useState,useEffect} from "react";
import { Activity, BookOpenCheck } from "lucide-react";
import { request } from "./api";
import "./intelligence.css";

function formData(e) {
  e.preventDefault();
  return Object.fromEntries(new FormData(e.currentTarget));
}

export function Signals({token,open,mutate,version}) {
  const [result,setResult]=useState<any>(null);
  const [failed,setFailed]=useState(false);
  useEffect(()=>{
    let valid=true, pending=false;
    async function load(){
      if (pending || document.hidden) return;
      pending=true;
      try {
        const data=await request("/signals",token);
        if(valid){setResult(data);setFailed(false)}
      } catch { if(valid)setFailed(true) }
      finally{pending=false}
    }
    load();
    const timer=setInterval(load,60000);
    document.addEventListener("visibilitychange",load);
    return ()=>{valid=false;clearInterval(timer);document.removeEventListener("visibilitychange",load)};
  },[token,version]);
  if(failed)return <p role="status">Incident monitoring unavailable. Retrying in one minute.</p>;
  if(!result)return null;
  const unreviewed=result.items.filter(s=>!s.decision).length;
  return <details className="iq-review" key={unreviewed} open={unreviewed>0}>
    <summary><Activity size={17}/> Incident signals · {unreviewed} pending <small>{result.checked} active reports · last hour</small></summary>
    <p>Checks new reports every minute while this overview is open. Sample tickets are excluded. Reviews never change incident status.</p>
    {result.truncated && <p>Showing the latest 250 active reports.</p>}
    {!result.items.length && <p>No duplicate, service spike or shared dependency detected in this window.</p>}
    {result.items.map(s=><section key={s.fingerprint}>
      <small>{s.kind} · {s.locations.join(", ")} · {Math.ceil((Date.parse(s.latest)-Date.parse(s.earliest))/60000)} min span</small>
      <h3>{s.label}</h3><p>{s.recommendation}</p>
      <div className="line">{s.ids.map(id=><button className="plain" key={id} onClick={()=>open(id)}>{id}</button>)}</div>
      {s.decision ? <p>Review {s.decision} · {s.note}</p> :
        <form onSubmit={e=>mutate("/signals/"+s.fingerprint,formData(e))}>
          <label>Recommendation review<select name="decision" required defaultValue=""><option value="" disabled>Choose a decision</option><option value="confirmed">Confirm for investigation</option><option value="dismissed">Dismiss</option></select></label>
          <label>What did you verify?<input required maxLength={500} name="note"/></label>
          <button>Save review</button>
        </form>}
    </section>)}
  </details>
}

export function DraftNote({submit}) {
 return <details className="iq-review">
   <summary>Submit reusable knowledge</summary>
   <p>Write a new, anonymous summary for administrator review. Remove names, IDs, contact details, private locations and account information.</p>
   <form onSubmit={e=>submit(formData(e),e.currentTarget)}>
    <label>Symptom<textarea required name="symptom"/></label>
    <label>Finding and uncertainty<textarea required name="finding"/></label>
    <label>Action tried and observed result<textarea required name="action"/></label>
    <label>Outcome<select name="outcome" defaultValue="unknown">{["resolved","partial","failed","unknown"].map(o=><option key={o}>{o}</option>)}</select></label>
    <button>Send for review</button>
   </form>
 </details>
}

export function LibraryNotes({rows,admin=false,mutate=undefined as any,compact=false}) {
 const [search,setSearch]=useState("");
 const [outcome,setOutcome]=useState("");
 const found=rows.filter(r=>(!outcome||r.outcome===outcome)&&[r.service,r.key,r.symptom,r.finding,r.action].join(" ").toLowerCase().includes(search.toLowerCase()));
 return <details className="iq-review">
   <summary><BookOpenCheck size={18}/>{compact?"Related case notes":"Case library"} · {rows.length}</summary>
   <p>Separate from incident totals and timing. Partial, failed and unknown outcomes are observations only.</p>
   {!compact && <div className="line">
     <input type="search" placeholder="Find a case note" aria-label="Search case notes" value={search} onChange={e=>setSearch(e.target.value)}/>
     <select aria-label="Case outcome" value={outcome} onChange={e=>setOutcome(e.target.value)}><option value="">All outcomes</option>{["resolved","partial","failed","unknown"].map(v=><option key={v}>{v}</option>)}</select>
   </div>}
   {!found.length && <p>No matching notes.</p>}
   <div className="iq-notes">{found.map(r=><section key={r.key}>
     <small>{r.key} · {r.service} · {r.synthetic?"Synthetic":r.published?"Published":"Draft"}</small>
     <h3>{r.symptom}</h3>
     <p>{r.finding}</p><p><strong>{r.outcome.toUpperCase()}</strong> · {r.action}</p>
     {admin && !r.synthetic && <button className="plain" onClick={()=>{
       if(confirm(r.published?"Withdraw this note?":"Confirm the summary is accurate and contains no private information. Publish to all signed-in users?"))mutate("/knowledge/"+r.key,{published:!r.published},"PATCH")
     }}>{r.published?"Withdraw":"Approve and publish"}</button>}
   </section>)}</div>
 </details>
}

export function Revision({current,mutate}) {
 const fields=["title","applicability","diagnostic_steps","recommended_actions","verification","escalation"];
 return <details className="iq-review" key={current.sop_id+current.version}>
   <summary>Revise procedure · {current.revisions?.length||0} previous</summary>
   <form onSubmit={e=>mutate("/sops/"+current.sop_id,{...formData(e),version:current.version,category:current.category},"PATCH")}>
     {fields.map(k=><label key={k}>{k.replaceAll("_"," ")}<textarea required name={k} defaultValue={Array.isArray(current[k])?current[k].join("\n"):current[k]}/></label>)}
     <button>Publish revision</button>
   </form>
   {current.revisions?.map(r=><details key={r.version}><summary>{r.version}</summary>{fields.map(k=><p key={k}><strong>{k.replaceAll("_"," ")}</strong> · {Array.isArray(r[k])?r[k].join(" · "):r[k]}</p>)}</details>)}
 </details>
}

export function CaseSource({record:r,listing=false}) {
  return <details className="iq-review">
    <summary><BookOpenCheck size={16}/>{listing ? r.report : "View case evidence"} · {r.id}</summary>
    <section>
      <small>{r.location} · {r.department} · {r.minutes} min</small>
      <h3>{listing ? r.service : r.report}</h3>
      <p><strong>Observed</strong> · {r.observation}</p>
      <p><strong>Check</strong> · {r.check}</p>
      <p><strong>Recorded cause</strong> · {r.finding}</p>
      {r.attempt && <p><strong>{r.attempt_result === "partial" ? "Partial result" : "Unsuccessful attempt"}</strong> · {r.attempt}</p>}
      <p><strong>Resolution</strong> · {r.action}</p>
      <p><strong>Verification</strong> · {r.verification}</p>
      <small>Synthetic training case. Excluded from ticket totals and averages.</small>
    </section>
  </details>
}

export function CaseBrowser({cases}) {
  const [query,setQuery]=useState("");
  const [service,setService]=useState("");
  const [limit,setLimit]=useState(8);
  if(!cases.length) return null;
  const services=Array.from(new Set<string>(cases.map(r=>r.service))).sort();
  const found=cases.filter(r=>(!service || r.service===service) &&
    [r.id,r.location,r.department,r.service,r.report,r.observation,r.finding,r.action].join(" ").toLowerCase().includes(query.trim().toLowerCase()));
  return <details className="iq-review case-browser">
    <summary><BookOpenCheck size={18}/>Diagnostic cases · {cases.length}</summary>
    <p>Compare symptoms and verified outcomes in synthetic exercises across {services.length} services. These cases are separate from incident totals.</p>
    <div className="line">
      <input aria-label="Find a diagnostic case" type="search" placeholder="Case ID, symptom or location" value={query} onChange={e=>{setQuery(e.target.value);setLimit(8)}}/>
      <select aria-label="Diagnostic service" value={service} onChange={e=>{setService(e.target.value);setLimit(8)}}>
        <option value="">All services</option>
        {services.map(s=><option key={s}>{s}</option>)}
      </select>
    </div>
    <p aria-live="polite">Showing {Math.min(limit,found.length)} of {found.length} cases</p>
    {found.slice(0,limit).map(r=><CaseSource key={r.id} record={r} listing/>)}
    {found.length>limit && <button className="plain" onClick={()=>setLimit(n=>n+8)}>Show more cases</button>}
  </details>
}
