import PasswordInput from "../components/PasswordInput";
import { FormEvent, useState } from "react";
import { Link } from "react-router-dom";
import { adminSession, adminToken, api, tenantSession, tenantToken } from "../api";
import AuthLayout from "./AuthLayout";

export default function PasswordRecovery({reset = false, platform = false}: {reset?: boolean; platform?: boolean}) {
  // The fragment is never sent to the server in a URL or access log.
  const [token] = useState(() => new URLSearchParams(window.location.hash.slice(1)).get("token") ?? "");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirmation, setConfirmation] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (busy) return;
    setError("");
    if (reset && password !== confirmation) {setError("The passwords do not match.");return;}
    setBusy(true);
    try {
      const result = await api<{message:string}>(`/auth/password-reset/${reset ? "confirm" : "request"}`, {
        method:"POST", body:JSON.stringify({...(reset ? {token, new_password:password} : {email}), account_type:platform ? "platform" : "tenant"}),
      });
      if (reset) {
        if(platform){adminToken.clear();adminSession.clear();}else{tenantToken.clear();tenantSession.clear();}
        setPassword("");setConfirmation("");
        window.history.replaceState(null, "", window.location.pathname);
      }
      setMessage(result.message);
    } catch (err) {setError((err as Error).message);} finally {setBusy(false);}
  }

  return <AuthLayout><div className="panel">
    <h2>{reset ? "Choose a new password" : "Forgot password?"}</h2>
    <p className="lede">{reset ? `Set a new password for your ${platform ? "platform administrator" : "company"} account.` : "Enter the email you use to sign in. We will send a password reset link to that address."}</p>
    {message ? <div role="status"><p>{message}</p>{!reset && <><p className="muted">The link expires in 30 minutes. If it does not arrive, check spam or try again after one minute.</p><button className="btn ghost" type="button" onClick={() => {setMessage("");setError("");}}>Send another link</button></>}</div>
      : reset && !token ? <p className="error" role="alert">This reset link is missing or invalid. Request a new link below.</p>
      : <form onSubmit={submit}>
        {reset ? <>
          <label>New password<PasswordInput required  minLength={8} maxLength={72} autoComplete="new-password" value={password} onChange={event => setPassword(event.target.value)} disabled={busy} /></label>
          <label>Confirm new password<PasswordInput required  minLength={8} maxLength={72} autoComplete="new-password" value={confirmation} onChange={event => setConfirmation(event.target.value)} disabled={busy} /></label>
          <p className="muted">Use at least 8 characters. Existing sessions will be signed out after you reset your password.</p>
        </> : <label>Login email<input required type="email" autoComplete="email" value={email} onChange={event => setEmail(event.target.value)} disabled={busy} /></label>}
        {error && <p className="error" role="alert">{error}</p>}
        <button className="btn" type="submit" disabled={busy}>{busy ? "Please wait..." : reset ? "Reset password" : "Send reset link"}</button>
      </form>}
    <p><Link className="quiet-link" to={platform ? "/admin/login" : "/"}>Back to sign in</Link></p>
    {reset && !message && <p><Link className="quiet-link" to={platform ? "/admin/forgot-password" : "/forgot-password"}>Request a new reset link</Link></p>}
  </div></AuthLayout>;
}
