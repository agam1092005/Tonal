import { FormEvent, useCallback, useEffect, useMemo, useState } from "react";
import {
  Check,
  GitBranch,
  LayoutDashboard,
  LogOut,
  Minus,
  PhoneCall,
  RefreshCw,
  ShieldAlert,
  Users,
} from "lucide-react";
import { API_BASE, apiFetch, clearToken, getToken, loginAdmin } from "./api";
import { AdminUser, AuditLog, CallRecord, OverviewData, RBACMatrix, Role } from "./types";

type Tab = "overview" | "calls" | "guardrails" | "rbac" | "deployments";

const ROLE_BADGE: Record<Role, string> = {
  owner: "badge-accent",
  admin: "badge-ok",
  reviewer: "badge-warn",
  operator: "badge-neutral",
  viewer: "badge-neutral",
};

function shortId(id: string) {
  return `${id.slice(0, 8)}-${id.slice(-4)}`;
}

function fmtTime(iso: string) {
  return new Date(iso).toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export default function App() {
  const [token, setTokenState] = useState<string | null>(() => getToken());
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [authError, setAuthError] = useState<string | null>(null);
  const [authBusy, setAuthBusy] = useState(false);

  const [tab, setTab] = useState<Tab>("overview");
  const [search, setSearch] = useState("");
  const [logFilter, setLogFilter] = useState<"all" | "hold" | "sanitize" | "rephrase">("all");

  const [overview, setOverview] = useState<OverviewData | null>(null);
  const [calls, setCalls] = useState<CallRecord[]>([]);
  const [logs, setLogs] = useState<AuditLog[]>([]);
  const [users, setUsers] = useState<AdminUser[]>([]);
  const [rbac, setRbac] = useState<RBACMatrix | null>(null);
  const [loading, setLoading] = useState(false);
  const [apiError, setApiError] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    setLoading(true);
    setApiError(null);
    try {
      const [ovRes, callsRes, logsRes, rbacRes] = await Promise.all([
        apiFetch<OverviewData>("/api/admin/overview/"),
        apiFetch<{ calls: CallRecord[] }>("/api/admin/calls/"),
        apiFetch<{ logs: AuditLog[] }>("/api/admin/audit-logs/"),
        apiFetch<RBACMatrix>("/api/admin/rbac/matrix/"),
      ]);
      setOverview(ovRes);
      setCalls(callsRes.calls);
      setLogs(logsRes.logs);
      setRbac(rbacRes);

      try {
        const usersRes = await apiFetch<{ users: AdminUser[] }>("/api/admin/users/");
        setUsers(usersRes.users);
      } catch {
        setUsers([]);
      }
    } catch (err) {
      if (err instanceof Error && err.message === "UNAUTHORIZED") {
        setTokenState(null);
        setAuthError("Session expired. Please sign in again.");
      } else {
        setApiError(err instanceof Error ? err.message : "Failed to load live data");
      }
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (token) {
      loadAll();
    }
  }, [token, loadAll]);

  const handleLogin = async (e: FormEvent) => {
    e.preventDefault();
    setAuthBusy(true);
    setAuthError(null);
    try {
      const access = await loginAdmin(email.trim(), password);
      setTokenState(access);
      setPassword("");
    } catch (err) {
      setAuthError(err instanceof Error ? err.message : "Sign in failed");
    } finally {
      setAuthBusy(false);
    }
  };

  const handleLogout = () => {
    clearToken();
    setTokenState(null);
    setOverview(null);
    setCalls([]);
    setLogs([]);
    setUsers([]);
    setRbac(null);
  };

  const handleRoleChange = async (userId: number, role: Role) => {
    setApiError(null);
    try {
      const updated = await apiFetch<AdminUser>(`/api/admin/users/${userId}/role/`, {
        method: "PATCH",
        body: JSON.stringify({ role }),
      });
      setUsers((prev) => prev.map((u) => (u.id === userId ? { ...u, role: updated.role } : u)));
    } catch (err) {
      setApiError(err instanceof Error ? err.message : "Could not update role");
    }
  };

  const handleToggleActive = async (userId: number, currentActive: boolean) => {
    setApiError(null);
    try {
      const updated = await apiFetch<AdminUser>(`/api/admin/users/${userId}/role/`, {
        method: "PATCH",
        body: JSON.stringify({ is_active: !currentActive }),
      });
      setUsers((prev) =>
        prev.map((u) => (u.id === userId ? { ...u, is_active: updated.is_active } : u))
      );
    } catch (err) {
      setApiError(err instanceof Error ? err.message : "Could not update account status");
    }
  };

  const handleHoldDecision = async (id: number, approved: boolean) => {
    setApiError(null);
    try {
      await apiFetch(`/api/admin/guardrails/approve/${id}/`, {
        method: "POST",
        body: JSON.stringify({ approved }),
      });
      setLogs((prev) => prev.map((l) => (l.id === id ? { ...l, user_approved: approved } : l)));
      loadAll();
    } catch (err) {
      setApiError(err instanceof Error ? err.message : "Could not save guardrail decision");
    }
  };

  const pendingHolds = useMemo(
    () => logs.filter((l) => l.action_type === "hold" && !l.user_approved).length,
    [logs]
  );

  const filteredCalls = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return calls;
    return calls.filter(
      (c) =>
        c.id.toLowerCase().includes(q) ||
        c.user_email.toLowerCase().includes(q) ||
        `${c.source_language}-${c.target_language}`.includes(q)
    );
  }, [calls, search]);

  const filteredLogs = useMemo(
    () => logs.filter((l) => (logFilter === "all" ? true : l.action_type === logFilter)),
    [logs, logFilter]
  );

  const liveSlot = overview?.health.deployment_color === "green" ? "green" : "blue";

  if (!token) {
    return (
      <div className="login-page">
        <div className="login-card">
          <div className="brand" style={{ padding: 0 }}>
            <div className="brand-mark">T</div>
            <span className="brand-title">Tonal AI Console</span>
          </div>
          <p className="page-desc">
            Sign in with an owner, admin, reviewer, or viewer account to load live data from{" "}
            <span className="mono">{API_BASE}</span>.
          </p>
          {authError && <div className="alert-error">{authError}</div>}
          <form className="login-form" onSubmit={handleLogin}>
            <label className="field">
              Email
              <input
                className="input"
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="admin@tonal.ai"
              />
            </label>
            <label className="field">
              Password
              <input
                className="input"
                type="password"
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
              />
            </label>
            <button className="btn btn-primary" type="submit" disabled={authBusy}>
              {authBusy ? "Signing in..." : "Sign in"}
            </button>
          </form>
        </div>
      </div>
    );
  }

  const navMeta: Record<Tab, { title: string; desc: string }> = {
    overview: {
      title: "Overview",
      desc: "Live database KPIs, recent calls, and Blue-Green deployment status.",
    },
    calls: {
      title: "Calls",
      desc: "Searchable call sessions with transcript turns and note sync state.",
    },
    guardrails: {
      title: "Guardrails",
      desc: "PII-masked audit queue for sensitive holds, sanitizations, and rephrases.",
    },
    rbac: {
      title: "Users and access",
      desc: "Manage team roles and inspect the permission matrix synced from core/rbac.py.",
    },
    deployments: {
      title: "Deployments",
      desc: "Zero-downtime Docker Blue-Green slots gated by database and Redis health.",
    },
  };

  return (
    <div className="shell">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-mark">T</div>
          <span className="brand-title">Tonal AI</span>
        </div>

        <nav className="nav-section" aria-label="Platform">
          <div className="nav-heading">Platform</div>
          <button
            className={`nav-btn ${tab === "overview" ? "is-active" : ""}`}
            onClick={() => setTab("overview")}
          >
            <LayoutDashboard size={15} /> Overview
          </button>
          <button
            className={`nav-btn ${tab === "calls" ? "is-active" : ""}`}
            onClick={() => setTab("calls")}
          >
            <PhoneCall size={15} /> Calls
          </button>
          <button
            className={`nav-btn ${tab === "guardrails" ? "is-active" : ""}`}
            onClick={() => setTab("guardrails")}
          >
            <ShieldAlert size={15} /> Guardrails
            {pendingHolds > 0 && <span className="nav-count">{pendingHolds}</span>}
          </button>
        </nav>

        <nav className="nav-section" aria-label="Governance">
          <div className="nav-heading">Governance</div>
          <button
            className={`nav-btn ${tab === "rbac" ? "is-active" : ""}`}
            onClick={() => setTab("rbac")}
          >
            <Users size={15} /> Users and access
          </button>
          <button
            className={`nav-btn ${tab === "deployments" ? "is-active" : ""}`}
            onClick={() => setTab("deployments")}
          >
            <GitBranch size={15} /> Deployments
          </button>
        </nav>

        <div className="sidebar-foot">
          <div className="foot-row">
            <span>Active slot</span>
            <span className="badge badge-ok mono">prod-{liveSlot}</span>
          </div>
          <div className="foot-row">
            <span>Signed in as</span>
            <span className={`badge ${overview ? ROLE_BADGE[overview.user_role] : "badge-neutral"}`}>
              {overview?.user_role || "loading"}
            </span>
          </div>
          <button className="btn" onClick={handleLogout}>
            <LogOut size={13} /> Sign out
          </button>
        </div>
      </aside>

      <div className="workspace">
        <header className="topbar">
          <div className="topbar-title">{navMeta[tab].title}</div>
          <div className="topbar-meta">
            <span className={`badge ${overview?.health.db === "connected" ? "badge-ok" : "badge-danger"}`}>
              {overview?.health.db === "connected" ? "Database connected" : "Checking database"}
            </span>
            <button className="btn" onClick={loadAll} disabled={loading}>
              <RefreshCw size={13} /> {loading ? "Refreshing" : "Refresh"}
            </button>
          </div>
        </header>

        <main className="container">
          <div className="page-intro">
            <div>
              <h1 className="page-heading">{navMeta[tab].title}</h1>
              <p className="page-desc">{navMeta[tab].desc}</p>
            </div>
            {tab === "calls" && (
              <input
                className="input"
                type="search"
                placeholder="Search by ID, email, or pair"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                aria-label="Search calls"
              />
            )}
          </div>

          {apiError && <div className="alert-error">{apiError}</div>}

          {tab === "overview" && (
            <>
              <section className="metrics-strip" aria-label="Key metrics">
                <div className="metric-cell">
                  <div className="metric-label">Active calls</div>
                  <div className="metric-value">{overview?.kpis.active_calls ?? 0}</div>
                  <div className="metric-note">{overview?.kpis.completed_calls ?? 0} completed</div>
                </div>
                <div className="metric-cell">
                  <div className="metric-label">Pending holds</div>
                  <div className={`metric-value ${(overview?.kpis.pending_holds ?? 0) > 0 ? "is-warn" : ""}`}>
                    {overview?.kpis.pending_holds ?? 0}
                  </div>
                  <div className="metric-note">{overview?.kpis.total_holds ?? 0} total recorded</div>
                </div>
                <div className="metric-cell">
                  <div className="metric-label">Translated turns</div>
                  <div className="metric-value">
                    {(overview?.kpis.total_turns ?? 0).toLocaleString()}
                  </div>
                  <div className="metric-note">{overview?.kpis.sanitizations ?? 0} sanitized</div>
                </div>
                <div className="metric-cell">
                  <div className="metric-label">Synced notes</div>
                  <div className="metric-value">{overview?.kpis.synced_notes ?? 0}</div>
                  <div className="metric-note">{overview?.kpis.approved_notes ?? 0} approved</div>
                </div>
                <div className="metric-cell">
                  <div className="metric-label">Estimated spend</div>
                  <div className="metric-value">
                    ${(overview?.kpis.estimated_cost_usd ?? 0).toFixed(4)}
                  </div>
                  <div className="metric-note">{overview?.kpis.total_users ?? 0} registered users</div>
                </div>
              </section>

              <div className="split-grid">
                <section className="panel">
                  <div className="panel-head">
                    <div>
                      <h2 className="panel-title">Recent calls</h2>
                      <p className="panel-sub">Latest sessions from PostgreSQL</p>
                    </div>
                    <button className="btn" onClick={() => setTab("calls")}>
                      View all
                    </button>
                  </div>
                  {calls.length === 0 ? (
                    <div className="empty-state">No calls recorded yet. Start a call from the Chrome extension.</div>
                  ) : (
                    <div className="table-scroll">
                      <table>
                        <thead>
                          <tr>
                            <th>Call ID</th>
                            <th>Operator</th>
                            <th>Pair</th>
                            <th>Status</th>
                            <th>Note</th>
                          </tr>
                        </thead>
                        <tbody>
                          {calls.slice(0, 8).map((c) => (
                            <tr key={c.id}>
                              <td className="mono">{shortId(c.id)}</td>
                              <td>{c.user_email}</td>
                              <td className="mono">
                                {c.source_language} to {c.target_language}
                              </td>
                              <td>
                                <span
                                  className={`badge ${c.status === "active" ? "badge-ok" : "badge-neutral"}`}
                                >
                                  {c.status}
                                </span>
                              </td>
                              <td>
                                <span
                                  className={`badge ${
                                    c.note_status === "approved"
                                      ? "badge-accent"
                                      : c.note_status === "pending"
                                      ? "badge-warn"
                                      : "badge-neutral"
                                  }`}
                                >
                                  {c.note_status}
                                </span>
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </section>

                <section className="panel">
                  <div className="panel-head">
                    <div>
                      <h2 className="panel-title">Blue-Green slots</h2>
                      <p className="panel-sub">Traffic routing behind Nginx</p>
                    </div>
                    <button className="btn" onClick={() => setTab("deployments")}>
                      Details
                    </button>
                  </div>
                  <div className="slot-list">
                    {(["green", "blue"] as const).map((slot) => {
                      const active = liveSlot === slot;
                      return (
                        <div key={slot} className={`slot-row ${active ? "is-live" : ""}`}>
                          <div className="slot-top">
                            <span className="mono">backend-{slot}</span>
                            <span className={`badge ${active ? "badge-ok" : "badge-neutral"}`}>
                              {active ? "Active" : "Standby"}
                            </span>
                          </div>
                          <div className="slot-meta">
                            {active
                              ? "Serving live HTTP and WebSocket traffic."
                              : "Warm rollback target ready on cutover."}
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </section>
              </div>
            </>
          )}

          {tab === "calls" && (
            <section className="panel">
              {filteredCalls.length === 0 ? (
                <div className="empty-state">No matching calls found in the database.</div>
              ) : (
                <div className="table-scroll">
                  <table>
                    <thead>
                      <tr>
                        <th>Call ID</th>
                        <th>Operator</th>
                        <th>Pair</th>
                        <th>Turns</th>
                        <th>Holds</th>
                        <th>Status</th>
                        <th>Note</th>
                        <th>Started</th>
                      </tr>
                    </thead>
                    <tbody>
                      {filteredCalls.map((c) => (
                        <tr key={c.id}>
                          <td className="mono">{shortId(c.id)}</td>
                          <td>{c.user_email}</td>
                          <td className="mono">
                            {c.source_language} to {c.target_language}
                          </td>
                          <td className="num">{c.turn_count}</td>
                          <td className="num">{c.hold_count}</td>
                          <td>
                            <span
                              className={`badge ${c.status === "active" ? "badge-ok" : "badge-neutral"}`}
                            >
                              {c.status}
                            </span>
                          </td>
                          <td>
                            <span
                              className={`badge ${
                                c.notion_page_id
                                  ? "badge-accent"
                                  : c.note_status === "pending"
                                  ? "badge-warn"
                                  : "badge-neutral"
                              }`}
                            >
                              {c.notion_page_id ? "synced" : c.note_status}
                            </span>
                          </td>
                          <td className="text-muted">{fmtTime(c.start_time)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </section>
          )}

          {tab === "guardrails" && (
            <section className="panel">
              <div className="panel-head">
                <div>
                  <h2 className="panel-title">Audit queue</h2>
                  <p className="panel-sub">All payloads are PII-masked before review or sync</p>
                </div>
                <div className="filter-bar" role="group" aria-label="Filter guardrail actions">
                  {(["all", "hold", "sanitize", "rephrase"] as const).map((f) => (
                    <button
                      key={f}
                      className={`filter-btn ${logFilter === f ? "is-active" : ""}`}
                      onClick={() => setLogFilter(f)}
                    >
                      {f.charAt(0).toUpperCase() + f.slice(1)}
                    </button>
                  ))}
                </div>
              </div>
              {filteredLogs.length === 0 ? (
                <div className="empty-state">No guardrail actions logged yet.</div>
              ) : (
                <div className="table-scroll">
                  <table>
                    <thead>
                      <tr>
                        <th>Action</th>
                        <th>Reason</th>
                        <th>Operator</th>
                        <th>Masked output</th>
                        <th>State</th>
                        <th>Review</th>
                      </tr>
                    </thead>
                    <tbody>
                      {filteredLogs.map((l) => (
                        <tr key={l.id}>
                          <td>
                            <span
                              className={`badge ${
                                l.action_type === "hold"
                                  ? "badge-warn"
                                  : l.action_type === "sanitize"
                                  ? "badge-danger"
                                  : "badge-accent"
                              }`}
                            >
                              {l.action_type}
                            </span>
                          </td>
                          <td className="mono">{l.reason}</td>
                          <td>{l.user_email}</td>
                          <td className="text-muted">{l.result_masked}</td>
                          <td>
                            <span
                              className={`badge ${l.user_approved ? "badge-ok" : "badge-warn"}`}
                            >
                              {l.user_approved ? "Approved" : "Pending"}
                            </span>
                          </td>
                          <td>
                            <div className="action-group">
                              <button
                                className="btn btn-ok"
                                onClick={() => handleHoldDecision(l.id, true)}
                              >
                                Approve
                              </button>
                              <button
                                className="btn btn-danger"
                                onClick={() => handleHoldDecision(l.id, false)}
                              >
                                Block
                              </button>
                            </div>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </section>
          )}

          {tab === "rbac" && (
            <>
              <section className="panel">
                <div className="panel-head">
                  <div>
                    <h2 className="panel-title">User directory</h2>
                    <p className="panel-sub">Assign roles and manage account status</p>
                  </div>
                  <span className="badge badge-neutral num">{users.length} users</span>
                </div>
                {users.length === 0 ? (
                  <div className="empty-state">No users visible for your current role.</div>
                ) : (
                  <div className="table-scroll">
                    <table>
                      <thead>
                        <tr>
                          <th>Email</th>
                          <th>Role</th>
                          <th>Voice sample</th>
                          <th>Calls</th>
                          <th>Status</th>
                          <th>Account</th>
                        </tr>
                      </thead>
                      <tbody>
                        {users.map((u) => (
                          <tr key={u.id}>
                            <td>{u.email}</td>
                            <td>
                              <select
                                className="select"
                                aria-label={`Role for ${u.email}`}
                                value={u.role}
                                onChange={(e) => handleRoleChange(u.id, e.target.value as Role)}
                              >
                                {(rbac?.roles || ["owner", "admin", "reviewer", "operator", "viewer"]).map((r) => (
                                  <option key={r} value={r}>
                                    {r}
                                  </option>
                                ))}
                              </select>
                            </td>
                            <td>
                              <span
                                className={`badge ${u.has_voice_profile ? "badge-ok" : "badge-neutral"}`}
                              >
                                {u.has_voice_profile ? "Uploaded" : "None"}
                              </span>
                            </td>
                            <td className="num">{u.call_count}</td>
                            <td>
                              <span className={`badge ${u.is_active ? "badge-ok" : "badge-danger"}`}>
                                {u.is_active ? "Active" : "Disabled"}
                              </span>
                            </td>
                            <td>
                              <button className="btn" onClick={() => handleToggleActive(u.id, u.is_active)}>
                                {u.is_active ? "Disable" : "Enable"}
                              </button>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </section>

              {rbac && (
                <section className="panel">
                  <div className="panel-head">
                    <div>
                      <h2 className="panel-title">Permission matrix</h2>
                      <p className="panel-sub">
                        {rbac.permissions.length} permissions across {rbac.roles.length} roles
                      </p>
                    </div>
                    <span className="badge badge-accent">Live from core/rbac.py</span>
                  </div>
                  <div className="table-scroll">
                    <table>
                      <thead>
                        <tr>
                          <th>Permission</th>
                          {rbac.roles.map((r) => (
                            <th key={r} className="th-center">
                              <span className={`badge ${ROLE_BADGE[r]}`}>{r}</span>
                            </th>
                          ))}
                        </tr>
                      </thead>
                      <tbody>
                        {rbac.permissions.map((perm) => (
                          <tr key={perm.key}>
                            <td>
                              <div className="stack-sm">
                                <span>{perm.label}</span>
                                <span className="text-dim">{perm.description}</span>
                              </div>
                            </td>
                            {rbac.roles.map((role) => {
                              const allowed = rbac.matrix[role]?.[perm.key];
                              return (
                                <td key={role} className="td-center">
                                  <span
                                    className={`perm-cell ${allowed ? "yes" : "no"}`}
                                    aria-label={allowed ? "Allowed" : "Denied"}
                                  >
                                    {allowed ? <Check size={13} /> : <Minus size={13} />}
                                  </span>
                                </td>
                              );
                            })}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </section>
              )}
            </>
          )}

          {tab === "deployments" && (
            <section className="panel">
              <div className="slot-grid">
                {(["blue", "green"] as const).map((slot) => {
                  const active = liveSlot === slot;
                  return (
                    <div key={slot} className={`slot-row ${active ? "is-live" : ""}`}>
                      <div className="slot-top">
                        <strong className="mono">prod-{slot}</strong>
                        <span className={`badge ${active ? "badge-ok" : "badge-neutral"}`}>
                          {active ? "Active" : "Inactive"}
                        </span>
                      </div>
                      <div className="slot-meta mono">backend-{slot}:8000</div>
                      <div className="slot-meta">Health gate: GET /api/health/</div>
                    </div>
                  );
                })}
              </div>
              <pre className="code-surface">
{`# Deploy new release to idle slot with zero-downtime Nginx reload
./deploy/scripts/blue-green-deploy.sh

# Instant rollback to previous slot
./deploy/scripts/blue-green-deploy.sh --rollback`}
              </pre>
            </section>
          )}
        </main>
      </div>
    </div>
  );
}
