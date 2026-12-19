import { useMemo, useState } from "react";
import {
  Activity,
  Check,
  GitBranch,
  LayoutDashboard,
  Minus,
  PhoneCall,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  Users,
} from "lucide-react";
import { DEMO_CALLS, DEMO_LOGS, DEMO_OVERVIEW, DEMO_RBAC, DEMO_USERS } from "./mockData";
import { AdminUser, AuditLog, Role } from "./types";

type Tab = "overview" | "calls" | "guardrails" | "rbac" | "deployments";

const ROLE_PILL: Record<Role, string> = {
  owner: "pill-indigo",
  admin: "pill-blue",
  reviewer: "pill-amber",
  operator: "pill-green",
  viewer: "pill-neutral",
};

function shortId(id: string) {
  return `${id.slice(0, 8)}…${id.slice(-4)}`;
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
  const [tab, setTab] = useState<Tab>("overview");
  const [search, setSearch] = useState("");
  const [logFilter, setLogFilter] = useState<"all" | "hold" | "sanitize" | "rephrase">("all");
  const [users, setUsers] = useState<AdminUser[]>(DEMO_USERS);
  const [logs, setLogs] = useState<AuditLog[]>(DEMO_LOGS);
  const [liveSlot, setLiveSlot] = useState<"blue" | "green">(
    DEMO_OVERVIEW.health.deployment_color === "blue" ? "blue" : "green"
  );

  const pendingHolds = useMemo(
    () => logs.filter((l) => l.action_type === "hold" && !l.user_approved).length,
    [logs]
  );

  const filteredCalls = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return DEMO_CALLS;
    return DEMO_CALLS.filter(
      (c) =>
        c.id.toLowerCase().includes(q) ||
        c.user_email.toLowerCase().includes(q) ||
        `${c.source_language}-${c.target_language}`.includes(q)
    );
  }, [search]);

  const filteredLogs = useMemo(() => {
    return logs.filter((l) => (logFilter === "all" ? true : l.action_type === logFilter));
  }, [logs, logFilter]);

  const handleRoleChange = (userId: number, role: Role) => {
    setUsers((prev) => prev.map((u) => (u.id === userId ? { ...u, role } : u)));
  };

  const handleToggleActive = (userId: number) => {
    setUsers((prev) => prev.map((u) => (u.id === userId ? { ...u, is_active: !u.is_active } : u)));
  };

  const handleHoldDecision = (id: number, approved: boolean) => {
    setLogs((prev) => prev.map((l) => (l.id === id ? { ...l, user_approved: approved } : l)));
  };

  const navTitle: Record<Tab, string> = {
    overview: "Overview",
    calls: "Calls & Sessions",
    guardrails: "Guardrails & HITL Queue",
    rbac: "Users & RBAC Matrix",
    deployments: "Blue-Green Deployments",
  };

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-mark">T</div>
          <span className="brand-name">Tonal AI</span>
          <span className="brand-tag">Ops</span>
        </div>

        <nav className="nav-group">
          <div className="nav-label">Platform</div>
          <button className={`nav-item ${tab === "overview" ? "active" : ""}`} onClick={() => setTab("overview")}>
            <LayoutDashboard size={14} /> Overview
          </button>
          <button className={`nav-item ${tab === "calls" ? "active" : ""}`} onClick={() => setTab("calls")}>
            <PhoneCall size={14} /> Calls & Sessions
          </button>
          <button className={`nav-item ${tab === "guardrails" ? "active" : ""}`} onClick={() => setTab("guardrails")}>
            <ShieldAlert size={14} /> Guardrails & HITL
            {pendingHolds > 0 && <span className="nav-badge">{pendingHolds}</span>}
          </button>
        </nav>

        <nav className="nav-group">
          <div className="nav-label">Governance</div>
          <button className={`nav-item ${tab === "rbac" ? "active" : ""}`} onClick={() => setTab("rbac")}>
            <Users size={14} /> Users & RBAC
          </button>
          <button className={`nav-item ${tab === "deployments" ? "active" : ""}`} onClick={() => setTab("deployments")}>
            <GitBranch size={14} /> Deployments
          </button>
        </nav>

        <div className="sidebar-footer">
          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", padding: "0 6px" }}>
            <span style={{ fontSize: 11, color: "var(--text-dim)" }}>Active Slot</span>
            <span className={`pill ${liveSlot === "green" ? "pill-green" : "pill-blue"} mono`}>
              <span className="dot" /> prod-{liveSlot}
            </span>
          </div>
          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", padding: "0 6px" }}>
            <span style={{ fontSize: 11, color: "var(--text-dim)" }}>Role</span>
            <span className="pill pill-indigo">owner</span>
          </div>
        </div>
      </aside>

      <div className="main-area">
        <header className="topbar">
          <div className="topbar-title">{navTitle[tab]}</div>
          <div className="topbar-right">
            <span className="pill pill-green">
              <Activity size={11} /> DB connected
            </span>
            <span className="pill pill-neutral mono">v1.0.0 · preview</span>
          </div>
        </header>

        <main className="content">
          {tab === "overview" && (
            <>
              <div className="kpi-grid">
                <div className="card">
                  <div className="kpi-label">Active Calls</div>
                  <div className="kpi-value">{DEMO_OVERVIEW.kpis.active_calls}</div>
                  <div className="kpi-sub">{DEMO_OVERVIEW.kpis.completed_calls} completed</div>
                </div>
                <div className="card">
                  <div className="kpi-label">Pending HITL Holds</div>
                  <div className="kpi-value" style={{ color: pendingHolds > 0 ? "var(--amber)" : "var(--emerald)" }}>
                    {pendingHolds}
                  </div>
                  <div className="kpi-sub">{DEMO_OVERVIEW.kpis.total_holds} total holds</div>
                </div>
                <div className="card">
                  <div className="kpi-label">Translated Turns</div>
                  <div className="kpi-value">{DEMO_OVERVIEW.kpis.total_turns.toLocaleString()}</div>
                  <div className="kpi-sub">{DEMO_OVERVIEW.kpis.sanitizations} sanitized</div>
                </div>
                <div className="card">
                  <div className="kpi-label">Synced Notes</div>
                  <div className="kpi-value">{DEMO_OVERVIEW.kpis.synced_notes}</div>
                  <div className="kpi-sub">{DEMO_OVERVIEW.kpis.approved_notes} approved</div>
                </div>
                <div className="card">
                  <div className="kpi-label">Est. API Spend</div>
                  <div className="kpi-value">${DEMO_OVERVIEW.kpis.estimated_cost_usd.toFixed(2)}</div>
                  <div className="kpi-sub">Translate + TTS</div>
                </div>
              </div>

              <div className="grid-2">
                <div className="card">
                  <div className="section-header">
                    <div>
                      <div className="section-title">Recent Call Sessions</div>
                      <div className="section-sub">Latest EN ↔ HI streaming sessions</div>
                    </div>
                    <button className="btn" onClick={() => setTab("calls")}>
                      View all
                    </button>
                  </div>
                  <div className="table-wrap">
                    <table>
                      <thead>
                        <tr>
                          <th>Call ID</th>
                          <th>User</th>
                          <th>Pair</th>
                          <th>Status</th>
                          <th>Note</th>
                        </tr>
                      </thead>
                      <tbody>
                        {DEMO_CALLS.map((c) => (
                          <tr key={c.id}>
                            <td className="mono">{shortId(c.id)}</td>
                            <td>{c.user_email}</td>
                            <td className="mono">{c.source_language}↔{c.target_language}</td>
                            <td>
                              <span className={`pill ${c.status === "active" ? "pill-green" : "pill-neutral"}`}>
                                {c.status}
                              </span>
                            </td>
                            <td>
                              <span className={`pill ${c.note_status === "approved" ? "pill-indigo" : c.note_status === "pending" ? "pill-amber" : "pill-neutral"}`}>
                                {c.note_status}
                              </span>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>

                <div className="card">
                  <div className="section-header">
                    <div>
                      <div className="section-title">Blue-Green Status</div>
                      <div className="section-sub">Zero-downtime Docker slots</div>
                    </div>
                    <button className="btn" onClick={() => setTab("deployments")}>
                      Manage
                    </button>
                  </div>
                  <div style={{ display: "grid", gap: 8 }}>
                    {(["green", "blue"] as const).map((slot) => {
                      const active = liveSlot === slot;
                      return (
                        <div key={slot} className={`slot-card ${active ? "live" : ""}`}>
                          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                            <strong className="mono" style={{ fontSize: 12 }}>backend-{slot}</strong>
                            <span className={`pill ${active ? "pill-green" : "pill-neutral"}`}>
                              <span className="dot" /> {active ? "active" : "standby"}
                            </span>
                          </div>
                          <div style={{ fontSize: 11, color: "var(--text-muted)" }}>
                            Health: /api/health/ · {active ? "Serving live HTTP + WS traffic" : "Warm rollback target"}
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </div>
              </div>
            </>
          )}

          {tab === "calls" && (
            <div className="card">
              <div className="section-header">
                <div>
                  <div className="section-title">Call Sessions</div>
                  <div className="section-sub">Filter by UUID, email, or language pair</div>
                </div>
                <input
                  className="input"
                  placeholder="Search calls..."
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  style={{ width: 220 }}
                />
              </div>
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Call ID</th>
                      <th>User</th>
                      <th>Pair</th>
                      <th>Turns</th>
                      <th>Holds</th>
                      <th>Status</th>
                      <th>Note / Notion</th>
                      <th>Started</th>
                    </tr>
                  </thead>
                  <tbody>
                    {filteredCalls.map((c) => (
                      <tr key={c.id}>
                        <td className="mono">{shortId(c.id)}</td>
                        <td>{c.user_email}</td>
                        <td className="mono">{c.source_language} → {c.target_language}</td>
                        <td className="mono">{c.turn_count}</td>
                        <td className="mono">{c.hold_count}</td>
                        <td>
                          <span className={`pill ${c.status === "active" ? "pill-green" : "pill-neutral"}`}>
                            {c.status}
                          </span>
                        </td>
                        <td>
                          <span className={`pill ${c.notion_page_id ? "pill-blue" : c.note_status === "pending" ? "pill-amber" : "pill-neutral"}`}>
                            {c.notion_page_id ? "synced" : c.note_status}
                          </span>
                        </td>
                        <td style={{ color: "var(--text-muted)" }}>{fmtTime(c.start_time)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {tab === "guardrails" && (
            <div className="card">
              <div className="section-header">
                <div>
                  <div className="section-title">Guardrail Audit & HITL Approval Queue</div>
                  <div className="section-sub">All payloads are PII-masked before display or sync</div>
                </div>
                <div className="filter-row">
                  {(["all", "hold", "sanitize", "rephrase"] as const).map((f) => (
                    <button key={f} className={`chip ${logFilter === f ? "active" : ""}`} onClick={() => setLogFilter(f)}>
                      {f}
                    </button>
                  ))}
                </div>
              </div>
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Action</th>
                      <th>Reason</th>
                      <th>User</th>
                      <th>Masked Output</th>
                      <th>State</th>
                      <th>Review</th>
                    </tr>
                  </thead>
                  <tbody>
                    {filteredLogs.map((l) => (
                      <tr key={l.id}>
                        <td>
                          <span
                            className={`pill ${
                              l.action_type === "hold"
                                ? "pill-amber"
                                : l.action_type === "sanitize"
                                ? "pill-rose"
                                : "pill-blue"
                            }`}
                          >
                            {l.action_type}
                          </span>
                        </td>
                        <td className="mono" style={{ fontSize: 11 }}>{l.reason}</td>
                        <td>{l.user_email}</td>
                        <td style={{ maxWidth: 320, color: "var(--text-muted)" }}>{l.result_masked}</td>
                        <td>
                          <span className={`pill ${l.user_approved ? "pill-green" : "pill-amber"}`}>
                            {l.user_approved ? "approved" : "pending"}
                          </span>
                        </td>
                        <td>
                          <div style={{ display: "flex", gap: 6 }}>
                            <button className="btn btn-approve" onClick={() => handleHoldDecision(l.id, true)}>
                              Approve
                            </button>
                            <button className="btn btn-block" onClick={() => handleHoldDecision(l.id, false)}>
                              Block
                            </button>
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {tab === "rbac" && (
            <>
              <div className="card">
                <div className="section-header">
                  <div>
                    <div className="section-title">User Directory</div>
                    <div className="section-sub">Assign roles and manage account access</div>
                  </div>
                  <span className="pill pill-neutral mono">{users.length} users</span>
                </div>
                <div className="table-wrap">
                  <table>
                    <thead>
                      <tr>
                        <th>Email</th>
                        <th>Role</th>
                        <th>Voice Sample</th>
                        <th>Calls</th>
                        <th>Status</th>
                        <th>Action</th>
                      </tr>
                    </thead>
                    <tbody>
                      {users.map((u) => (
                        <tr key={u.id}>
                          <td>{u.email}</td>
                          <td>
                            <select
                              className="select"
                              value={u.role}
                              onChange={(e) => handleRoleChange(u.id, e.target.value as Role)}
                            >
                              {DEMO_RBAC.roles.map((r) => (
                                <option key={r} value={r}>
                                  {r}
                                </option>
                              ))}
                            </select>
                          </td>
                          <td>
                            <span className={`pill ${u.has_voice_profile ? "pill-green" : "pill-neutral"}`}>
                              {u.has_voice_profile ? "uploaded" : "none"}
                            </span>
                          </td>
                          <td className="mono">{u.call_count}</td>
                          <td>
                            <span className={`pill ${u.is_active ? "pill-green" : "pill-rose"}`}>
                              {u.is_active ? "active" : "disabled"}
                            </span>
                          </td>
                          <td>
                            <button className="btn" onClick={() => handleToggleActive(u.id)}>
                              {u.is_active ? "Disable" : "Enable"}
                            </button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>

              <div className="card">
                <div className="section-header">
                  <div>
                    <div className="section-title">Role-Based Access Control Matrix</div>
                    <div className="section-sub">Synced with backend <span className="mono">core/rbac.py</span></div>
                  </div>
                  <span className="pill pill-indigo">
                    <ShieldCheck size={11} /> 12 permissions × 5 roles
                  </span>
                </div>
                <div className="table-wrap">
                  <table>
                    <thead>
                      <tr>
                        <th>Permission</th>
                        {DEMO_RBAC.roles.map((r) => (
                          <th key={r} style={{ textAlign: "center" }}>
                            <span className={`pill ${ROLE_PILL[r]}`}>{r}</span>
                          </th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {DEMO_RBAC.permissions.map((perm) => (
                        <tr key={perm.key}>
                          <td>
                            <div style={{ fontWeight: 500 }}>{perm.label}</div>
                            <div style={{ fontSize: 11, color: "var(--text-dim)" }}>{perm.description}</div>
                          </td>
                          {DEMO_RBAC.roles.map((role) => {
                            const allowed = DEMO_RBAC.matrix[role]?.[perm.key];
                            return (
                              <td key={role} style={{ textAlign: "center" }}>
                                <span className={`matrix-check ${allowed ? "yes" : "no"}`}>
                                  {allowed ? <Check size={12} /> : <Minus size={12} />}
                                </span>
                              </td>
                            );
                          })}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            </>
          )}

          {tab === "deployments" && (
            <div className="card">
              <div className="section-header">
                <div>
                  <div className="section-title">Blue-Green Docker Deployment</div>
                  <div className="section-sub">Nginx upstream cutover gated by live DB + Redis health checks</div>
                </div>
                <button
                  className="btn btn-primary"
                  onClick={() => setLiveSlot((s) => (s === "green" ? "blue" : "green"))}
                >
                  <RefreshCw size={12} /> Simulate cutover to {liveSlot === "green" ? "blue" : "green"}
                </button>
              </div>
              <div className="grid-2" style={{ marginBottom: 14 }}>
                {(["blue", "green"] as const).map((slot) => {
                  const active = liveSlot === slot;
                  return (
                    <div key={slot} className={`slot-card ${active ? "live" : ""}`}>
                      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                        <strong className="mono">prod-{slot}</strong>
                        <span className={`pill ${active ? "pill-green" : "pill-neutral"}`}>
                          <span className="dot" /> {active ? "LIVE" : "INACTIVE"}
                        </span>
                      </div>
                      <div style={{ fontSize: 11.5, color: "var(--text-muted)" }}>
                        Container: <span className="mono">backend-{slot}:8000</span>
                      </div>
                      <div style={{ fontSize: 11.5, color: "var(--text-muted)" }}>
                        Health Gate: <span className="mono">GET /api/health/</span>
                      </div>
                    </div>
                  );
                })}
              </div>
              <div className="code-block">
{`# Deploy new release to idle slot with zero-downtime Nginx reload
./deploy/scripts/blue-green-deploy.sh

# Instant rollback to previous slot
./deploy/scripts/blue-green-deploy.sh --rollback`}
              </div>
            </div>
          )}
        </main>
      </div>
    </div>
  );
}
