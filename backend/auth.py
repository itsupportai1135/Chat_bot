"""JWT authentication, Employee ID registration/approval, and Admin-controlled RBAC."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
from typing import Any

from dotenv import load_dotenv
from fastapi import Depends, HTTPException, Request, Security, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
import jwt

from database.schema import (
    BRANCH_ALFA,
    BRANCH_HRBL,
    DEFAULT_BRANCH,
    DEFAULT_DB_PATH,
    LEGACY_BRANCH,
    VALID_BRANCHES,
    duckdb_connection,
    get_branch_display_name,
    normalize_branch,
    split_dataset_key,
)

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

JWT_ALGORITHM = "HS256"
JWT_SECRET_KEY = os.getenv("JWT_SECRET_KEY", "dev-uat-erp-chatbot-secret-key-2026")
JWT_EXPIRE_MINUTES = int(os.getenv("JWT_EXPIRE_MINUTES", "480"))

bearer_scheme = HTTPBearer(auto_error=False)

VALID_DEPARTMENTS = {"sales", "purchase", "store", "management", "accounts", "production", "general"}
VALID_REQUESTED_BRANCHES = {BRANCH_ALFA, BRANCH_HRBL, "both"}
VALID_ROLES = {"admin", "user"}
VALID_USER_STATUSES = {"pending", "approved", "rejected", "disabled"}
VALID_ACCESS_MODES = {"all", "selected"}

USER_CONTEXT_COLUMNS = (
    "user_id, username, employee_id, full_name, email, requested_department, requested_branch, "
    "role, status, access_mode, can_view_dashboard, can_use_chatbot, "
    "allowed_branches_json, allowed_tables_json, hidden_columns_json"
)
USER_ADMIN_COLUMNS = f"{USER_CONTEXT_COLUMNS}, approved_by, approved_at, created_at, last_login_at"

DEPARTMENT_KEYWORDS: dict[str, tuple[str, ...]] = {
    "store": ("store", "inventory", "warehouse", "stock"),
    "purchase": ("purchase", "procurement", "po", "vendor", "mrn", "grn"),
    "sales": ("sales", "dispatch", "order", "so", "customer", "invoice", "bill"),
}

ROLE_PERMITTED_BUCKETS: dict[str, set[str] | None] = {
    "admin": None,
    "management": None,
    "store_user": {"store"},
    "purchase_user": {"purchase"},
    "sales_user": {"sales"},
    "user": set(),
    "public_viewer": set(),
}


@dataclass(frozen=True)
class UserContext:
    """Authenticated user identity and live Admin-approved per-branch visibility scope."""

    username: str
    role: str
    user_id: int | None = None
    employee_id: str = ""
    full_name: str = ""
    email: str = ""
    requested_department: str = ""
    requested_branch: str = DEFAULT_BRANCH
    status: str = "approved"
    access_mode: str = "selected"
    can_view_dashboard: bool = True
    can_use_chatbot: bool = True
    allowed_branches: tuple[str, ...] = VALID_BRANCHES
    allowed_tables: tuple[str, ...] = ()
    hidden_columns: tuple[tuple[str, tuple[str, ...]], ...] = ()

    def hidden_columns_map(self) -> dict[str, set[str]]:
        """Return lowercase hidden columns grouped by lowercase table or branch.table key."""
        return {tbl.lower(): {c.lower() for c in cols} for tbl, cols in self.hidden_columns if cols}

    def hidden_columns_for_branch(self, branch: str | None) -> dict[str, set[str]]:
        """Return hidden columns keyed by lowercase table_name for a specific branch."""
        raw = self.hidden_columns_map()
        scoped: dict[str, set[str]] = {}
        clean_branch = branch.lower() if branch else ""
        for key, cols in raw.items():
            if not cols:
                continue
            br_part, tbl_part = split_dataset_key(key)
            if br_part is None:
                scoped.setdefault(tbl_part, set()).update(cols)
            elif not clean_branch or br_part == clean_branch:
                scoped.setdefault(tbl_part, set()).update(cols)
                scoped.setdefault(key, set()).update(cols)
        return scoped


def _hash_password(password: str, salt: str) -> str:
    return hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        100_000,
    ).hex()


def validate_strong_password(password: str, *, label: str = "Password") -> None:
    """Enforce strong password complexity: 8-128 chars with uppercase, lowercase, digit, and symbol."""
    if not password or len(password) < 8 or len(password) > 128:
        raise ValueError(f"{label} must be between 8 and 128 characters.")
    missing: list[str] = []
    if not re.search(r"[A-Z]", password):
        missing.append("1 uppercase letter (A-Z)")
    if not re.search(r"[a-z]", password):
        missing.append("1 lowercase letter (a-z)")
    if not re.search(r"[0-9]", password):
        missing.append("1 number (0-9)")
    if not re.search(r"[^A-Za-z0-9\s]", password):
        missing.append("1 special symbol (@, #, !, $)")
    if missing:
        raise ValueError(
            f"{label} security warning: please include {', '.join(missing)} (e.g. Name@2026)."
        )


def _parse_allowed_tables(raw_json: str | None) -> tuple[str, ...]:
    if not raw_json:
        return ()
    try:
        data = json.loads(raw_json)
    except (json.JSONDecodeError, TypeError):
        return ()
    if not isinstance(data, list):
        return ()
    cleaned: list[str] = []
    seen: set[str] = set()
    for item in data:
        name = str(item).strip()
        if name and name.lower() not in seen:
            seen.add(name.lower())
            cleaned.append(name)
    return tuple(cleaned)


def _parse_hidden_columns(raw_json: str | None) -> tuple[tuple[str, tuple[str, ...]], ...]:
    if not raw_json:
        return ()
    try:
        data = json.loads(raw_json)
    except (json.JSONDecodeError, TypeError):
        return ()
    if not isinstance(data, dict):
        return ()
    pairs: list[tuple[str, tuple[str, ...]]] = []
    for tbl, cols in data.items():
        tbl_name = str(tbl).strip().lower()
        if not tbl_name or not isinstance(cols, list):
            continue
        col_tuple = tuple(dict.fromkeys(str(c).strip().lower() for c in cols if str(c).strip()))
        if col_tuple:
            pairs.append((tbl_name, col_tuple))
    return tuple(pairs)


def _serialize_hidden_columns(hidden_columns: dict[str, list[str]] | None) -> str:
    if not hidden_columns:
        return "{}"
    cleaned: dict[str, list[str]] = {}
    for tbl, cols in hidden_columns.items():
        tbl_name = str(tbl).strip().lower()
        if not tbl_name or not isinstance(cols, list):
            continue
        uniq = list(dict.fromkeys(str(c).strip().lower() for c in cols if str(c).strip()))
        if uniq:
            cleaned[tbl_name] = uniq
    return json.dumps(cleaned)


def _parse_allowed_branches(raw_json: str | None) -> tuple[str, ...]:
    if raw_json is None or str(raw_json).strip() == "":
        return VALID_BRANCHES
    try:
        data = json.loads(raw_json)
    except (json.JSONDecodeError, TypeError):
        return VALID_BRANCHES
    if not isinstance(data, list):
        return VALID_BRANCHES
    cleaned: list[str] = []
    for item in data:
        try:
            br = normalize_branch(str(item))
        except ValueError:
            continue
        if br in VALID_BRANCHES and br not in cleaned:
            cleaned.append(br)
    return tuple(cleaned)


def _row_to_user_context(row: tuple[Any, ...]) -> UserContext:
    (
        user_id,
        username,
        employee_id,
        full_name,
        email,
        requested_department,
        requested_branch,
        role,
        user_status,
        access_mode,
        can_view_dashboard,
        can_use_chatbot,
        allowed_branches_json,
        allowed_tables_json,
        hidden_columns_json,
    ) = row[:15]
    clean_emp = str(employee_id or username).strip()
    role_str = str(role)
    branches = VALID_BRANCHES if role_str == "admin" else _parse_allowed_branches(allowed_branches_json)
    return UserContext(
        user_id=int(user_id),
        username=str(username),
        employee_id=clean_emp,
        full_name=str(full_name or clean_emp),
        email=str(email or ""),
        requested_department=str(requested_department or ""),
        requested_branch=str(requested_branch or DEFAULT_BRANCH),
        role=role_str,
        status=str(user_status),
        access_mode=str(access_mode or "selected"),
        can_view_dashboard=bool(can_view_dashboard),
        can_use_chatbot=bool(can_use_chatbot),
        allowed_branches=branches,
        allowed_tables=_parse_allowed_tables(allowed_tables_json),
        hidden_columns=_parse_hidden_columns(hidden_columns_json),
    )


def _format_user_admin_dict(row: tuple[Any, ...]) -> dict[str, Any]:
    (
        user_id,
        username,
        employee_id,
        full_name,
        email,
        requested_department,
        requested_branch,
        role,
        user_status,
        access_mode,
        can_view_dashboard,
        can_use_chatbot,
        allowed_branches_json,
        allowed_tables_json,
        hidden_columns_json,
        approved_by,
        approved_at,
        created_at,
        last_login_at,
    ) = row
    hidden_map = {tbl: list(cols) for tbl, cols in _parse_hidden_columns(hidden_columns_json)}
    clean_emp = str(employee_id or username).strip()
    role_str = str(role)
    branches = list(VALID_BRANCHES) if role_str == "admin" else list(_parse_allowed_branches(allowed_branches_json))
    return {
        "user_id": int(user_id),
        "username": str(username),
        "employee_id": clean_emp,
        "full_name": str(full_name or clean_emp),
        "email": str(email or ""),
        "requested_department": str(requested_department or "general"),
        "requested_branch": str(requested_branch or DEFAULT_BRANCH),
        "role": role_str,
        "status": str(user_status),
        "access_mode": str(access_mode or "selected"),
        "can_view_dashboard": bool(can_view_dashboard),
        "can_use_chatbot": bool(can_use_chatbot),
        "allowed_branches": branches,
        "allowed_tables": list(_parse_allowed_tables(allowed_tables_json)),
        "hidden_columns": hidden_map,
        "approved_by": str(approved_by) if approved_by else None,
        "approved_at": approved_at.isoformat() if isinstance(approved_at, datetime) else approved_at,
        "created_at": created_at.isoformat() if isinstance(created_at, datetime) else created_at,
        "last_login_at": last_login_at.isoformat() if isinstance(last_login_at, datetime) else last_login_at,
    }


def _load_admin_users() -> dict[str, dict[str, str]]:
    """Load bootstrap admin credentials from environment variables or UAT fallback."""
    admin_password = os.getenv("ADMIN_PASSWORD", "admin123")
    salt = "erp-salt-admin"
    return {
        "admin": {
            "username": "admin",
            "employee_id": "ADMIN",
            "role": "admin",
            "salt": salt,
            "password_hash": _hash_password(admin_password, salt),
        }
    }


ADMIN_USERS = _load_admin_users()


def ensure_bootstrap_admin(db_path: Path = DEFAULT_DB_PATH) -> None:
    """Ensure the primary bootstrap admin account exists in the DuckDB users table."""
    admin_password = os.getenv("ADMIN_PASSWORD", "admin123")
    salt = "erp-salt-admin"
    pwd_hash = _hash_password(admin_password, salt)

    with duckdb_connection(db_path, read_only=False) as conn:
        existing = conn.execute(
            "SELECT user_id, approved_by, password_hash FROM users WHERE LOWER(username) = 'admin';"
        ).fetchone()
        if not existing:
            conn.execute(
                """
                INSERT INTO users (
                    username, employee_id, full_name, email, requested_department, requested_branch,
                    role, status, access_mode, can_view_dashboard, can_use_chatbot,
                    allowed_branches_json, allowed_tables_json, hidden_columns_json,
                    password_salt, password_hash, approved_by, approved_at
                ) VALUES (
                    'admin', 'ADMIN', 'System Administrator', 'admin@alfacotec.local', 'management', 'both',
                    'admin', 'approved', 'all', TRUE, TRUE, ?, '[]', '{}',
                    ?, ?, 'system_env', CURRENT_TIMESTAMP
                );
                """,
                [json.dumps(list(VALID_BRANCHES)), salt, pwd_hash],
            )
        elif existing[1] == "system_env" and existing[2] != pwd_hash:
            conn.execute(
                """
                UPDATE users
                SET password_salt = ?, password_hash = ?
                WHERE user_id = ?;
                """,
                [salt, pwd_hash, existing[0]],
            )


def register_user(
    db_path: Path,
    *,
    full_name: str,
    employee_id: str | None = None,
    username: str | None = None,
    email: str,
    password: str,
    requested_department: str = "sales",
    requested_branch: str = DEFAULT_BRANCH,
) -> dict[str, Any]:
    """Create a pending registration using Employee ID (also stored as canonical registration ID)."""
    clean_name = re.sub(r"\s+", " ", (full_name or "").strip())
    if len(clean_name) < 2 or len(clean_name) > 80:
        raise ValueError("Full name must be between 2 and 80 characters.")

    raw_id = (employee_id if employee_id is not None else username) or ""
    clean_emp_id = re.sub(r"\s+", "", raw_id.strip()).upper()
    clean_username = clean_emp_id.lower()
    if (
        not re.fullmatch(r"[A-Z0-9_.-]{2,32}", clean_emp_id)
        or clean_username in {"admin", "public_viewer", "system"}
    ):
        raise ValueError("Employee ID must be 2-32 characters (letters, numbers, -, _, .) and not reserved.")

    clean_email = (email or "").strip().lower()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", clean_email) or len(clean_email) > 120:
        raise ValueError("Please enter a valid work email address.")

    validate_strong_password(password, label="Password")

    clean_dept = (requested_department or "sales").strip().lower()
    if clean_dept not in VALID_DEPARTMENTS:
        clean_dept = "general"

    raw_req_branch = (requested_branch or DEFAULT_BRANCH).strip().lower()
    if raw_req_branch == "both":
        clean_req_branch = "both"
    else:
        try:
            clean_req_branch = normalize_branch(raw_req_branch)
        except ValueError:
            clean_req_branch = DEFAULT_BRANCH

    ensure_bootstrap_admin(db_path)

    salt = secrets.token_hex(16)
    pwd_hash = _hash_password(password, salt)

    with duckdb_connection(db_path, read_only=False) as conn:
        dup_user = conn.execute(
            """
            SELECT username, employee_id, email
            FROM users
            WHERE LOWER(username) = ? OR LOWER(employee_id) = ? OR LOWER(email) = ?;
            """,
            [clean_username, clean_username, clean_email],
        ).fetchone()
        if dup_user:
            if str(dup_user[0]).lower() == clean_username or str(dup_user[1]).lower() == clean_username:
                raise ValueError(f"Employee ID '{clean_emp_id}' is already registered.")
            raise ValueError("This email address is already registered.")

        initial_branches = (
            list(VALID_BRANCHES) if clean_req_branch == "both" else [clean_req_branch]
        )
        conn.execute(
            """
            INSERT INTO users (
                username, employee_id, full_name, email, requested_department, requested_branch,
                role, status, access_mode, can_view_dashboard, can_use_chatbot,
                allowed_branches_json, allowed_tables_json, hidden_columns_json, password_salt, password_hash
            ) VALUES (?, ?, ?, ?, ?, ?, 'user', 'pending', 'selected', TRUE, TRUE, ?, '[]', '{}', ?, ?);
            """,
            [
                clean_username,
                clean_emp_id,
                clean_name,
                clean_email,
                clean_dept,
                clean_req_branch,
                json.dumps(initial_branches),
                salt,
                pwd_hash,
            ],
        )
        row = conn.execute(
            f"SELECT {USER_ADMIN_COLUMNS} FROM users WHERE LOWER(username) = ?;",
            [clean_username],
        ).fetchone()

    return _format_user_admin_dict(row)


def authenticate_user_with_status(
    identifier: str,
    password: str,
    db_path: Path = DEFAULT_DB_PATH,
) -> tuple[UserContext | None, int, str]:
    """Validate credentials by Employee ID, username, or email, enforcing Admin approval."""
    clean_id = (identifier or "").strip().lower()
    if not clean_id or not password:
        return None, status.HTTP_401_UNAUTHORIZED, "Invalid Employee ID / Email or password."

    ensure_bootstrap_admin(db_path)

    with duckdb_connection(db_path, read_only=False) as conn:
        row = conn.execute(
            f"""
            SELECT {USER_CONTEXT_COLUMNS}, password_salt, password_hash
            FROM users
            WHERE LOWER(employee_id) = ? OR LOWER(username) = ? OR LOWER(email) = ?
            LIMIT 1;
            """,
            [clean_id, clean_id, clean_id],
        ).fetchone()
        if not row:
            return None, status.HTTP_401_UNAUTHORIZED, "Invalid Employee ID / Email or password."

        salt = str(row[15])
        expected_hash = str(row[16])
        if not hmac.compare_digest(_hash_password(password, salt), expected_hash):
            return None, status.HTTP_401_UNAUTHORIZED, "Invalid Employee ID / Email or password."

        user_status = str(row[8]).lower()
        if user_status == "pending":
            return None, status.HTTP_403_FORBIDDEN, "Your Employee ID registration is awaiting Admin approval."
        if user_status == "rejected":
            return None, status.HTTP_403_FORBIDDEN, "Your registration request was declined by Admin."
        if user_status != "approved":
            return None, status.HTTP_403_FORBIDDEN, "Your account has been disabled by Admin."

        conn.execute(
            "UPDATE users SET last_login_at = CURRENT_TIMESTAMP WHERE user_id = ?;",
            [row[0]],
        )

    return _row_to_user_context(row), status.HTTP_200_OK, ""


def authenticate_user(
    username: str,
    password: str,
    db_path: Path = DEFAULT_DB_PATH,
) -> UserContext | None:
    """Validate approved user credentials and return UserContext if valid."""
    user, _code, _msg = authenticate_user_with_status(username, password, db_path=db_path)
    return user


def get_user_by_username(identifier: str, db_path: Path = DEFAULT_DB_PATH) -> UserContext | None:
    """Load the latest UserContext row from DuckDB by username or employee_id."""
    clean_id = (identifier or "").strip().lower()
    if not clean_id:
        return None
    with duckdb_connection(db_path, read_only=True) as conn:
        row = conn.execute(
            f"""
            SELECT {USER_CONTEXT_COLUMNS}
            FROM users
            WHERE LOWER(username) = ? OR LOWER(employee_id) = ?
            LIMIT 1;
            """,
            [clean_id, clean_id],
        ).fetchone()
    if not row:
        return None
    return _row_to_user_context(row)


def list_users(db_path: Path = DEFAULT_DB_PATH, status_filter: str | None = None) -> list[dict[str, Any]]:
    """Return all registered users (excluding password hashes) for Admin management."""
    ensure_bootstrap_admin(db_path)
    with duckdb_connection(db_path, read_only=True) as conn:
        if status_filter and status_filter.strip().lower() in VALID_USER_STATUSES:
            rows = conn.execute(
                f"""
                SELECT {USER_ADMIN_COLUMNS}
                FROM users
                WHERE LOWER(status) = ?
                ORDER BY CASE status WHEN 'pending' THEN 0 WHEN 'approved' THEN 1 ELSE 2 END, created_at DESC;
                """,
                [status_filter.strip().lower()],
            ).fetchall()
        else:
            rows = conn.execute(
                f"""
                SELECT {USER_ADMIN_COLUMNS}
                FROM users
                ORDER BY CASE status WHEN 'pending' THEN 0 WHEN 'approved' THEN 1 ELSE 2 END, created_at DESC;
                """
            ).fetchall()
    return [_format_user_admin_dict(r) for r in rows]


def update_user_permissions(
    db_path: Path,
    user_id: int,
    *,
    new_status: str | None = None,
    role: str | None = None,
    access_mode: str | None = None,
    allowed_branches: list[str] | None = None,
    allowed_tables: list[str] | None = None,
    hidden_columns: dict[str, list[str]] | None = None,
    can_view_dashboard: bool | None = None,
    can_use_chatbot: bool | None = None,
    new_password: str | None = None,
    actor_username: str = "admin",
) -> dict[str, Any]:
    """Update a user's approval status, allowed branches, allowed datasets, hidden columns, module flags, or password."""
    ensure_bootstrap_admin(db_path)

    with duckdb_connection(db_path, read_only=False) as conn:
        cur_row = conn.execute(
            f"SELECT {USER_CONTEXT_COLUMNS}, password_salt, password_hash, approved_by FROM users WHERE user_id = ?;",
            [user_id],
        ).fetchone()
        if not cur_row:
            raise LookupError("User not found.")

        target_username = str(cur_row[1]).lower()
        cur_role = str(cur_row[7])
        cur_status = str(cur_row[8])
        cur_mode = str(cur_row[9])
        cur_dash = bool(cur_row[10])
        cur_chat = bool(cur_row[11])
        cur_branches = list(_parse_allowed_branches(cur_row[12]))
        cur_tables = list(_parse_allowed_tables(cur_row[13]))
        cur_hidden = {tbl: list(cols) for tbl, cols in _parse_hidden_columns(cur_row[14])}
        cur_salt = str(cur_row[15])
        cur_hash = str(cur_row[16])
        cur_approved_by = cur_row[17]

        next_status = cur_status
        if new_status is not None:
            clean_st = new_status.strip().lower()
            if clean_st not in VALID_USER_STATUSES:
                raise ValueError(f"Invalid user status: {new_status}")
            if target_username == "admin" and clean_st != "approved":
                raise ValueError("Primary admin account cannot be disabled or suspended.")
            next_status = clean_st

        next_role = cur_role
        if role is not None:
            clean_role = role.strip().lower()
            if clean_role not in VALID_ROLES:
                raise ValueError(f"Invalid role: {role}")
            if target_username == "admin" and clean_role != "admin":
                raise ValueError("Primary admin role cannot be downgraded.")
            next_role = clean_role

        next_mode = cur_mode
        if access_mode is not None:
            clean_mode = access_mode.strip().lower()
            if clean_mode not in VALID_ACCESS_MODES:
                raise ValueError(f"Invalid access_mode: {access_mode}")
            next_mode = clean_mode
        if next_role == "admin":
            next_mode = "all"

        next_branches = cur_branches
        if allowed_branches is not None:
            cleaned_br: list[str] = []
            for b in allowed_branches:
                nb = normalize_branch(str(b))
                if nb in VALID_BRANCHES and nb not in cleaned_br:
                    cleaned_br.append(nb)
            next_branches = cleaned_br
        elif new_status == "approved" and cur_status in {"pending", "rejected"} and not cur_branches:
            next_branches = list(VALID_BRANCHES)
        if next_role == "admin":
            next_branches = list(VALID_BRANCHES)

        next_dash = cur_dash if can_view_dashboard is None else bool(can_view_dashboard)
        next_chat = cur_chat if can_use_chatbot is None else bool(can_use_chatbot)
        if next_role == "admin":
            next_dash = True
            next_chat = True

        next_tables = cur_tables
        if allowed_tables is not None:
            reg_rows = conn.execute("SELECT branch, table_name FROM dataset_registry;").fetchall()
            pair_map = {(str(br).lower(), str(tbl).lower()): f"{str(br).lower()}.{str(tbl)}" for br, tbl in reg_rows}
            unqual_map: dict[str, list[tuple[str, str]]] = {}
            for br, tbl in reg_rows:
                unqual_map.setdefault(str(tbl).lower(), []).append((str(br).lower(), str(tbl)))

            filtered: list[str] = []
            seen_tbl: set[str] = set()
            for t in allowed_tables:
                br_part, tbl_part = split_dataset_key(str(t))
                if not tbl_part:
                    continue
                if br_part is not None:
                    canon = pair_map.get((br_part, tbl_part))
                    if canon and canon.lower() not in seen_tbl:
                        seen_tbl.add(canon.lower())
                        filtered.append(canon)
                else:
                    matches = unqual_map.get(tbl_part, [])
                    if matches and tbl_part not in seen_tbl:
                        seen_tbl.add(tbl_part)
                        filtered.append(matches[0][1])
            next_tables = filtered

        next_hidden = cur_hidden
        if hidden_columns is not None:
            if next_mode == "selected":
                allowed_keys: set[str] = set()
                for t in next_tables:
                    br_p, tbl_p = split_dataset_key(t)
                    allowed_keys.add(tbl_p)
                    if br_p:
                        allowed_keys.add(f"{br_p}.{tbl_p}")
            else:
                allowed_keys = None
            next_hidden = {
                str(tbl).strip().lower(): list(cols)
                for tbl, cols in hidden_columns.items()
                if str(tbl).strip()
                and (
                    allowed_keys is None
                    or str(tbl).strip().lower() in allowed_keys
                    or split_dataset_key(str(tbl))[1] in allowed_keys
                )
            }

        next_salt = cur_salt
        next_hash = cur_hash
        next_approved_by = cur_approved_by
        if new_password is not None and new_password != "":
            validate_strong_password(new_password, label="New password")
            next_salt = secrets.token_hex(16)
            next_hash = _hash_password(new_password, next_salt)
            if target_username == "admin":
                next_approved_by = actor_username

        approved_clause = "approved_by = ?, approved_at = CURRENT_TIMESTAMP" if next_status == "approved" else "approved_by = ?, approved_at = approved_at"
        approver_val = actor_username if (next_status == "approved" and cur_approved_by in {None, ""}) else (next_approved_by or actor_username)
        if next_status == "approved" and new_status == "approved":
            approver_val = actor_username

        conn.execute(
            f"""
            UPDATE users
            SET role = ?,
                status = ?,
                access_mode = ?,
                can_view_dashboard = ?,
                can_use_chatbot = ?,
                allowed_branches_json = ?,
                allowed_tables_json = ?,
                hidden_columns_json = ?,
                password_salt = ?,
                password_hash = ?,
                {approved_clause}
            WHERE user_id = ?;
            """,
            [
                next_role,
                next_status,
                next_mode,
                next_dash,
                next_chat,
                json.dumps(next_branches),
                json.dumps(next_tables),
                _serialize_hidden_columns(next_hidden),
                next_salt,
                next_hash,
                approver_val,
                user_id,
            ],
        )

        updated = conn.execute(
            f"SELECT {USER_ADMIN_COLUMNS} FROM users WHERE user_id = ?;",
            [user_id],
        ).fetchone()

    return _format_user_admin_dict(updated)


