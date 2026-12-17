from enum import Enum
import json

from app.core.config import ROLE_PERMISSIONS_JSON


class Role(str, Enum):
    ADMIN = "admin"
    MANAGER = "manager"
    CUSTOMER = "customer"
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
        "contact",
        "stock_master",
        "dashboard",
        "notifications",
        "ai",
        "market",
        "tickets",
    },
    Role.STAFF: {"dashboard", "menu", "orders", "notifications"},
    # Customers act only through their own customer-scoped endpoints
    # (/orders/public, /orders/mine, /customer/*, /support/tickets/mine), which
    # check ownership themselves. Granting kitchen permissions such as "orders"
    # here let any signed-up customer read the sales ledger, other customers'
    # orders and mark orders paid.
    Role.CUSTOMER: set(),
    Role.CHEF: {"dashboard", "chef_log", "production", "reports", "menu", "orders", "notifications"},
    Role.PROCUREMENT: {"inventory", "purchases", "reports", "dashboard"},
    Role.SCHEDULER: {"reports", "ai_jobs", "dashboard"},
}

if ROLE_PERMISSIONS_JSON:
    try:
        overrides = json.loads(ROLE_PERMISSIONS_JSON)
    except json.JSONDecodeError as exc:
        raise RuntimeError("ROLE_PERMISSIONS_JSON must contain valid JSON.") from exc
    if not isinstance(overrides, dict):
        raise RuntimeError("ROLE_PERMISSIONS_JSON must be a JSON object keyed by role.")
    valid_roles = {role.value for role in Role}
    for role_name, permissions in overrides.items():
        if role_name not in valid_roles or role_name == Role.ADMIN.value:
            raise RuntimeError(f"ROLE_PERMISSIONS_JSON contains an invalid or reserved role: {role_name}.")
        if not isinstance(permissions, list) or not all(isinstance(item, str) and item for item in permissions):
            raise RuntimeError(f"Permissions for role '{role_name}' must be an array of non-empty strings.")
        if "*" in permissions:
            raise RuntimeError("Only the admin role may have wildcard permissions.")
        ROLE_PERMISSIONS[Role(role_name)] = set(permissions)


def require_permission(role: str, permission: str) -> bool:
    try:
        role_key = Role(role)
    except (ValueError, TypeError):
        return False
    allowed = ROLE_PERMISSIONS.get(role_key, set())
    return permission in allowed or "*" in allowed
