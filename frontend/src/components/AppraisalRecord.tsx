import { resultSuffix, objectiveSectionName } from "./appraisalTypes";
import { useEffect, useState } from "react";
import { api } from "../api";
import { Card, formatDate, formatDateTime, PageSkeleton } from "../ui";
import type { AppraisalPerson, Assessment, Development, SimpleAppraisal } from "./appraisalTypes";
import { nextTask, objectiveMaximum, formatCriterionRating, statusLabel } from "./appraisalTypes";
import { PreparationEditor, ScoringNote } from "./AppraisalForms";
import "../appraisals.css";

export default function AppraisalRecord({ identity, back, changed = () => {} }: { identity: string; back: () => void; changed?: () => void }) {
  const [record, setRecord] = useState<SimpleAppraisal | null>(null); const [error, setError] = useState(""); const [busy, setBusy] = useState(false);
  const [people, setPeople] = useState<AppraisalPerson[]>([]); const [peers, setPeers] = useState<SimpleAppraisal[]>([]); const [revision, setRevision] = useState(0);
  useEffect(() => { let active = true; setRecord(null); setError(""); setPeople([]); setPeers([]);
    api<SimpleAppraisal>(`/performance/simple/records/${identity}`).then(async data => {
      if (!active) return; setRecord(data);
      if (data.status === "PREPARATION") {
        const peerScope = data.permissions.hr ? "manage" : "team";
        const [persons, records] = await Promise.all([data.permissions.hr ? api<AppraisalPerson[]>(`/performance/simple/people?company_id=${data.company_id}`) : Promise.resolve([]), api<SimpleAppraisal[]>(`/performance/simple/records?company_id=${data.company_id}&scope=${peerScope}&review_id=${data.review_id}`)]);
        if (active) { setPeople(persons); setPeers(records); }
      }
    }).catch((e: Error) => { if (active) setError(e.message); }); return () => { active = false; };
  }, [identity, revision]);
  async function save(path: string, body: unknown, method = "PUT") {
    setBusy(true); setError("");
    try { const value = await api<SimpleAppraisal>(`/performance/simple/records/${identity}/${path}`, { method, body: JSON.stringify(body) }); setRecord(value); changed(); }
    catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  }
  if (!record) return <div className="appraisals"><button className="btn ghost small" onClick={back}>← Back to appraisals</button>{error ? <p className="error" role="alert">{error}</p> : <PageSkeleton />}</div>;
  const rights = record.permissions;
  const preparing = record.status === "PREPARATION" && (rights.hr || rights.manager && record.review.preparation === "MANAGER");
  const published = ["ACKNOWLEDGEMENT", "COMPLETED"].includes(record.status);
  const steps = ["SELF_REVIEW", "MANAGER_REVIEW", "DISCUSSION", "HR_REVIEW", "ACKNOWLEDGEMENT", "COMPLETED"];
  return <div className="appraisals ap-form"><div className="actions"><button className="btn ghost small" onClick={back}>← Back to appraisals</button><button className="btn ghost small" disabled={busy} onClick={() => setRevision(v => v + 1)}>Refresh record</button><button className="btn ghost small" onClick={() => window.print()}>Print</button></div>
    <section className="card card-pad ap-record-header"><div className="ap-heading"><div><span className="ap-eyebrow">{record.review.name}</span><h1>{record.context.employee_name}</h1><p>{record.context.job_title_name || "Employee"} · {record.context.department_name || record.context.branch_name}</p></div><span className={`ap-status ap-status-${record.status.toLowerCase()}`}>{statusLabel[record.status]}</span></div>
      <dl className="ap-meta"><div><dt>Performance period</dt><dd>{formatDate(record.review.start_date)} – {formatDate(record.review.end_date)}</dd></div><div><dt>Assigned appraiser</dt><dd>{record.context.manager_name}</dd></div><div><dt>Current deadline</dt><dd>{record.status === "COMPLETED" ? "Completed" : formatDate(record.deadline)}{record.overdue && <strong className="error"> · Overdue</strong>}</dd></div></dl>
      <ol className="ap-steps" aria-label="Appraisal progress">{steps.slice(0, 5).map((step, i) => <li key={step} aria-current={step === record.status ? "step" : undefined} className={steps.indexOf(record.status) > i ? "done" : step === record.status ? "current" : ""}><span>{steps.indexOf(record.status) > i ? "✓" : i + 1}</span>{statusLabel[step]}</li>)}</ol>
      <div className="ap-next"><strong>{record.preparation_ready && record.status === "PREPARATION" ? "Form ready — awaiting HR publication" : statusLabel[record.status]}</strong><p>{nextTask[record.status]}</p></div>
      {record.result.score && <div className="ap-result"><strong>{record.result.score}<small>{resultSuffix(record.result)}</small></strong><span>{record.result.rating}</span></div>}
      {record.result.unit === "percent" && record.review.template_snapshot.sections?.length && record.result.sections && <table><thead><tr><th>Section</th><th>Contribution</th><th>Section result</th></tr></thead><tbody>{record.review.template_snapshot.sections.map(section => <tr key={section.id}><td>{section.name}</td><td>{section.percentage}%</td><td>{record.result.sections?.[section.id] ?? "Pending"}%</td></tr>)}</tbody></table>}

    </section>
    {error && <div className="ap-error" role="alert"><p>{error}</p><button className="btn ghost small" disabled={busy} onClick={() => setRevision(v => v + 1)}>Reload latest version</button></div>}
    {preparing ? <PreparationEditor key={`${record.id}:${record.version}`} record={record} people={people} peers={peers} busy={busy} save={data => save("prepare", data)} /> : <Card title="Agreed objectives" padded><ScoringNote weighted={record.review.template_snapshot.weighted} sections={record.review.template_snapshot.sections} />{record.criteria.map(c => <article className="ap-criterion-summary" key={c.id}><small>{objectiveSectionName(c, record.review.template_snapshot)}{record.review.template_snapshot.weighted ? ` · Weight: ${c.weight || 1}` : ""}</small><h3>{c.title}</h3><p>{c.expected}</p>{c.evidence && <p className="muted">Evidence: {c.evidence}</p>}<p>Maximum marks: {objectiveMaximum(c)}</p>{c.due_date && <small>Due {formatDate(c.due_date)}</small>}</article>)}</Card>}
    {record.status !== "PREPARATION" && <>
      <AssessmentEditor key={`self:${record.version}`} record={record} manager={false} editable={rights.self_assess && record.status === "SELF_REVIEW"} busy={busy} save={data => save("self-review", data)} />
      {(!rights.own || published) && <AssessmentEditor key={`manager:${record.version}`} record={record} manager editable={rights.manager && ["MANAGER_REVIEW", "DISCUSSION"].includes(record.status)} busy={busy} save={data => save("manager-review", data)} />}
      {rights.manager && record.status === "DISCUSSION" ? <DiscussionEditor key={`discussion:${record.version}`} record={record} busy={busy} save={data => save("discussion", data)} /> : record.discussion.summary && <Card title="Discussion and agreed actions" padded><p>{formatDate(record.discussion.meeting_date)}</p><p className="ap-preserve">{record.discussion.summary}</p></Card>}
      {published && <Card title="Development actions" note="These actions continue after the appraisal is completed." padded>{record.discussion.actions?.length ? record.discussion.actions.map(a => <article className="ap-development" key={a.id}><div><strong>{a.title}</strong><p>Owner: {a.owner_id === record.employee_id ? record.context.employee_name : a.owner_id === record.manager_id ? record.context.manager_name : "Assigned colleague"} · Due {formatDate(a.due_date)}</p></div>{rights.manager || rights.finalize || rights.own && a.owner_id === record.employee_id ? <label>Progress<select aria-label={`Progress for ${a.title}`} disabled={busy} value={a.status} onChange={e => void save("development", { version: record.version, action_id: a.id, status: e.target.value }, "PATCH")}><option value="NOT_STARTED">Not started</option><option value="IN_PROGRESS">In progress</option><option value="COMPLETED">Completed</option></select></label> : <span>{a.status.replaceAll("_", " ")}</span>}</article>) : <p>No development actions recorded.</p>}</Card>}
      <RecordActions key={`actions:${record.version}`} record={record} busy={busy} save={data => save("action", data, "POST")} />
    </>}
    <details className="card card-pad ap-history"><summary>Appraisal history</summary>{record.history.length ? record.history.slice().reverse().map(h => <article key={`${h.version}:${h.action}`}><strong>{h.action.replaceAll("_", " ")}</strong><small>{h.actor} · {formatDateTime(h.at)}</small>{h.reason && <p>{h.reason}</p>}</article>) : <p>No workflow actions yet.</p>}</details>
  </div>;
}