def delete_user_account(
    db_path: Path,
    user_id: int,
    *,
    actor_username: str = "admin",
) -> dict[str, Any]:
    """Permanently delete a non-primary user account so their active tokens and login access end immediately."""
    ensure_bootstrap_admin(db_path)

    with duckdb_connection(db_path, read_only=False) as conn:
        cur_row = conn.execute(
            f"SELECT {USER_ADMIN_COLUMNS} FROM users WHERE user_id = ?;",
            [user_id],
        ).fetchone()
        if not cur_row:
            raise LookupError("User not found.")

        target_info = _format_user_admin_dict(cur_row)
        target_username = target_info["username"].lower()
        actor_clean = (actor_username or "").strip().lower()

        if target_username == "admin":
            raise ValueError("Primary admin account cannot be deleted.")
        if target_username == actor_clean:
            raise ValueError("You cannot delete your own currently logged-in account.")
        if target_info["role"] == "admin" and target_info["status"] == "approved":
            remaining_admins = conn.execute(
                "SELECT COUNT(*) FROM users WHERE role = 'admin' AND status = 'approved' AND user_id != ?;",
                [user_id],
            ).fetchone()[0]
            if int(remaining_admins or 0) < 1:
                raise ValueError("Cannot delete the last remaining active admin account.")

        conn.execute("DELETE FROM users WHERE user_id = ?;", [user_id])

    return target_info


