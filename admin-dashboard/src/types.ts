export type Role = "owner" | "admin" | "reviewer" | "operator" | "viewer";

export interface OverviewData {
  user_role: Role;
  kpis: {
    total_users: number;
    active_calls: number;
    completed_calls: number;
    total_calls: number;
    total_turns: number;
    pending_holds: number;
    total_holds: number;
    sanitizations: number;
    approved_notes: number;
    synced_notes: number;
    estimated_cost_usd: number;
  };
  health: {
    db: string;
    deployment_color: "blue" | "green" | string;
  };
}

export interface AdminUser {
  id: number;
  email: string;
  username: string;
  role: Role;
  is_active: boolean;
  has_voice_profile: boolean;
  call_count: number;
  created_at: string;
}

export interface CallRecord {
  id: string;
  user_email: string;
  source_language: string;
  target_language: string;
  status: string;
  turn_count: number;
  hold_count: number;
  note_status: string;
  notion_page_id?: string | null;
  start_time: string;
  end_time?: string | null;
}

export interface AuditLog {
  id: number;
  call_id: string;
  user_email: string;
  action_type: "hold" | "sanitize" | "rephrase";
  reason: string;
  original_masked: string;
  result_masked: string;
  user_approved: boolean;
  created_at: string;
}

export interface RBACMatrix {
  roles: Role[];
  permissions: Array<{
    key: string;
    label: string;
    description: string;
  }>;
  matrix: Record<Role, Record<string, boolean>>;
}
