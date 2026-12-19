"""Role-Based Access Control (RBAC) matrix and DRF permission helpers."""

from rest_framework.permissions import BasePermission

ROLES = ["owner", "admin", "reviewer", "operator", "viewer"]

PERMISSIONS = [
    ("view_dashboard", "View Admin Dashboard", "Access overview KPIs and system status"),
    ("manage_users", "Manage Users", "View user directory and toggle active status"),
    ("manage_roles", "Manage Roles", "Assign or change RBAC roles for users"),
    ("view_calls", "View All Calls", "Browse call sessions and metadata across org"),
    ("end_calls", "Force End Calls", "Terminate active call sessions remotely"),
    ("approve_holds", "Approve Guardrail Holds", "Review and approve/block held sensitive segments"),
    ("edit_guardrails", "Configure Guardrails", "Update default guardrail policy toggles"),
    ("approve_notes", "Approve Meeting Notes", "Review and approve post-call note drafts"),
    ("sync_notion", "Sync to Notion", "Trigger Notion sync for approved meeting notes"),
    ("view_audit_logs", "View Audit Logs", "Inspect PII-masked guardrail audit history"),
    ("view_metrics", "View Metrics & Cost", "Access latency, usage, and unit-economics metrics"),
    ("manage_deployments", "Manage Deployments", "View and control Blue-Green deployment slots"),
]

ROLE_MATRIX = {
    "owner": {
        "view_dashboard": True,
        "manage_users": True,
        "manage_roles": True,
        "view_calls": True,
        "end_calls": True,
        "approve_holds": True,
        "edit_guardrails": True,
        "approve_notes": True,
        "sync_notion": True,
        "view_audit_logs": True,
        "view_metrics": True,
        "manage_deployments": True,
    },
    "admin": {
        "view_dashboard": True,
        "manage_users": True,
        "manage_roles": False,
        "view_calls": True,
        "end_calls": True,
        "approve_holds": True,
        "edit_guardrails": True,
        "approve_notes": True,
        "sync_notion": True,
        "view_audit_logs": True,
        "view_metrics": True,
        "manage_deployments": True,
    },
    "reviewer": {
        "view_dashboard": True,
        "manage_users": False,
        "manage_roles": False,
        "view_calls": True,
        "end_calls": False,
        "approve_holds": True,
        "edit_guardrails": False,
        "approve_notes": True,
        "sync_notion": True,
        "view_audit_logs": True,
        "view_metrics": True,
        "manage_deployments": False,
    },
    "operator": {
        "view_dashboard": False,
        "manage_users": False,
        "manage_roles": False,
        "view_calls": True,
        "end_calls": False,
        "approve_holds": True,
        "edit_guardrails": True,
        "approve_notes": True,
        "sync_notion": True,
        "view_audit_logs": False,
        "view_metrics": False,
        "manage_deployments": False,
    },
    "viewer": {
        "view_dashboard": True,
        "manage_users": False,
        "manage_roles": False,
        "view_calls": True,
        "end_calls": False,
        "approve_holds": False,
        "edit_guardrails": False,
        "approve_notes": False,
        "sync_notion": False,
        "view_audit_logs": True,
        "view_metrics": True,
        "manage_deployments": False,
    },
}


def has_permission(user, permission_key: str) -> bool:
    """Return True if the user's effective role grants permission_key."""
    if not user or not user.is_authenticated:
        return False
    role = getattr(user, "effective_role", "operator")
    return bool(ROLE_MATRIX.get(role, {}).get(permission_key, False))


def get_matrix_payload() -> dict:
    """Return serializable RBAC matrix payload for the admin dashboard."""
    return {
        "roles": ROLES,
        "permissions": [
            {"key": key, "label": label, "description": description} for key, label, description in PERMISSIONS
        ],
        "matrix": ROLE_MATRIX,
    }


def require_rbac(permission_key: str):
    """Build a DRF permission class enforcing a specific RBAC permission."""

    class _RBACPermission(BasePermission):
        def has_permission(self, request, view):
            return has_permission(request.user, permission_key)

    _RBACPermission.__name__ = f"RBAC_{permission_key}"
    return _RBACPermission