def create_access_token(user: UserContext, expires_minutes: int = JWT_EXPIRE_MINUTES) -> str:
    """Generate a signed HS256 JWT token for an authenticated user."""
    now = datetime.now(timezone.utc)
    payload: dict[str, Any] = {
        "sub": user.username,
        "emp": user.employee_id or user.username,
        "role": user.role,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=expires_minutes)).timestamp()),
    }
    if user.user_id is not None:
        payload["uid"] = user.user_id
    return jwt.encode(payload, JWT_SECRET_KEY, algorithm=JWT_ALGORITHM)


def decode_access_token(token: str) -> UserContext:
    """Decode and validate a JWT token, raising HTTP 401 on failure."""
    try:
        payload = jwt.decode(token, JWT_SECRET_KEY, algorithms=[JWT_ALGORITHM])
        username = payload.get("sub")
        role = payload.get("role")
        uid = payload.get("uid")
        emp = payload.get("emp") or username
        if not username or not role:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid authentication token payload.",
            )
        return UserContext(
            username=str(username),
            employee_id=str(emp),
            role=str(role),
            user_id=int(uid) if uid is not None else None,
        )
    except jwt.ExpiredSignatureError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication token has expired.",
        ) from exc
    except jwt.InvalidTokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication token.",
        ) from exc


