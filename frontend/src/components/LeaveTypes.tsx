import { FormEvent, ReactNode, useEffect, useState } from "react";
import { api } from "../api";
import { formatLeaveDays, leaveDayBasisLabel, type LeaveType, type Country } from "../types";
import { IconPencil, IconPlus, IconTrash } from "./icons";
import { EmptyState, IconButton } from "../ui";

type Draft = {
  name: string;
  days: string;
  accrued: boolean;
  accrual_per_month: string;
  day_basis: "CALENDAR" | "WORKING";
};

const emptyDraft = (): Draft => ({
  name: "",
  days: "0",
  accrued: false,
  accrual_per_month: "1.75",
  day_basis: "WORKING",
});

function fromRow(row: LeaveType): Draft {
  const accrued = Boolean(row.accrued);
  const yearly = Number(row.days || 0);
  const monthly = Number(row.accrual_per_month || 0);
  return {
    name: row.name,
    days: String(row.days),
    accrued,
    accrual_per_month: accrued ? String(monthly || (yearly ? yearly / 12 : 1.75)) : "1.75",
    day_basis: row.day_basis === "CALENDAR" ? "CALENDAR" : "WORKING",
  };
}

function typePayload(draft: Draft) {
  if (draft.accrued) {
    return {
      accrued: true,
      accrual_per_month: Number(draft.accrual_per_month || 0),
      days: Number(draft.accrual_per_month || 0) * 12,
    };
  }
  return { accrued: false, accrual_per_month: 0, days: Number(draft.days || 0) };
}

