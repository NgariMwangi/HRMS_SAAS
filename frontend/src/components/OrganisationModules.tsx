import { useEffect, useState } from "react";
import { api } from "../api";
import { Card } from "../ui";

type Module = {key:string; label:string; description:string; requires?:string[]};
type Configuration = {modules:Module[]; enabled_modules:string[]};

export default function OrganisationModules({tenantId, token}:{tenantId:string; token:string}) {
  const [configuration,setConfiguration]=useState<Configuration|null>(null);
  const [enabled,setEnabled]=useState<string[]>([]);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  const [notice,setNotice]=useState("");
  const endpoint=`/platform/tenants/${tenantId}/module-access`;
  useEffect(() => {
    let active=true;
    void api<Configuration>(endpoint,{token}).then(value => {if(active){setConfiguration(value);setEnabled(value.enabled_modules);}}).catch((e:Error) => {if(active)setError(e.message);});
    return () => {active=false;};
  },[endpoint,token]);
  function toggle(module:Module,checked:boolean) {
    setNotice("");
    setEnabled(current => {
      const next=new Set(current);
      if(checked){next.add(module.key);module.requires?.forEach(key => next.add(key));}
      else {next.delete(module.key);configuration?.modules.filter(m => m.requires?.includes(module.key)).forEach(m => next.delete(m.key));}
      return [...next];
    });
  }
  async function save() {
    setBusy(true);setError("");setNotice("");
    try {
      const value=await api<Configuration>(endpoint,{token,method:"PUT",body:JSON.stringify({enabled_modules:enabled})});
      setConfiguration(value);setEnabled(value.enabled_modules);setNotice("Module access saved. Changes apply across this organisation's companies, owners and employees.");
    } catch(e){setError((e as Error).message);} finally {setBusy(false);}
  }
  return <Card title="Module access" padded>
    <p>Select the modules included in this organisation’s agreement. Disabled modules are hidden and their API access is blocked. Existing records are retained when a module is disabled.</p>
    <p className="muted">Employee records, company setup, login and workspace settings are core features and remain available. Only platform administrators can change this agreement.</p>
    {error && <p className="error" role="alert">{error}</p>}{notice && <p role="status">{notice}</p>}
    {!configuration ? <p>Loading module settings...</p> : <fieldset disabled={busy} style={{border:0,padding:0}}>
      <div className="actions" style={{marginBottom:16}}><button type="button" className="btn ghost small" onClick={() => {setEnabled(configuration.modules.map(m => m.key));setNotice("");}}>Select all</button><button type="button" className="btn ghost small" onClick={() => {setEnabled([]);setNotice("");}}>Core features only</button></div>
      <div className="form-grid">{configuration.modules.map(module => <label key={module.key} className="card card-pad" style={{display:"flex",alignItems:"flex-start",gap:12,cursor:"pointer"}}><input type="checkbox" checked={enabled.includes(module.key)} onChange={e => toggle(module,e.target.checked)} /><span><strong>{module.label}</strong><small className="muted" style={{display:"block",marginTop:6}}>{module.description}{module.requires?.length ? " Requires Payroll." : ""}</small></span></label>)}</div>
      <div className="actions" style={{marginTop:20}}><button type="button" className="btn" onClick={() => void save()}>{busy ? "Saving..." : "Save module access"}</button><span className="muted">{enabled.length} of {configuration.modules.length} modules enabled</span></div>
    </fieldset>}
  </Card>;
}