def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Security(bearer_scheme),
) -> UserContext:
    """Require a valid Bearer JWT and verify live approved status & permissions from DuckDB."""
    if not credentials or not credentials.credentials or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required. Please sign in.",
        )
    token = credentials.credentials.strip()
    if token.lower() in {"", "null", "undefined", "none"}:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required. Please sign in.",
        )

    decoded = decode_access_token(token)
    db_path = getattr(request.app.state, "db_path", DEFAULT_DB_PATH)

    live_user = get_user_by_username(decoded.username, db_path=db_path)
    if live_user is None and decoded.username.lower() == "admin":
        ensure_bootstrap_admin(db_path)
        live_user = get_user_by_username(decoded.username, db_path=db_path)
    if live_user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account not found. Please sign in again.",
        )
    if live_user.status != "approved":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your account is disabled or awaiting Admin approval.",
        )
    return live_user


def require_admin(current_user: UserContext = Depends(get_current_user)) -> UserContext:
    """FastAPI dependency restricting access strictly to the authenticated admin role."""
    if current_user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin role is required for this operation.",
        )
    return current_user


def require_dashboard_access(current_user: UserContext = Depends(get_current_user)) -> UserContext:
    """Require Dashboard permission approved by Admin."""
    if current_user.role != "admin" and not current_user.can_view_dashboard:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Dashboard access is not enabled for your account.",
        )
    return current_user