function AssessmentEditor({ record, manager, editable, save, busy }: { record: SimpleAppraisal; manager: boolean; editable: boolean; save: (data: unknown) => Promise<void>; busy: boolean }) {
  const existing = manager ? record.manager_review : record.self_review;
  const [data, setData] = useState<Assessment>({ responses: record.criteria.map(c => existing.responses?.find(r => r.criterion_id === c.id) || { criterion_id: c.id, comment: "", rating: null }), achievements: existing.achievements || "", challenges: existing.challenges || "", support: existing.support || "", summary: existing.summary || "" });
  const update = (id: string, patch: { comment?: string; rating?: number | null }) => setData(d => ({ ...d, responses: d.responses.map(r => r.criterion_id === id ? { ...r, ...patch } : r) }));
  const visible = editable || Boolean(existing.submitted_at) || Boolean(existing.responses?.length);
  return <section className="card card-pad"><h2>{manager ? "Manager assessment" : "Employee self-review"}</h2>{!visible ? <p className="muted">{manager ? "The assigned manager has not submitted an assessment." : "The employee's draft is private until submitted."}</p> : <form className="ap-form" onSubmit={e => { e.preventDefault(); void save({ ...data, version: record.version, submit: (e.nativeEvent as SubmitEvent).submitter?.getAttribute("value") === "submit" }); }}>
    <p>{manager ? "Assess the agreed criteria using evidence. Ratings remain private from the employee until HR publishes the result." : "Explain your achievements and challenges. You can save a draft and return later. Your manager receives it when you submit."}</p>

    {record.criteria.map(c => { const response = data.responses.find(r => r.criterion_id === c.id)!; const self = record.self_review.responses?.find(r => r.criterion_id === c.id); return <fieldset className="ap-criterion" key={c.id}><legend>{record.review.template_snapshot.sections?.length ? `${objectiveSectionName(c, record.review.template_snapshot)}: ` : ""}{c.title}</legend><p>{c.expected}</p>{manager && self?.comment && <blockquote><small>Employee's response</small><p className="ap-preserve">{self.comment}</p></blockquote>}{manager && <label>Manager marks (0-{objectiveMaximum(c)}){editable ? <input type="number" min={0} max={objectiveMaximum(c)} step="0.01" value={response.rating ?? ""} onChange={e => update(c.id, {rating: e.target.value === "" ? null : Number(e.target.value)})} /> : <strong>{formatCriterionRating(c, response.rating)}</strong>}</label>}{editable ? <label>{manager ? "Evidence and explanation" : "What did you achieve?"}<textarea rows={3} maxLength={4000} value={response.comment} onChange={e => update(c.id, { comment: e.target.value })} /></label> : <p className="ap-preserve">{response.comment || "No comment"}</p>}</fieldset>; })}
    {(manager ? [["summary", "Overall manager summary"], ["achievements", "Strengths and achievements"], ["support", "Recommended support or training"]] : [["achievements", "Overall achievements"], ["challenges", "Challenges you experienced"], ["support", "Training or support you need"]]).map(([key, label]) => <label key={key}>{label}{editable ? <textarea rows={3} maxLength={5000} value={data[key as keyof Omit<Assessment, "responses">] || ""} onChange={e => setData({ ...data, [key]: e.target.value })} /> : <p className="ap-preserve">{String(data[key as keyof Omit<Assessment, "responses">] || "None recorded")}</p>}</label>)}
    {editable && <div className="actions"><button className="btn ghost" disabled={busy} value="draft">Save draft</button><button className="btn" disabled={busy} value="submit">{manager ? "Complete assessment and prepare discussion" : "Submit self-review to manager"}</button></div>}
    {existing.submitted_at && <small>Submitted {formatDateTime(existing.submitted_at)}</small>}
  </form>}</section>;
}

function DiscussionEditor({ record, save, busy }: { record: SimpleAppraisal; save: (data: unknown) => Promise<void>; busy: boolean }) {
  const [date, setDate] = useState(record.discussion.meeting_date || ""); const [summary, setSummary] = useState(record.discussion.summary || ""); const [actions, setActions] = useState<Development[]>(record.discussion.actions || []);
  const patch = (id: string, data: Partial<Development>) => setActions(actions.map(a => a.id === id ? { ...a, ...data } : a));
  return <form className="card card-pad ap-form" onSubmit={e => { e.preventDefault(); void save({ version: record.version, meeting_date: date, summary, actions, submit: (e.nativeEvent as SubmitEvent).submitter?.getAttribute("value") === "submit" }); }}><h2>Record the appraisal discussion</h2><p>Meet with the employee, explain the assessment, record any differing views, and agree practical next actions. Update your assessment above if the discussion changes it.</p>
    <label>Meeting date<input required type="date" value={date} onChange={e => setDate(e.target.value)} /></label><label>Discussion summary<textarea required rows={4} maxLength={5000} value={summary} onChange={e => setSummary(e.target.value)} /></label>
    <h3>Agreed development actions</h3>{actions.map(a => <fieldset className="ap-criterion" key={a.id}><div className="form-grid"><label className="span-2">Action<input required maxLength={500} value={a.title} onChange={e => patch(a.id, { title: e.target.value })} /></label><label>Responsible person<select value={a.owner_id} onChange={e => patch(a.id, { owner_id: e.target.value })}><option value={record.employee_id}>{record.context.employee_name}</option>{record.manager_id && <option value={record.manager_id}>{record.context.manager_name}</option>}</select></label><label>Due date<input required type="date" min={date} value={a.due_date} onChange={e => patch(a.id, { due_date: e.target.value })} /></label></div><button className="btn ghost small" type="button" onClick={() => setActions(actions.filter(item => item.id !== a.id))}>Remove action</button></fieldset>)}
    <button className="btn ghost small" type="button" disabled={actions.length >= 30} onClick={() => setActions([...actions, { id: crypto.randomUUID(), title: "", owner_id: record.employee_id, due_date: "", status: "NOT_STARTED" }])}>+ Add development action</button><div className="actions"><button className="btn ghost" disabled={busy} value="draft">Save discussion draft</button><button className="btn" disabled={busy} value="submit">Submit appraisal to HR</button></div>
  </form>;
}

function RecordActions({ record, save, busy }: { record: SimpleAppraisal; save: (data: unknown) => Promise<void>; busy: boolean }) {
  const [reason, setReason] = useState(""); const [agrees, setAgrees] = useState(true);
  const p = record.permissions;
  const actions: Array<[string, string]> = [];
  if (p.manager && record.status === "MANAGER_REVIEW") actions.push(["RETURN_SELF", "Return self-review to employee"]);
  if (p.finalize && record.status === "HR_REVIEW") actions.push(["PUBLISH", "Publish final result to employee"], ["RETURN_MANAGER", "Return to manager for correction"]);
  if (p.own && record.status === "ACKNOWLEDGEMENT") actions.push(["ACKNOWLEDGE", "Acknowledge receipt and complete"]);
  if (p.finalize && record.status === "ACKNOWLEDGEMENT" && new Date(`${record.review.acknowledgement_deadline}T23:59:59+03:00`) < new Date()) actions.push(["CLOSE", "Close without acknowledgement"]);
  if (p.reopen && record.status === "COMPLETED") actions.push(["REOPEN", "Reopen appraisal for correction"]);
  return <>{Object.keys(record.acknowledgement).length > 0 && <Card title="Employee acknowledgement" padded><p>{record.acknowledgement.received === false ? "Closed by HR after the acknowledgement deadline; employee receipt was not recorded." : record.acknowledgement.agrees ? "The employee acknowledged receipt and agreed with the assessment." : "The employee acknowledged receipt and recorded disagreement."}</p><p className="ap-preserve">{record.acknowledgement.comment || record.acknowledgement.reason}</p><small>{formatDateTime(record.acknowledgement.at)}</small></Card>}{actions.length > 0 && <section className="card card-pad ap-form"><h2>{record.status === "HR_REVIEW" ? "HR check and publication" : record.status === "ACKNOWLEDGEMENT" && p.own ? "Acknowledge your appraisal" : "Next action"}</h2>{record.status === "HR_REVIEW" && <p>Check that ratings have evidence, the discussion is recorded, and development responsibilities are clear. Return corrections to the manager; ratings cannot be silently changed by HR.</p>}{p.own && record.status === "ACKNOWLEDGEMENT" && <><p>Acknowledgement confirms you received and read the appraisal. You can disagree and still complete it.</p><label className="ap-check"><input type="checkbox" checked={agrees} onChange={e => setAgrees(e.target.checked)} />I agree with the assessment</label></>}<label>Comment / reason<textarea rows={3} maxLength={4000} value={reason} onChange={e => setReason(e.target.value)} placeholder="Required for returns, disagreement, reopening and closure without acknowledgement" /></label><div className="actions">{actions.map(([action, label]) => <button key={action} disabled={busy} className={`btn ${action.startsWith("RETURN") || action === "REOPEN" ? "ghost" : ""}`} onClick={() => void save({ version: record.version, action, reason, agrees })}>{label}</button>)}</div></section>}</>;
}
