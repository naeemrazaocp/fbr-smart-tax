import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";

type Role = "owner" | "admin" | "accountant" | "staff" | "viewer";
type Tenant = { id: string; name: string; slug: string; legal_name?: string; tax_registration_number?: string; status: string };
type Membership = { id: number; tenant: Tenant; role: Role; is_active: boolean; created_at: string };
type Member = { id: number; email: string; username: string; role: Role; is_active: boolean; created_at: string };
type Invitation = { id: number; email: string; role: Role; created_at: string; expires_at: string; accepted_at: string | null; revoked_at: string | null };
type Tokens = { access: string; refresh: string };

const API_BASE = (import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8000/api/v1").replace(/\/$/, "");
const roleLabels: Record<Role, string> = {
  owner: "Owner", admin: "Administrator", accountant: "Accountant", staff: "Staff", viewer: "Viewer",
};

type StoredTokens = { access: string; refresh: string };

function readStoredTokens(): StoredTokens | null {
  try {
    const raw = sessionStorage.getItem("fbr-smart-tax-tokens");
    return raw ? JSON.parse(raw) as StoredTokens : null;
  } catch {
    sessionStorage.removeItem("fbr-smart-tax-tokens");
    return null;
  }
}

async function refreshAccessToken(): Promise<string | null> {
  const stored = readStoredTokens();
  if (!stored?.refresh) return null;
  const response = await fetch(`${API_BASE}/auth/token/refresh/`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ refresh: stored.refresh }),
  });
  if (!response.ok) {
    sessionStorage.removeItem("fbr-smart-tax-tokens");
    window.dispatchEvent(new Event("fbr-auth-expired"));
    return null;
  }
  const result = await response.json() as { access: string; refresh?: string };
  const updated = { access: result.access, refresh: result.refresh || stored.refresh };
  sessionStorage.setItem("fbr-smart-tax-tokens", JSON.stringify(updated));
  return updated.access;
}

async function api<T>(path: string, token?: string, options: RequestInit = {}): Promise<T> {
  const send = async (access?: string) => {
    const headers = new Headers(options.headers);
    headers.set("Content-Type", "application/json");
    if (access) headers.set("Authorization", `Bearer ${access}`);
    return fetch(`${API_BASE}${path}`, { ...options, headers });
  };
  const storedAccess = readStoredTokens()?.access;
  let response = await send(storedAccess || token);
  if (response.status === 401 && (token || storedAccess) && !path.includes("/auth/token/refresh/")) {
    const refreshed = await refreshAccessToken();
    if (refreshed) response = await send(refreshed);
  }
  const raw = await response.text();
  let data: unknown = null;
  try { data = raw ? JSON.parse(raw) : null; } catch { data = raw; }
  if (!response.ok) {
    const detail = typeof data === "object" && data !== null
      ? ("detail" in data ? String((data as { detail: unknown }).detail) : JSON.stringify(data))
      : String(data || response.statusText);
    throw new Error(detail || `Request failed (${response.status})`);
  }
  return data as T;
}