def require_chatbot_access(current_user: UserContext = Depends(get_current_user)) -> UserContext:
    """Require Chatbot permission approved by Admin."""
    if current_user.role != "admin" and not current_user.can_use_chatbot:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Chatbot access is not enabled for your account.",
        )
    return current_user


def _infer_department_bucket(department: str, table_name: str) -> str | None:
    """Map an arbitrary department/table label to store, purchase, or sales."""
    combined = f"{department} {table_name}".lower()
    for bucket, keywords in DEPARTMENT_KEYWORDS.items():
        if any(kw in combined for kw in keywords):
            return bucket
    return None


def require_branch_access(user: UserContext, branch: str | None) -> str:
    """Validate branch ID and enforce per-branch RBAC for non-admin users."""
    try:
        clean_branch = normalize_branch(branch)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    if user.role != "admin" and clean_branch not in user.allowed_branches:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"You do not have access to the '{get_branch_display_name(clean_branch)}' branch.",
        )
    return clean_branch


def get_allowed_tables(
    role_or_user: str | UserContext,
    db_path: Path = DEFAULT_DB_PATH,
    branch: str | None = None,
) -> list[str]:
    """Return active table names from dataset_registry approved for the user or role (optionally filtered by branch)."""
    clean_branch = normalize_branch(branch, allow_legacy=True) if branch is not None else None
    with duckdb_connection(db_path, read_only=True) as conn:
        if clean_branch is not None:
            rows = conn.execute(
                "SELECT branch, table_name, department FROM dataset_registry WHERE branch = ? ORDER BY department, table_name;",
                [clean_branch],
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT branch, table_name, department FROM dataset_registry ORDER BY branch, department, table_name;"
            ).fetchall()

    if isinstance(role_or_user, UserContext):
        if role_or_user.status != "approved":
            return []
        if role_or_user.role != "admin":
            if clean_branch is not None and clean_branch not in role_or_user.allowed_branches:
                return []
            rows = [
                r for r in rows
                if str(r[0]) in role_or_user.allowed_branches or str(r[0]) == LEGACY_BRANCH
            ]
        if role_or_user.role == "admin" or role_or_user.access_mode == "all":
            return list(dict.fromkeys(str(row[1]) for row in rows))
        allowed_set = {t.strip().lower() for t in role_or_user.allowed_tables}
        matched: list[str] = []
        for br, tbl, _dept in rows:
            qual_key = f"{str(br).lower()}.{str(tbl).lower()}"
            if qual_key in allowed_set or str(tbl).lower() in allowed_set:
                if str(tbl) not in matched:
                    matched.append(str(tbl))
        return matched

    role = str(role_or_user)
    if role not in ROLE_PERMITTED_BUCKETS:
        return []
    permitted_buckets = ROLE_PERMITTED_BUCKETS[role]
    if permitted_buckets is None:
        return list(dict.fromkeys(str(row[1]) for row in rows))

    allowed: list[str] = []
    for _br, table_name, department in rows:
        bucket = _infer_department_bucket(department, table_name)
        if bucket in permitted_buckets and table_name not in allowed:
            allowed.append(table_name)
    return allowed


