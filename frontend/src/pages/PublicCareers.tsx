import "./public-careers.css";
import { RichText } from "../components/RichText";
import { FormEvent, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { formatDate, StatusPill } from "../ui";

type Details = {first_name: string; last_name: string; email: string; phone: string; cover_letter: string};
type Job = {application_document_type: "CV" | "RESUME"; id: string; title: string; company: string; description: string; requirements: string; location: string; employment_type: string; closing_date: string | null; accepting: boolean; logo_data_url: string | null};
type Application = {application_document_type: "CV" | "RESUME"; cover_letter_name: string | null; application_id: string; title: string; company: string; stage: string; applied_at: string; details: Details; cv_name: string; editable: boolean};
const blank: Details = {first_name: "", last_name: "", email: "", phone: "", cover_letter: ""};

async function publicApi<T>(path: string, body?: object | FormData): Promise<T> {
  const result = await fetch(`/recruitment/public${path}`, {method: body ? "POST" : "GET", credentials: "omit", cache: "no-store", referrerPolicy: "no-referrer", headers: body instanceof FormData ? undefined : {"Content-Type": "application/json"}, body: body ? body instanceof FormData ? body : JSON.stringify(body) : undefined});
  const data = await result.json();
  if (!result.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Please check your entries and try again.");
  return data as T;
}

export default function PublicCareers({tracking = false}: {tracking?: boolean}) {
  const {jobId} = useParams();
  const [credentials] = useState(() => new URLSearchParams(window.location.hash.slice(1)));
  const [applicationId, setApplicationId] = useState(credentials.get("id") || "");
  const [email, setEmail] = useState("");
  const [job, setJob] = useState<Job | null>(null);
  const [application, setApplication] = useState<Application | null>(null);
  const [details, setDetails] = useState<Details>(blank);
  const [coverFile, setCoverFile] = useState<File | null>(null);
  const [cv, setCv] = useState<File | null>(null);
  const [showApplication, setShowApplication] = useState(false);
  const [editing, setEditing] = useState(false);
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const token = credentials.get("token") || "";
  useEffect(() => {
    const meta = document.createElement("meta"); meta.name = "referrer"; meta.content = "no-referrer"; document.head.appendChild(meta);
    let active = true;
    setLoading(true); setError("");
    const task = tracking ? token && credentials.get("id") ? publicApi<Application>(`/applications/${credentials.get("id")}/view`, {token}).then(data => {if (active) {setApplication(data); setDetails(data.details);}}) : Promise.resolve() : publicApi<Job>(`/jobs/${jobId}`).then(data => {if (active) setJob(data);});
    void task.catch((e: Error) => {if (active) setError(e.message);}).finally(() => {if (active) setLoading(false);});
    return () => {active = false; meta.remove();};
  }, [jobId, tracking, token, credentials]);

  function openApplication() {
    setShowApplication(true);
    window.requestAnimationFrame(() => {
      const section = document.getElementById("application");
      section?.scrollIntoView({behavior: "smooth", block: "start"});
      section?.querySelector<HTMLInputElement>("input:not([type=hidden])")?.focus({preventScroll: true});
    });
  }

  async function submit(event: FormEvent) {
    event.preventDefault(); setBusy(true); setError(""); setMessage("");
    try {
      const form = new FormData();
      for (const [key, value] of Object.entries(details)) if (key !== "cover_letter" && (!tracking || key !== "email")) form.set(key, value);
      for (const file of [cv, coverFile]) if (file && (file.size > 10 * 1024 * 1024 || !/\.(pdf|docx)$/i.test(file.name))) throw new Error("Each document must be a PDF or DOCX file up to 10 MB.");
      if (cv) form.set("cv", cv);
      if (coverFile) form.set("cover_letter_file", coverFile);
      if (tracking) form.set("token", token);
      const result = await publicApi<{message: string; application_id?: string}>(tracking ? `/applications/${application!.application_id}/edit` : `/jobs/${jobId}/apply`, form);
      setMessage(result.message + (result.application_id ? ` Your application ID: ${result.application_id}` : ""));
      setEditing(false);
      if (tracking) {
        const updated = await publicApi<Application>(`/applications/${application!.application_id}/view`, {token}); setApplication(updated); setDetails(updated.details);
      }
    } catch (e) {setError((e as Error).message);} finally {setBusy(false);}
  }
  async function recover(event: FormEvent) {
    event.preventDefault(); setBusy(true); setError(""); setMessage("");
    try {const result = await publicApi<{message: string}>("/tracking-link", {application_id: applicationId, email}); setMessage(result.message);} catch (e) {setError((e as Error).message);} finally {setBusy(false);}
  }
  const documentLabel = (tracking ? application?.application_document_type : job?.application_document_type) === "RESUME" ? "Résumé" : "CV";
  const fields = <><div className="form-grid">
    <label>First name<input required maxLength={100} autoComplete="given-name" value={details.first_name} onChange={e => setDetails({...details, first_name: e.target.value})} /></label>
    <label>Last name<input required maxLength={100} autoComplete="family-name" value={details.last_name} onChange={e => setDetails({...details, last_name: e.target.value})} /></label>
    {!tracking && <label>Email<input required type="email" autoComplete="email" value={details.email} onChange={e => setDetails({...details, email: e.target.value})} /><small>We will send your application ID and private tracking link here.</small></label>}
    <label>Phone<input type="tel" maxLength={50} autoComplete="tel" value={details.phone} onChange={e => setDetails({...details, phone: e.target.value})} /></label>
  </div><div className="careers-uploads"><h3>Application documents</h3><p className="muted">Upload both documents as PDF or DOCX files. Maximum 10 MB per file.</p>
  <label className="careers-upload">{tracking ? `Replace ${documentLabel} (optional)` : `${documentLabel} *`}<input type="file" required={!tracking} accept=".pdf,.docx" onChange={e => setCv(e.target.files?.[0] || null)} /><small>{tracking && application?.cv_name ? `Current file: ${application.cv_name}` : `Your ${documentLabel.toLowerCase()} with your qualifications and experience.`}</small></label>
  <label className="careers-upload">{tracking ? "Replace cover letter (optional)" : "Cover letter *"}<input type="file" required={!tracking} accept=".pdf,.docx" onChange={e => setCoverFile(e.target.files?.[0] || null)} /><small>{tracking && application?.cover_letter_name ? `Current file: ${application.cover_letter_name}` : "Tell us why you are a good fit for this role."}</small></label></div></>;


  return <main className="public-careers">
    <nav className="careers-nav"><strong>Careers</strong><span><Link to="/careers/track">Track an application</Link></span></nav>
    {loading ? <p role="status">Loading...</p> : <>
      {!tracking && job && <>
        <header className="careers-hero">
          <div className="careers-company">{job.logo_data_url && <img src={job.logo_data_url} alt={job.company} />}<span>{job.company}</span></div>
          <p className="careers-eyebrow">JOIN OUR TEAM</p><h1>{job.title}</h1>
          <div className="careers-facts"><span>{job.location || "Location not specified"}</span><span>{job.employment_type.replaceAll("_", " ")}</span><span>Closing date: {job.closing_date ? formatDate(job.closing_date) : "Not specified"}</span></div>
          <button className="btn" type="button" disabled={!job.accepting} aria-expanded={showApplication} aria-controls="application" onClick={openApplication}>{job.accepting ? "Apply for this role" : "Applications closed"}</button>
        </header>
        <div className="careers-layout"><article className="card careers-description"><h2>About the role</h2><RichText value={job.description} />{job.requirements && <section className="careers-requirements"><h2>What we are looking for</h2><RichText value={job.requirements} /></section>}<div className="careers-bottom-apply"><button className="btn" type="button" disabled={!job.accepting} aria-expanded={showApplication} aria-controls="application" onClick={openApplication}>{job.accepting ? "Apply for this role" : "Applications closed"}</button></div></article>
        {showApplication && <section id="application" className="card careers-application"><p className="careers-eyebrow">YOUR NEXT OPPORTUNITY</p><h2>Apply for this position</h2><p className="muted">Share your details, {documentLabel.toLowerCase()} and cover letter. No account is needed.</p>
          {!job.accepting ? <div className="careers-notice">This vacancy is no longer accepting applications.</div> : message ? <div className="careers-notice" role="status"><h3>Thank you for applying</h3><p>{message}</p><Link to="/careers/track">Track your application</Link></div> : <form onSubmit={submit}><fieldset disabled={busy}>{fields}<label className="careers-consent"><input type="checkbox" required /><span>I agree to share my details and application documents with {job.company} for recruitment.</span></label>{error && <p className="error" role="alert">{error}</p>}<button className="btn careers-submit" disabled={busy}>{busy ? "Submitting..." : "Submit application"}</button><p className="careers-email-note">You will receive an email with your application ID and private tracking link.</p></fieldset></form>}
        </section>}</div></>}

      {tracking && <section className="card card-pad"><h1>Track your application</h1>{application ? <><p>{application.company} · {application.title}</p><p>Application ID: <strong style={{overflowWrap: "anywhere"}}>{application.application_id}</strong></p><p>Applied {formatDate(application.applied_at)}</p><p>Current stage: <StatusPill value={application.stage} /></p><p className="muted">Your status updates here as the recruitment team reviews your application.</p>
        {editing ? <form onSubmit={submit}><fieldset disabled={busy}>{fields}<div className="actions"><button className="btn">Save changes</button><button type="button" className="btn ghost" onClick={() => {setEditing(false); setDetails(application.details); setCv(null); setCoverFile(null);}}>Cancel</button></div></fieldset></form> : <><h2>Your submission</h2><p>{application.details.first_name} {application.details.last_name}<br />{application.details.email}<br />{application.details.phone}</p><p style={{whiteSpace: "pre-wrap"}}>{application.details.cover_letter}</p><p>{documentLabel}: {application.cv_name}</p><p>Cover letter: {application.cover_letter_name || "Not uploaded"}</p>{application.editable ? <button type="button" className="btn" onClick={() => setEditing(true)}>Edit application</button> : <p className="muted">Editing is currently closed. Contact the recruitment team if you need a correction.</p>}</>}
      </> : <><p>Enter the application ID from your confirmation email and the email you applied with. We will email a private link to view your application.</p><form onSubmit={recover}><fieldset disabled={busy}><label>Application ID<input required value={applicationId} onChange={e => setApplicationId(e.target.value)} /></label><label>Email<input type="email" required autoComplete="email" value={email} onChange={e => setEmail(e.target.value)} /></label><button className="btn">{busy ? "Sending..." : "Send tracking link"}</button></fieldset></form></>}{message && <p role="status">{message}</p>}</section>}
    </>}{error && (tracking || !job) && <p className="error" role="alert">{error}</p>}
  </main>;
}