function App() {
  const [tokens, setTokens] = useState<Tokens | null>(() => {
    return readStoredTokens();
  });
  const [memberships, setMemberships] = useState<Membership[]>([]);
  const [selectedId, setSelectedId] = useState("");
  const [members, setMembers] = useState<Member[]>([]);
  const [invitations, setInvitations] = useState<Invitation[]>([]);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [username, setUsername] = useState("");
  const [phone, setPhone] = useState("");
  const [isRegister, setIsRegister] = useState(false);
  const [tenantName, setTenantName] = useState("");
  const [tenantSlug, setTenantSlug] = useState("");
  const [legalName, setLegalName] = useState("");
  const [taxNumber, setTaxNumber] = useState("");
  const [inviteEmail, setInviteEmail] = useState("");
  const [inviteRole, setInviteRole] = useState<Role>("staff");
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [inviteToken, setInviteToken] = useState(() => new URLSearchParams(window.location.search).get("token") || "");

  const selected = useMemo(() => memberships.find((m) => m.tenant.id === selectedId) || memberships[0], [memberships, selectedId]);
  const canManage = selected?.role === "owner" || selected?.role === "admin";
  const isOwner = selected?.role === "owner";

  const reportError = (e: unknown) => {
    setError(e instanceof Error ? e.message : "An unexpected error occurred.");
    setNotice("");
  };

  const loadTenants = useCallback(async (access: string) => {
    const data = await api<Membership[]>("/tenants/", access);
    setMemberships(data);
    setSelectedId((current) => data.some((m) => m.tenant.id === current) ? current : data[0]?.tenant.id || "");
  }, []);

  const loadWorkspace = useCallback(async (access: string, tenantId: string) => {
    if (!tenantId) { setMembers([]); setInvitations([]); return; }
    const [memberData, invitationData] = await Promise.all([
      api<Member[]>(`/tenants/${tenantId}/members/`, access),
      api<Invitation[]>(`/tenants/${tenantId}/invitations/`, access),
    ]);
    setMembers(memberData);
    setInvitations(invitationData);
  }, []);

  useEffect(() => {
    if (!tokens) {
      setMemberships([]);
      return;
    }
    loadTenants(tokens.access).catch((e) => {
      reportError(e);
      if (String(e).includes("401")) logout();
    });
  }, [tokens, loadTenants]);

  useEffect(() => {
    const handleExpiredSession = () => logout();
    window.addEventListener("fbr-auth-expired", handleExpiredSession);
    return () => window.removeEventListener("fbr-auth-expired", handleExpiredSession);
  }, []);

  useEffect(() => {
    if (tokens && selected?.tenant.id && (selected.role === "owner" || selected.role === "admin")) {
      loadWorkspace(tokens.access, selected.tenant.id).catch(reportError);
    } else {
      setMembers([]);
      setInvitations([]);
    }
  }, [tokens, selected?.tenant.id, selected?.role, loadWorkspace]);

  function logout() {
    sessionStorage.removeItem("fbr-smart-tax-tokens");
    setTokens(null);
    setMemberships([]);
    setMembers([]);
    setInvitations([]);
    setSelectedId("");
  }

  async function handleAuth(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true); setError(""); setNotice("");
    try {
      if (isRegister) {
        await api("/auth/register/", undefined, {
          method: "POST",
          body: JSON.stringify({ username, email, phone_number: phone, password }),
        });
      }
      const result = await api<Tokens>("/auth/token/", undefined, {
        method: "POST", body: JSON.stringify({ email, password }),
      });
      sessionStorage.setItem("fbr-smart-tax-tokens", JSON.stringify(result));
      setTokens(result);
      setNotice(isRegister ? "Account created. You are now signed in." : "Welcome back.");
      setPassword("");
    } catch (e) { reportError(e); }
    finally { setBusy(false); }
  }

  async function createTenant(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!tokens) return;
    setBusy(true); setError(""); setNotice("");
    try {
      await api<Tenant>("/tenants/register/", tokens.access, {
        method: "POST",
        body: JSON.stringify({ name: tenantName, slug: tenantSlug, legal_name: legalName, tax_registration_number: taxNumber }),
      });
      await loadTenants(tokens.access);
      setTenantName(""); setTenantSlug(""); setLegalName(""); setTaxNumber("");
      setNotice("Business workspace created.");
    } catch (e) { reportError(e); }
    finally { setBusy(false); }
  }

  async function sendInvitation(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!tokens || !selected) return;
    setBusy(true); setError(""); setNotice("");
    try {
      await api(`/tenants/${selected.tenant.id}/invitations/`, tokens.access, {
        method: "POST", body: JSON.stringify({ email: inviteEmail, role: inviteRole }),
      });
      setInviteEmail("");
      await loadWorkspace(tokens.access, selected.tenant.id);
      setNotice("Invitation email sent.");
    } catch (e) { reportError(e); }
    finally { setBusy(false); }
  }

  async function updateMember(member: Member, changes: Partial<Pick<Member, "role" | "is_active">>) {
    if (!tokens || !selected) return;
    setError(""); setNotice("");
    try {
      await api(`/tenants/${selected.tenant.id}/members/${member.id}/`, tokens.access, {
        method: "PATCH", body: JSON.stringify(changes),
      });
      await loadWorkspace(tokens.access, selected.tenant.id);
      setNotice("Member updated.");
    } catch (e) { reportError(e); }
  }

  async function acceptInvitation(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!tokens) { setError("Please sign in using the email address that received this invitation."); return; }
    setBusy(true); setError(""); setNotice("");
    try {
      await api("/tenants/invitations/accept/", tokens.access, {
        method: "POST", body: JSON.stringify({ token: inviteToken }),
      });
      window.history.replaceState({}, "", window.location.pathname);
      setInviteToken("");
      await loadTenants(tokens.access);
      setNotice("Invitation accepted. The business workspace is now available.");
    } catch (e) { reportError(e); }
    finally { setBusy(false); }
  }

  return (
    <main className="app-shell">
      <header className="topbar">
        <a className="brand" href="#"><span className="brand-mark">ST</span><span>FBR Smart Tax<small>by OraSoft Technologies</small></span></a>
        {tokens && <button className="button button-ghost" onClick={logout}>Sign out</button>}
      </header>

      <section className="hero">
        <div><p className="eyebrow">BUSINESS MANAGEMENT PLATFORM</p><h1>One workspace.<br /><span>Clear control.</span></h1><p className="hero-copy">Manage your business team, access roles and invitations from one secure dashboard.</p></div>
        <div className="hero-art" aria-hidden="true"><div className="orb orb-one" /><div className="orb orb-two" /><div className="art-card"><span>WORKSPACE</span><strong>ERP</strong><small>ACCOUNTING · TAX · TEAM</small></div></div>
      </section>

      {error && <div className="alert alert-error" role="alert">{error}</div>}
      {notice && <div className="alert alert-success" role="status">{notice}</div>}

      {!tokens ? (
        <section className="panel auth-panel">
          <div className="panel-heading"><div><p className="eyebrow">GET STARTED</p><h2>{isRegister ? "Create your account" : "Sign in to your account"}</h2></div><span className="step-chip">SECURE ACCESS</span></div>
          <form onSubmit={handleAuth} className="form-grid">
            {isRegister && <label>Username<input required value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="username" /></label>}
            <label>Email address<input required type="email" value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" /></label>
            {isRegister && <label>Phone number<input value={phone} onChange={(e) => setPhone(e.target.value)} placeholder="+92..." /></label>}
            <label>Password<input required type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete={isRegister ? "new-password" : "current-password"} /></label>
            <button className="button button-primary full-width" disabled={busy}>{busy ? "Please wait…" : isRegister ? "Create account" : "Sign in"}</button>
          </form>
          <p className="switch-auth">{isRegister ? "Already registered?" : "New to FBR Smart Tax?"} <button className="text-button" onClick={() => setIsRegister(!isRegister)}>{isRegister ? "Sign in" : "Create an account"}</button></p>
          {inviteToken && <p className="hint">An invitation link was detected. Sign in with the invited email, then accept it below.</p>}
        </section>
      ) : (
        <div className="dashboard">
          {inviteToken && <section className="panel invite-accept"><div className="panel-heading"><div><p className="eyebrow">TEAM INVITATION</p><h2>Accept your invitation</h2></div></div><form onSubmit={acceptInvitation} className="inline-form"><input aria-label="Invitation token" value={inviteToken} onChange={(e) => setInviteToken(e.target.value)} required /><button className="button button-primary" disabled={busy}>Accept invitation</button></form><p className="muted">Make sure you are signed in with the email address that received the invitation.</p></section>}

          <section className="workspace-head">
            <div><p className="eyebrow">YOUR ORGANIZATION</p><h2>Workspace dashboard</h2></div>
            <span className="status-pill"><i /> Connected</span>
          </section>

          <section className="panel workspace-panel">
            <div className="panel-heading"><div><p className="eyebrow">ACTIVE WORKSPACE</p><h2>{selected?.tenant.name || "No workspace selected"}</h2></div>{selected && <span className="role-chip">{roleLabels[selected.role]}</span>}</div>
            {memberships.length > 0 ? <label className="workspace-select">Switch workspace<select value={selected?.tenant.id || ""} onChange={(e) => setSelectedId(e.target.value)}>{memberships.map((m) => <option key={m.tenant.id} value={m.tenant.id}>{m.tenant.name} · {roleLabels[m.role]}</option>)}</select></label> : <p className="muted">You do not belong to a workspace yet. Create one below or accept an invitation.</p>}
          </section>

          {selected && <>
            <section className="stats-grid">
              <article className="stat-card"><span>TEAM MEMBERS</span><strong>{members.length}</strong><small>Including inactive memberships</small></article>
              <article className="stat-card"><span>INVITATIONS</span><strong>{invitations.filter((i) => !i.accepted_at && !i.revoked_at && new Date(i.expires_at) > new Date()).length}</strong><small>Pending invitations</small></article>
              <article className="stat-card"><span>YOUR ACCESS</span><strong>{roleLabels[selected.role]}</strong><small>Workspace permission level</small></article>
            </section>

            {canManage && <section className="panel"><div className="panel-heading"><div><p className="eyebrow">ACCESS CONTROL</p><h2>Invite a team member</h2></div></div><form onSubmit={sendInvitation} className="invite-form"><label>Email address<input required type="email" value={inviteEmail} onChange={(e) => setInviteEmail(e.target.value)} placeholder="colleague@company.com" /></label><label>Role<select value={inviteRole} onChange={(e) => setInviteRole(e.target.value as Role)}><option value="staff">Staff</option><option value="accountant">Accountant</option><option value="viewer">Viewer</option>{isOwner && <option value="admin">Administrator</option>}</select></label><button className="button button-primary" disabled={busy}>Send invitation</button></form><p className="muted">Invitations expire after seven days. Administrator access can only be granted by the workspace owner.</p></section>}

            <section className="panel"><div className="panel-heading"><div><p className="eyebrow">PEOPLE & PERMISSIONS</p><h2>Team members</h2></div><span className="count-chip">{members.length} total</span></div>
              {members.length ? <div className="table-wrap"><table><thead><tr><th>Member</th><th>Role</th><th>Status</th>{canManage && <th>Manage</th>}</tr></thead><tbody>{members.map((m) => <tr key={m.id}><td><strong>{m.username}</strong><small>{m.email}</small></td><td>{roleLabels[m.role]}</td><td><span className={m.is_active ? "member-status active" : "member-status inactive"}>{m.is_active ? "Active" : "Inactive"}</span></td>{canManage && <td>{m.role !== "owner" && <div className="row-actions"><select aria-label={`Role for ${m.email}`} value={m.role} disabled={!isOwner && m.role === "admin"} onChange={(e) => updateMember(m, { role: e.target.value as Role })}><option value="admin" disabled={!isOwner}>Administrator</option><option value="accountant">Accountant</option><option value="staff">Staff</option><option value="viewer">Viewer</option></select><button className="button button-small button-ghost" onClick={() => updateMember(m, { is_active: !m.is_active })}>{m.is_active ? "Deactivate" : "Activate"}</button></div>}</td>}</tr>)}</tbody></table></div> : <p className="empty-state">No team members found in this workspace.</p>}
            </section>

            {canManage && <section className="panel"><div className="panel-heading"><div><p className="eyebrow">PENDING & HISTORY</p><h2>Invitations</h2></div><span className="count-chip">{invitations.length} records</span></div>{invitations.length ? <div className="table-wrap"><table><thead><tr><th>Email</th><th>Role</th><th>Sent</th><th>Expires</th><th>Status</th></tr></thead><tbody>{invitations.map((i) => { const state = i.accepted_at ? "Accepted" : i.revoked_at ? "Revoked" : new Date(i.expires_at) < new Date() ? "Expired" : "Pending"; return <tr key={i.id}><td>{i.email}</td><td>{roleLabels[i.role]}</td><td>{new Date(i.created_at).toLocaleDateString()}</td><td>{new Date(i.expires_at).toLocaleDateString()}</td><td><span className={`member-status ${state.toLowerCase()}`}>{state}</span></td></tr>; })}</tbody></table></div> : <p className="empty-state">No invitations have been sent yet.</p>}</section>}
          </>}

          <section className="panel create-workspace"><div className="panel-heading"><div><p className="eyebrow">NEW BUSINESS</p><h2>Create a workspace</h2></div></div><form onSubmit={createTenant} className="form-grid two-columns"><label>Business / workspace name<input required value={tenantName} onChange={(e) => setTenantName(e.target.value)} placeholder="Example: ABC Traders" /></label><label>Workspace slug<input required value={tenantSlug} onChange={(e) => setTenantSlug(e.target.value.toLowerCase().replace(/[^a-z0-9-]/g, "-"))} placeholder="abc-traders" /></label><label>Legal name<input value={legalName} onChange={(e) => setLegalName(e.target.value)} /></label><label>NTN / Tax registration number<input value={taxNumber} onChange={(e) => setTaxNumber(e.target.value)} /></label><button className="button button-primary" disabled={busy}>Create workspace</button></form></section>
        </div>
      )}
      <footer>© {new Date().getFullYear()} OraSoft Technologies <span>FBR Smart Tax ERP · Team Management</span></footer>
    </main>
  );
}

export default App;