def get_allowed_dataset_keys(
    user: UserContext,
    db_path: Path = DEFAULT_DB_PATH,
) -> list[str]:
    """Return canonical 'branch.table_name' keys approved for the user across all permitted branches."""
    if user.status != "approved":
        return []
    with duckdb_connection(db_path, read_only=True) as conn:
        rows = conn.execute(
            "SELECT branch, table_name FROM dataset_registry ORDER BY branch, department, table_name;"
        ).fetchall()

    allowed_set = {t.strip().lower() for t in user.allowed_tables}
    keys: list[str] = []
    for br, tbl in rows:
        br_str = str(br)
        tbl_str = str(tbl)
        if user.role != "admin" and br_str not in user.allowed_branches and br_str != LEGACY_BRANCH:
            continue
        qual = f"{br_str}.{tbl_str}"
        if user.role == "admin" or user.access_mode == "all":
            keys.append(qual)
        elif qual.lower() in allowed_set or tbl_str.lower() in allowed_set:
            keys.append(qual)
    return keys


# ---------------------------------------------------------------------------
# External 3rd-Party ERP Integration API Keys (Case B Push Authentication)
# ---------------------------------------------------------------------------

VALID_API_ENVS = {"sandbox", "production"}
VALID_API_CLIENT_STATUSES = {"active", "revoked"}


