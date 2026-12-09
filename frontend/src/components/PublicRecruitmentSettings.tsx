import { RecruitmentDocument } from "./RecruitmentDocument";
import { useState } from "react";
import { api } from "../api";
import type { Application, Job } from "./recruitmentTypes";

export function PublicRecruitmentSettings({job, token, onSaved}: {job: Job; token: string; onSaved: () => Promise<void>}) {
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const link = `${window.location.origin}/careers/jobs/${job.id}`;
  async function copyLink() {
    try {await navigator.clipboard.writeText(link); setMessage("Application link copied.");}
    catch {setMessage(`Copy this link: ${link}`);}
  }
  async function change(public_enabled: boolean, applicant_edit_enabled: boolean, application_document_type = job.application_document_type || "CV") {
    setBusy(true); setMessage("");
    try {
      await api(`/recruitment/jobs/${job.id}/public-settings`, {token, method: "PATCH", body: JSON.stringify({public_enabled, applicant_edit_enabled, application_document_type})});
      await onSaved(); setMessage("Public application settings saved.");
    } catch (e) {setMessage((e as Error).message);} finally {setBusy(false);}
  }
  return <section className="card card-pad" style={{marginBottom: 20}}><h2>Public applications</h2><fieldset disabled={busy}>
    <label><span><input type="checkbox" checked={!!job.public_enabled} onChange={e => void change(e.target.checked, !!job.applicant_edit_enabled)} /> Enable public application link</span></label>
    <label><span><input type="checkbox" checked={!!job.applicant_edit_enabled} onChange={e => void change(!!job.public_enabled, e.target.checked)} /> Allow applicants to edit while their application is at Applied</span></label>
    <label>Applicant document<select value={job.application_document_type || "CV"} onChange={e => void change(!!job.public_enabled, !!job.applicant_edit_enabled, e.target.value as "CV" | "RESUME")}><option value="CV">CV</option><option value="RESUME">Résumé</option></select></label>
    <p className="muted">Applicants must upload the selected document and a cover letter, both in PDF or DOCX format.</p>
    <p className="muted">Applicants do not need accounts. They receive an application ID and private tracking link by email. New applications and edits require an open vacancy before its closing date.</p>
    {job.public_enabled && <div className="actions"><a href={link} target="_blank" rel="noreferrer">Preview application page</a><button type="button" className="btn ghost small" onClick={() => void copyLink()}>Copy application link</button></div>}
  </fieldset>{message && <p role="status">{message}</p>}</section>;
}

export function ApplicantSubmission({application, token}: {application: Application; token: string}) {
  const data = application.applicant_data;
  if (!data) return null;
  return <details style={{padding: "12px 0"}}><summary>Applicant submission · {application.id}</summary><p>{data.first_name} {data.last_name}<br />{data.email}<br />{data.phone}</p><p style={{whiteSpace: "pre-wrap"}}>{data.cover_letter}</p>{application.applicant_cv_name && <RecruitmentDocument path={`/recruitment/applications/${application.id}/submission-cv`} token={token} filename={application.applicant_cv_name} label={application.application_document_type === "RESUME" ? "resume" : "CV"} />}{application.cover_letter_name && <RecruitmentDocument path={`/recruitment/applications/${application.id}/submission-cover-letter`} token={token} filename={application.cover_letter_name} label="cover letter" />}</details>;
}

export function ApplicationDocuments({application, token}: {application: Application; token: string}) {
  const label = application.application_document_type === "RESUME" ? "Resume" : "CV";
  return <div style={{display: "grid", gap: 16, padding: "12px 0"}}>
    <div><strong>{label}</strong>{application.applicant_cv_name ? <><p className="muted">{application.applicant_cv_name}</p><RecruitmentDocument path={`/recruitment/applications/${application.id}/submission-cv`} token={token} filename={application.applicant_cv_name} label={label} /></> : <p className="muted">No document uploaded with this application.</p>}</div>
    <div><strong>Cover letter</strong>{application.cover_letter_name ? <><p className="muted">{application.cover_letter_name}</p><RecruitmentDocument path={`/recruitment/applications/${application.id}/submission-cover-letter`} token={token} filename={application.cover_letter_name} label="cover letter" /></> : application.applicant_data?.cover_letter ? <p style={{whiteSpace: "pre-wrap"}}>{application.applicant_data.cover_letter}</p> : <p className="muted">No cover letter was saved with this application.</p>}</div>
  </div>;
}