export function LeaveTypes({
  token,
  apiBase,
  companyId,
  rows: initialRows,
  countryIds,
  initialCountryId,
  canManage,
  title = "Leave types",
  note = "For accrued types, set how many days are earned each month. Other types use a yearly day pot.",
  lead,
  onChange: notifyChange,
}: {
  token: string;
  apiBase: string;
  companyId: string;
  rows: LeaveType[];
  countryIds?: string[];
  initialCountryId?: string;
  canManage: boolean;
  title?: string;
  note?: string;
  lead?: ReactNode;
  onChange: (rows: LeaveType[]) => void;
}) {
  const [rows, setRows] = useState<LeaveType[]>(initialRows);
  const [countries, setCountries] = useState<Country[]>([]);
  const [countryId, setCountryId] = useState(initialCountryId || "");
  const [loadingCountry, setLoadingCountry] = useState(true);
  const countryKey = countryIds?.join(",") || "";
  useEffect(() => {
    let active = true;
    void api<Country[]>("/countries", {token}).then(list => {
      if (!active) return;
      const permitted = countryKey ? list.filter(c => countryKey.split(",").includes(c.id)) : [];
      setCountries(permitted);
      setCountryId(current => permitted.some(c => c.id === current) ? current : permitted[0]?.id || "");
    }).catch((e: Error) => { if (active) setError(e.message); });
    return () => {active = false;};
  }, [companyId, token, countryKey]);
  useEffect(() => {
    let active = true;
    setShowForm(false); setEditingId(null); setRows([]); setLoadingCountry(true);
    if (!countryId) {setLoadingCountry(false); return;}
    void api<LeaveType[]>(`${apiBase}/leave-types?company_id=${companyId}&country_id=${countryId}${canManage ? "&include_disabled=true" : ""}`, {token})
      .then(list => {if (active) {setRows(list); setError(null);}})
      .catch((e: Error) => {if (active) setError(e.message);})
      .finally(() => {if (active) setLoadingCountry(false);});
    return () => {active = false;};
  }, [apiBase, companyId, countryId, token, canManage]);
  function onChange(next: LeaveType[]) {setRows(next); notifyChange(next);}
  const [draft, setDraft] = useState<Draft>(emptyDraft);
  const [showForm, setShowForm] = useState(false);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [edit, setEdit] = useState<Draft>(emptyDraft());
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  function openCreate() {
    setShowForm(true);
    setEditingId(null);
    setDraft(emptyDraft());
    setError(null);
  }

  function closeCreate() {
    setShowForm(false);
    setDraft(emptyDraft());
    setError(null);
  }

  async function create(event: FormEvent) {
    event.preventDefault();
    if (!canManage || !draft.name.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const saved = await api<LeaveType>(`${apiBase}/leave-types`, {
        method: "POST",
        token,
        body: JSON.stringify({
          company_id: companyId,
          country_id: countryId,
          name: draft.name.trim(),
          ...typePayload(draft),
          day_basis: draft.day_basis,
        }),
      });
      onChange([...rows, saved].sort((a, b) => a.sort_order - b.sort_order || a.name.localeCompare(b.name)));
      closeCreate();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not add leave type");
    } finally {
      setBusy(false);
    }
  }

  async function saveEdit(event: FormEvent) {
    event.preventDefault();
    if (!canManage || !editingId || !edit.name.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const saved = await api<LeaveType>(`${apiBase}/leave-types/${editingId}`, {
        method: "PATCH",
        token,
        body: JSON.stringify({
          country_id: countryId,
          name: edit.name.trim(),
          ...typePayload(edit),
          day_basis: edit.day_basis,
        }),
      });
      onChange(rows.map((row) => (row.id === saved.id ? saved : row)));
      setEditingId(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not update leave type");
    } finally {
      setBusy(false);
    }
  }

  async function remove(row: LeaveType) {
    if (!canManage) return;
    setBusy(true);
    setError(null);
    try {
      const saved = await api<LeaveType>(`${apiBase}/leave-types/${row.id}`, { method: "PATCH", token,
        body: JSON.stringify({country_id: countryId, enabled: row.enabled === false}) });
      onChange(rows.map(item => item.id === row.id ? saved : item));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not delete leave type");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div>
      <div className="card-head">
        <div>
          <h3>{title}</h3>
          <p>{note}</p>
        </div>
        {canManage && countryId && !loadingCountry && !showForm ? (
          <button className="btn small" type="button" onClick={openCreate} style={{ flexShrink: 0 }}>
            <IconPlus /> Add leave type
          </button>
        ) : null}
      </div>
      <div className="card-pad"><label>Country<select value={countryId} disabled={busy} onChange={e => setCountryId(e.target.value)}>{!countries.length && <option value="">Add a company branch first</option>}{countries.map(c => <option key={c.id} value={c.id}>{c.name}</option>)}</select></label>
        <p className="muted">Settings apply to employees whose branch is in this country. Each country can have its own entitlement, accrual and day-counting rules. Existing settings are used until customised.</p>
      </div>
      {lead}
      {canManage && showForm ? (
        <form className="nested-block" onSubmit={create} style={{ margin: "1rem 1.1rem 0" }}>
          <div className="form-grid">
            <label>Name<input required placeholder="e.g. Annual leave" value={draft.name} onChange={(event) => setDraft({ ...draft, name: event.target.value })} /></label>
            <label>Accrual
              <select value={draft.accrued ? "yes" : "no"} onChange={(event) => setDraft({ ...draft, accrued: event.target.value === "yes" })}>
                <option value="yes">Accrued monthly</option>
                <option value="no">Yearly pot</option>
              </select>
            </label>
            {draft.accrued ? (
              <label>Days earned each month<input required type="number" min={0.01} step="0.01" value={draft.accrual_per_month} onChange={(event) => setDraft({ ...draft, accrual_per_month: event.target.value })} /></label>
            ) : (
              <label>Days<input required type="number" min={0} step="0.5" value={draft.days} onChange={(event) => setDraft({ ...draft, days: event.target.value })} /></label>
            )}
            <label>Counted as
              <select value={draft.day_basis} onChange={(event) => setDraft({ ...draft, day_basis: event.target.value as Draft["day_basis"] })}>
                <option value="WORKING">Working days</option>
                <option value="CALENDAR">Calendar days</option>
              </select>
            </label>
          </div>
          <div className="actions" style={{ marginTop: 12 }}>
            <button className="btn small" type="submit" disabled={busy}>{busy ? "Saving…" : "Save"}</button>
            <button className="btn ghost small" type="button" onClick={closeCreate}>Cancel</button>
          </div>
        </form>
      ) : null}
      {error ? <p className="error" style={{ margin: "0.75rem 1.1rem 0" }}>{error}</p> : null}
      {loadingCountry ? <p className="card-pad muted">Loading country settings...</p> : rows.length === 0 ? (
        <EmptyState title="No leave types" note="Add Annual, Sick, or another type this company uses." />
      ) : (
        <table>
          <thead>
            <tr>
              <th>Type</th>
              <th>Days</th>
              <th>Accrual</th>
              <th>Counted as</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.id}>
                {editingId === row.id ? (
                  <td colSpan={5}>
                    <form className="form-grid" onSubmit={saveEdit}>
                      <label>Name<input required value={edit.name} onChange={(event) => setEdit({ ...edit, name: event.target.value })} /></label>
                      <label>Accrual
                        <select value={edit.accrued ? "yes" : "no"} onChange={(event) => setEdit({ ...edit, accrued: event.target.value === "yes" })}>
                          <option value="yes">Accrued monthly</option>
                          <option value="no">Yearly pot</option>
                        </select>
                      </label>
                      {edit.accrued ? (
                        <label>Days earned each month<input required type="number" min={0.01} step="0.01" value={edit.accrual_per_month} onChange={(event) => setEdit({ ...edit, accrual_per_month: event.target.value })} /></label>
                      ) : (
                        <label>Days<input required type="number" min={0} step="0.5" value={edit.days} onChange={(event) => setEdit({ ...edit, days: event.target.value })} /></label>
                      )}
                      <label>Counted as
                        <select value={edit.day_basis} onChange={(event) => setEdit({ ...edit, day_basis: event.target.value as Draft["day_basis"] })}>
                          <option value="WORKING">Working days</option>
                          <option value="CALENDAR">Calendar days</option>
                        </select>
                      </label>
                      <div className="actions" style={{ gridColumn: "1 / -1" }}>
                        <button className="btn small" type="submit" disabled={busy}>Save</button>
                        <button className="btn ghost small" type="button" onClick={() => setEditingId(null)}>Cancel</button>
                      </div>
                    </form>
                  </td>
                ) : (
                  <>
                    <td data-label="Type">{row.name}<small className="muted" style={{display:"block"}}>{row.enabled === false ? "Unavailable in this country" : row.country_configured ? "Country settings" : "Existing settings"}</small></td>
                    <td data-label="Days">{row.accrued ? `${formatLeaveDays(row.accrual_per_month || Number(row.days) / 12)} / month` : formatLeaveDays(row.days)}</td>
                    <td data-label="Accrual">{row.accrued ? "Accrued monthly" : "Yearly pot"}</td>
                    <td data-label="Counted as">{leaveDayBasisLabel(row.day_basis)}</td>
                    <td className="row-actions">
                      {canManage ? (
                        <>
                          <IconButton
                            label="Edit"
                            onClick={() => { setEditingId(row.id); setEdit(fromRow(row)); setError(null); }}
                          >
                            <IconPencil />
                          </IconButton>
                          <IconButton label={row.enabled === false ? "Enable in this country" : "Disable in this country"} disabled={busy} onClick={() => void remove(row)}>
                            {row.enabled === false ? <IconPlus /> : <IconTrash />}
                          </IconButton>
                        </>
                      ) : null}
                    </td>
                  </>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}