@dataclass(frozen=True)
class ApiClientContext:
    """Authenticated 3rd-party ERP service client (Sandbox or Production push)."""

    client_id: int
    client_name: str
    environment: str
    key_prefix: str
    status: str


def _hash_api_key(raw_key: str) -> str:
    return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()


def _format_api_client_row(row: tuple[Any, ...]) -> dict[str, Any]:
    (
        client_id,
        client_name,
        environment,
        key_prefix,
        client_status,
        created_by,
        last_used_at,
        total_pushes,
        created_at,
    ) = row
    return {
        "client_id": int(client_id),
        "client_name": str(client_name),
        "environment": str(environment),
        "key_prefix": str(key_prefix),
        "status": str(client_status),
        "created_by": str(created_by or "admin"),
        "last_used_at": last_used_at.isoformat() if isinstance(last_used_at, datetime) else last_used_at,
        "total_pushes": int(total_pushes or 0),
        "created_at": created_at.isoformat() if isinstance(created_at, datetime) else created_at,
    }


def create_api_client_key(
    db_path: Path,
    *,
    client_name: str,
    environment: str = "sandbox",
    created_by: str = "admin",
) -> dict[str, Any]:
    """Generate a new Sandbox or Production API key (plaintext returned once only)."""
    clean_name = re.sub(r"\s+", " ", (client_name or "").strip())
    if len(clean_name) < 2 or len(clean_name) > 80:
        raise ValueError("Client name must be between 2 and 80 characters.")

    clean_env = (environment or "sandbox").strip().lower()
    if clean_env not in VALID_API_ENVS:
        raise ValueError("Environment must be 'sandbox' or 'production'.")

    prefix_tag = "aci_sbx_" if clean_env == "sandbox" else "aci_prd_"
    raw_key = f"{prefix_tag}{secrets.token_urlsafe(24)}"
    key_prefix = f"{raw_key[:14]}..."
    key_hash = _hash_api_key(raw_key)

    with duckdb_connection(db_path, read_only=False) as conn:
        conn.execute(
            """
            INSERT INTO api_clients (
                client_name, environment, key_prefix, key_hash, status, created_by
            ) VALUES (?, ?, ?, ?, 'active', ?);
            """,
            [clean_name, clean_env, key_prefix, key_hash, created_by],
        )
        row = conn.execute(
            """
            SELECT client_id, client_name, environment, key_prefix, status,
                   created_by, last_used_at, total_pushes, created_at
            FROM api_clients
            WHERE key_hash = ?;
            """,
            [key_hash],
        ).fetchone()

    info = _format_api_client_row(row)
    info["api_key"] = raw_key
    return info


