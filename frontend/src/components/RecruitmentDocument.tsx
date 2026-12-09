import { useState } from "react";
import { apiDownload } from "../api";
import { DocumentPreview } from "./DocumentPreview";

export function RecruitmentDocument({path, token, filename, label}: {path: string; token: string; filename: string; label: string}) {
  const [open, setOpen] = useState(false);
  const [error, setError] = useState("");
  return <span style={{display: "inline-flex", flexWrap: "wrap", gap: 8, alignItems: "center", margin: "6px 8px 6px 0"}}>
    <button className="btn ghost small" type="button" onClick={() => setOpen(true)}>Open {label}</button>
    <button className="btn ghost small" type="button" onClick={() => void apiDownload(path, token, filename).catch((e: Error) => setError(e.message))}>Download {label}</button>
    {error && <span className="error" role="alert">{error}</span>}
    {open && <DocumentPreview path={path} previewPath={`${path}?preview=true`} token={token} filename={filename} onClose={() => setOpen(false)} />}
  </span>;
}
