from enum import Enum


class Role(str, Enum):
    ADMIN = "admin"
    MANAGER = "manager"
    STAFF = "staff"
    CHEF = "chef"
    PROCUREMENT = "procurement"
    SCHEDULER = "scheduler"


ROLE_PERMISSIONS = {
    Role.ADMIN: {"*"},
    Role.MANAGER: {
        "inventory",
        "purchases",
        "sop",
        "menu",
        "orders",
        "production",
        "chef_log",
        "reconciliation",
        "reports",
        "settings",
        "dashboard",
        "notifications",
        "ai",
        "market",
    },
    Role.STAFF: {"dashboard", "menu", "orders", "notifications"},
    Role.CHEF: {"dashboard", "chef_log", "production", "reports", "menu", "orders", "notifications"},
    Role.PROCUREMENT: {"inventory", "purchases", "reports", "dashboard"},
    Role.SCHEDULER: {"reports", "ai_jobs", "dashboard"},
}


def require_permission(role: str, permission: str) -> bool:
    allowed = ROLE_PERMISSIONS.get(Role(role), set())
    return permission in allowed or "*" in allowed
