import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "../../api";
import { useWorkspace } from "../../context/WorkspaceContext";
import { Card, EmptyState } from "../../ui";
import "./dashboard.css";

type Birthday = { employee_id: string; name: string; company_id: string; company: string; branch: string; date_of_birth: string };
type Summary = { alerts: { birthdays_by_month: Record<string, Birthday[]> } | null };

export default function Birthdays() {
  const { token, user, company, setCompanyId } = useWorkspace();
  const [params] = useSearchParams();
  const all = params.get("scope") === "all" && user.role === "OWNER";
  const [data, setData] = useState<Summary | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  useEffect(() => {
    let active = true;
    setData(null); setError("");
    if (!company && !all) { setLoading(false); return; }
    setLoading(true);
    const query = new URLSearchParams();
    if (!all && company) query.set("company_id", company.id);
    api<Summary>(`/employees/dashboard?${query}`, { token })
      .then(result => { if (active) setData(result); })
      .catch((err: Error) => { if (active) setError(err.message); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [token, company?.id, all]);

  return <div className="dashboard-page">
    <div className="page-head"><div><h1>Employee birthdays</h1><p>{all ? "All companies" : company?.name} · Active employees</p></div><Link className="btn ghost small" to="/app">Back to dashboard</Link></div>
    {loading ? <p role="status">Loading birthdays…</p> : error ? <p className="error" role="alert">Could not load birthdays: {error}</p> : !data?.alerts ? <EmptyState title="Birthdays are unavailable" note="Select a company you have access to." /> :
      <div className="dashboard-columns">{Array.from({ length: 12 }, (_, index) => {
        const month = new Date(2000, index, 1).toLocaleDateString(undefined, { month: "long" });
        const rows = data.alerts!.birthdays_by_month[String(index + 1)] || [];
        return <Card key={month} title={month} note={`${rows.length} ${rows.length === 1 ? "birthday" : "birthdays"}`}>
          {rows.length ? <ul className="dash-list">{rows.map(row => <li className="dash-row" key={row.employee_id}><div className="dashboard-person"><Link to={`/app/people/${row.employee_id}`} onClick={() => { if (row.company_id !== company?.id) setCompanyId(row.company_id); }}><strong>{row.name}</strong></Link><span className="muted">{[all ? row.company : "", row.branch].filter(Boolean).join(" · ")}</span></div><span>{new Date(`${row.date_of_birth}T12:00:00`).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" })}</span></li>)}</ul> : <p className="dashboard-birthday-empty muted">No birthdays</p>}
        </Card>;
      })}</div>}
  </div>;
}