def list_api_clients(db_path: Path = DEFAULT_DB_PATH) -> list[dict[str, Any]]:
    """List all generated API client keys without exposing secret key hashes."""
    with duckdb_connection(db_path, read_only=True) as conn:
        rows = conn.execute(
            """
            SELECT client_id, client_name, environment, key_prefix, status,
                   created_by, last_used_at, total_pushes, created_at
            FROM api_clients
            ORDER BY created_at DESC;
            """
        ).fetchall()
    return [_format_api_client_row(r) for r in rows]


def update_api_client_status(
    db_path: Path,
    client_id: int,
    new_status: str,
) -> dict[str, Any]:
    """Activate or revoke an external ERP integration API key."""
    clean_st = (new_status or "").strip().lower()
    if clean_st not in VALID_API_CLIENT_STATUSES:
        raise ValueError("Status must be 'active' or 'revoked'.")

    with duckdb_connection(db_path, read_only=False) as conn:
        cur = conn.execute(
            "SELECT client_id FROM api_clients WHERE client_id = ?;",
            [client_id],
        ).fetchone()
        if not cur:
            raise LookupError("API client not found.")

        conn.execute(
            "UPDATE api_clients SET status = ? WHERE client_id = ?;",
            [clean_st, client_id],
        )
        row = conn.execute(
            """
            SELECT client_id, client_name, environment, key_prefix, status,
                   created_by, last_used_at, total_pushes, created_at
            FROM api_clients WHERE client_id = ?;
            """,
            [client_id],
        ).fetchone()
    return _format_api_client_row(row)


def record_api_client_push(db_path: Path, client_id: int) -> None:
    """Record a successful ERP push timestamp and count."""
    with duckdb_connection(db_path, read_only=False) as conn:
        conn.execute(
            """
            UPDATE api_clients
            SET total_pushes = COALESCE(total_pushes, 0) + 1,
                last_used_at = CURRENT_TIMESTAMP
            WHERE client_id = ?;
            """,
            [client_id],
        )


def require_api_client(request: Request) -> ApiClientContext:
    """Authenticate 3rd-party ERP push requests using X-API-Key or Bearer API key."""
    raw_key = (request.headers.get("X-API-Key") or "").strip()
    if not raw_key:
        auth_hdr = (request.headers.get("Authorization") or "").strip()
        if auth_hdr.lower().startswith("bearer "):
            raw_key = auth_hdr[7:].strip()

    if not raw_key:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing X-API-Key header for ERP integration.",
        )

    db_path = getattr(request.app.state, "db_path", DEFAULT_DB_PATH)
    key_hash = _hash_api_key(raw_key)

    with duckdb_connection(db_path, read_only=True) as conn:
        row = conn.execute(
            """
            SELECT client_id, client_name, environment, key_prefix, status
            FROM api_clients
            WHERE key_hash = ?
            LIMIT 1;
            """,
            [key_hash],
        ).fetchone()

    if not row:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid ERP integration API key.",
        )

    client = ApiClientContext(
        client_id=int(row[0]),
        client_name=str(row[1]),
        environment=str(row[2]),
        key_prefix=str(row[3]),
        status=str(row[4]),
    )
    if client.status != "active":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This ERP integration API key has been revoked.",
        )
    return client

