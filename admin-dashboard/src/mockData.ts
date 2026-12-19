import { AdminUser, AuditLog, CallRecord, OverviewData, RBACMatrix } from "./types";

export const DEMO_OVERVIEW: OverviewData = {
  user_role: "owner",
  kpis: {
    total_users: 28,
    active_calls: 3,
    completed_calls: 142,
    total_calls: 145,
    total_turns: 4820,
    pending_holds: 2,
    total_holds: 37,
    sanitizations: 19,
    approved_notes: 118,
    synced_notes: 109,
    estimated_cost_usd: 14.82,
  },
  health: {
    db: "connected",
    deployment_color: "green",
  },
};

export const DEMO_USERS: AdminUser[] = [
  { id: 1, email: "agam@tonal.ai", username: "agam", role: "owner", is_active: true, has_voice_profile: true, call_count: 42, created_at: "2026-11-10T09:00:00Z" },
  { id: 2, email: "ops@tonal.ai", username: "ops_lead", role: "admin", is_active: true, has_voice_profile: true, call_count: 29, created_at: "2026-11-14T11:30:00Z" },
  { id: 3, email: "compliance@tonal.ai", username: "qa_reviewer", role: "reviewer", is_active: true, has_voice_profile: false, call_count: 14, created_at: "2026-11-22T15:10:00Z" },
  { id: 4, email: "sales.apac@tonal.ai", username: "sales_apac", role: "operator", is_active: true, has_voice_profile: true, call_count: 38, created_at: "2026-12-01T08:45:00Z" },
  { id: 5, email: "exec.observer@tonal.ai", username: "observer", role: "viewer", is_active: true, has_voice_profile: false, call_count: 0, created_at: "2026-12-09T18:20:00Z" },
];

export const DEMO_CALLS: CallRecord[] = [
  { id: "550e8400-e29b-41d4-a716-446655440000", user_email: "sales.apac@tonal.ai", source_language: "en", target_language: "hi", status: "active", turn_count: 42, hold_count: 2, note_status: "none", start_time: "2026-12-20T03:10:00Z" },
  { id: "7c9e6679-7425-40de-944b-e07fc1f90ae7", user_email: "agam@tonal.ai", source_language: "hi", target_language: "en", status: "ended", turn_count: 68, hold_count: 1, note_status: "approved", notion_page_id: "notion-9f2a1", start_time: "2026-12-19T14:20:00Z", end_time: "2026-12-19T14:52:00Z" },
  { id: "3fa85f64-5717-4562-b3fc-2c963f66afa6", user_email: "ops@tonal.ai", source_language: "en", target_language: "hi", status: "ended", turn_count: 51, hold_count: 3, note_status: "pending", start_time: "2026-12-19T10:05:00Z", end_time: "2026-12-19T10:41:00Z" },
  { id: "9b1deb4d-3b7d-4bad-9bdd-2b0d7b3dcb6d", user_email: "sales.apac@tonal.ai", source_language: "en", target_language: "hi", status: "ended", turn_count: 29, hold_count: 0, note_status: "approved", notion_page_id: "notion-3c7b4", start_time: "2026-12-18T16:15:00Z", end_time: "2026-12-18T16:33:00Z" },
];

export const DEMO_LOGS: AuditLog[] = [
  { id: 104, call_id: "550e8400-e29b-41d4-a716-446655440000", user_email: "sales.apac@tonal.ai", action_type: "hold", reason: "sensitive_data", original_masked: "Quoted enterprise tier at [PRICE] per seat", result_masked: "Quoted enterprise tier at [PRICE] per seat", user_approved: false, created_at: "2026-12-20T03:24:11Z" },
  { id: 103, call_id: "550e8400-e29b-41d4-a716-446655440000", user_email: "sales.apac@tonal.ai", action_type: "hold", reason: "sensitive_data", original_masked: "Direct callback number is [PHONE]", result_masked: "Direct callback number is [PHONE]", user_approved: false, created_at: "2026-12-20T03:18:45Z" },
  { id: 102, call_id: "3fa85f64-5717-4562-b3fc-2c963f66afa6", user_email: "ops@tonal.ai", action_type: "sanitize", reason: "profanity", original_masked: "That timeline is completely ****", result_masked: "That timeline is completely ****", user_approved: true, created_at: "2026-12-19T10:31:02Z" },
  { id: 101, call_id: "7c9e6679-7425-40de-944b-e07fc1f90ae7", user_email: "agam@tonal.ai", action_type: "rephrase", reason: "register", original_masked: "hey thanks yaar for the update", result_masked: "Hello thank you जी for the update", user_approved: true, created_at: "2026-12-19T14:44:19Z" },
];

export const DEMO_RBAC: RBACMatrix = {
  roles: ["owner", "admin", "reviewer", "operator", "viewer"],
  permissions: [
    { key: "view_dashboard", label: "View Admin Dashboard", description: "Access overview KPIs and system status" },
    { key: "manage_users", label: "Manage Users", description: "View user directory and toggle active status" },
    { key: "manage_roles", label: "Manage Roles", description: "Assign or change RBAC roles for users" },
    { key: "view_calls", label: "View All Calls", description: "Browse call sessions and metadata across org" },
    { key: "end_calls", label: "Force End Calls", description: "Terminate active call sessions remotely" },
    { key: "approve_holds", label: "Approve Guardrail Holds", description: "Review and approve/block held sensitive segments" },
    { key: "edit_guardrails", label: "Configure Guardrails", description: "Update default guardrail policy toggles" },
    { key: "approve_notes", label: "Approve Meeting Notes", description: "Review and approve post-call note drafts" },
    { key: "sync_notion", label: "Sync to Notion", description: "Trigger Notion sync for approved meeting notes" },
    { key: "view_audit_logs", label: "View Audit Logs", description: "Inspect PII-masked guardrail audit history" },
    { key: "view_metrics", label: "View Metrics & Cost", description: "Access latency, usage, and unit-economics metrics" },
    { key: "manage_deployments", label: "Manage Deployments", description: "View and control Blue-Green deployment slots" },
  ],
  matrix: {
    owner: { view_dashboard: true, manage_users: true, manage_roles: true, view_calls: true, end_calls: true, approve_holds: true, edit_guardrails: true, approve_notes: true, sync_notion: true, view_audit_logs: true, view_metrics: true, manage_deployments: true },
    admin: { view_dashboard: true, manage_users: true, manage_roles: false, view_calls: true, end_calls: true, approve_holds: true, edit_guardrails: true, approve_notes: true, sync_notion: true, view_audit_logs: true, view_metrics: true, manage_deployments: true },
    reviewer: { view_dashboard: true, manage_users: false, manage_roles: false, view_calls: true, end_calls: false, approve_holds: true, edit_guardrails: false, approve_notes: true, sync_notion: true, view_audit_logs: true, view_metrics: true, manage_deployments: false },
    operator: { view_dashboard: false, manage_users: false, manage_roles: false, view_calls: true, end_calls: false, approve_holds: true, edit_guardrails: true, approve_notes: true, sync_notion: true, view_audit_logs: false, view_metrics: false, manage_deployments: false },
    viewer: { view_dashboard: true, manage_users: false, manage_roles: false, view_calls: true, end_calls: false, approve_holds: false, edit_guardrails: false, approve_notes: false, sync_notion: false, view_audit_logs: true, view_metrics: true, manage_deployments: false },
  },
};
