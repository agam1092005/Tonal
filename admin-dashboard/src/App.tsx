import { useMemo, useState } from "react";
import {
  Check,
  GitBranch,
  LayoutDashboard,
  Minus,
  PhoneCall,
  RefreshCw,
  ShieldAlert,
  Users,
} from "lucide-react";
import { DEMO_CALLS, DEMO_LOGS, DEMO_OVERVIEW, DEMO_RBAC, DEMO_USERS } from "./mockData";
import { AdminUser, AuditLog, Role } from "./types";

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

  const navMeta: Record<Tab, { title: string; desc: string }> = {
    overview: {
      title: "Overview",
      desc: "Live translation activity, guardrail holds, and deployment status.",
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
            <span className="badge badge-accent">owner</span>
          </div>
        </div>
      </aside>

      <div className="workspace">
        <header className="topbar">
          <div className="topbar-title">{navMeta[tab].title}</div>
          <div className="topbar-meta">
            <span className="badge badge-ok">Database connected</span>
            <span className="badge badge-neutral mono">v1.0.0</span>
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
            {tab === "deployments" && (
              <button
                className="btn btn-primary"
                onClick={() => setLiveSlot((s) => (s === "green" ? "blue" : "green"))}
              >
                <RefreshCw size={13} />
                Preview cutover to {liveSlot === "green" ? "blue" : "green"}
              </button>
            )}
          </div>

          {tab === "overview" && (
            <>
              <section className="metrics-strip" aria-label="Key metrics">
                <div className="metric-cell">
                  <div className="metric-label">Active calls</div>
                  <div className="metric-value">{DEMO_OVERVIEW.kpis.active_calls}</div>
                  <div className="metric-note">{DEMO_OVERVIEW.kpis.completed_calls} completed</div>
                </div>
                <div className="metric-cell">
                  <div className="metric-label">Pending holds</div>
                  <div className={`metric-value ${pendingHolds > 0 ? "is-warn" : ""}`}>
                    {pendingHolds}
                  </div>
                  <div className="metric-note">{DEMO_OVERVIEW.kpis.total_holds} total recorded</div>
                </div>
                <div className="metric-cell">
                  <div className="metric-label">Translated turns</div>
                  <div className="metric-value">
                    {DEMO_OVERVIEW.kpis.total_turns.toLocaleString()}
                  </div>
                  <div className="metric-note">{DEMO_OVERVIEW.kpis.sanitizations} sanitized</div>
                </div>
                <div className="metric-cell">
                  <div className="metric-label">Synced notes</div>
                  <div className="metric-value">{DEMO_OVERVIEW.kpis.synced_notes}</div>
                  <div className="metric-note">{DEMO_OVERVIEW.kpis.approved_notes} approved</div>
                </div>
                <div className="metric-cell">
                  <div className="metric-label">Estimated spend</div>
                  <div className="metric-value">
                    ${DEMO_OVERVIEW.kpis.estimated_cost_usd.toFixed(2)}
                  </div>
                  <div className="metric-note">Translate and TTS</div>
                </div>
              </section>

              <div className="split-grid">
                <section className="panel">
                  <div className="panel-head">
                    <div>
                      <h2 className="panel-title">Recent calls</h2>
                      <p className="panel-sub">Latest English and Hindi streaming sessions</p>
                    </div>
                    <button className="btn" onClick={() => setTab("calls")}>
                      View all
                    </button>
                  </div>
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
                        {DEMO_CALLS.map((c) => (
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
                </section>

                <section className="panel">
                  <div className="panel-head">
                    <div>
                      <h2 className="panel-title">Blue-Green slots</h2>
                      <p className="panel-sub">Traffic routing behind Nginx</p>
                    </div>
                    <button className="btn" onClick={() => setTab("deployments")}>
                      Manage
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
                              {DEMO_RBAC.roles.map((r) => (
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
                            <button className="btn" onClick={() => handleToggleActive(u.id)}>
                              {u.is_active ? "Disable" : "Enable"}
                            </button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </section>

              <section className="panel">
                <div className="panel-head">
                  <div>
                    <h2 className="panel-title">Permission matrix</h2>
                    <p className="panel-sub">12 permissions across 5 roles</p>
                  </div>
                  <span className="badge badge-accent">Enforced in core/rbac.py</span>
                </div>
                <div className="table-scroll">
                  <table>
                    <thead>
                      <tr>
                        <th>Permission</th>
                        {DEMO_RBAC.roles.map((r) => (
                          <th key={r} className="th-center">
                            <span className={`badge ${ROLE_BADGE[r]}`}>{r}</span>
                          </th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {DEMO_RBAC.permissions.map((perm) => (
                        <tr key={perm.key}>
                          <td>
                            <div className="stack-sm">
                              <span>{perm.label}</span>
                              <span className="text-dim">{perm.description}</span>
                            </div>
                          </td>
                          {DEMO_RBAC.roles.map((role) => {
                            const allowed = DEMO_RBAC.matrix[role]?.[perm.key];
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
