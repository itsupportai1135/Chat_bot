import React, { useCallback, useEffect, useState } from "react";
import {
  Ban,
  BarChart3,
  Bot,
  Building2,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Database,
  EyeOff,
  Factory,
  KeyRound,
  Loader2,
  RefreshCw,
  Shield,
  SlidersHorizontal,
  Trash2,
  UserCheck,
  UserX,
  Users
} from "lucide-react";
import { api } from "../api/client";
import { BRANCH_ALFA, BRANCH_LIST, getBranchMeta } from "../constants/branches";
import { useAuth } from "../context/AuthContext";

const FINANCIAL_COL_REGEX = /(rate|price|amount|amt|total|subtotal|grand|tax|gst|cgst|sgst|igst|gstin|cost|value|sale|revenue|discount|margin|profit)/i;

function datasetKeyOf(ds = {}) {
  return ds.dataset_key || `${ds.branch || BRANCH_ALFA}.${ds.table_name}`;
}

function matchDatasetsByDepartment(datasets = [], dept = "", allowedBranches = null) {
  const scoped = Array.isArray(allowedBranches)
    ? datasets.filter((d) => allowedBranches.includes(d.branch || BRANCH_ALFA))
    : datasets;
  const dl = String(dept || "").toLowerCase();
  if (!dl || dl === "management") return scoped.map((d) => datasetKeyOf(d));
  const kwMap = {
    sales: ["sales", "dispatch", "order", "customer", "invoice", "bill"],
    purchase: ["purchase", "procurement", "po", "vendor", "mrn", "grn"],
    store: ["store", "inventory", "warehouse", "stock"],
    production: ["production", "quality", "rejection", "shift"],
    accounts: ["sales", "purchase", "account", "gst", "invoice"]
  };
  const keys = kwMap[dl] || [dl];
  return scoped
    .filter((d) => {
      const text = `${d.department || ""} ${d.table_name || ""}`.toLowerCase();
      return keys.some((k) => text.includes(k));
    })
    .map((d) => datasetKeyOf(d));
}

const STATUS_BADGE = {
  approved: "bg-emerald-50 text-emerald-700 border-emerald-200",
  pending: "bg-amber-50 text-amber-800 border-amber-200",
  rejected: "bg-rose-50 text-rose-700 border-rose-200",
  disabled: "bg-slate-100 text-slate-600 border-slate-200"
};

export default function UserAccessManager({ datasetsRefreshKey = 0, theme }) {
  const { user: currentUser } = useAuth();
  const [users, setUsers] = useState([]);
  const [availableDatasets, setAvailableDatasets] = useState([]);
  const [pendingCount, setPendingCount] = useState(0);
  const [loading, setLoading] = useState(true);
  const [filterStatus, setFilterStatus] = useState("all");
  const [statusMsg, setStatusMsg] = useState({ type: "", text: "" });

  // Editor state for Approve / Edit Permissions
  const [editingUser, setEditingUser] = useState(null);
  const [draft, setDraft] = useState(null);
  const [expandedColTable, setExpandedColTable] = useState(null);
  const [savingUser, setSavingUser] = useState(false);

  // Password reset draft & delete state
  const [resetTargetId, setResetTargetId] = useState(null);
  const [resetPassword, setResetPassword] = useState("");
  const [savingReset, setSavingReset] = useState(false);
  const [deletingUserId, setDeletingUserId] = useState(null);

  const loadUsers = useCallback(async () => {
    setLoading(true);
    try {
      const res = await api.getAdminUsers();
      setUsers(res.users || []);
      setPendingCount(res.pending_count || 0);
      setAvailableDatasets(res.available_datasets || []);
    } catch (err) {
      setStatusMsg({ type: "error", text: err.message || "Failed to load users." });
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadUsers();
  }, [loadUsers, datasetsRefreshKey]);

  function openEditor(u) {
    const isPending = u.status === "pending" || u.status === "rejected";
    const initialBranches =
      Array.isArray(u.allowed_branches) && u.allowed_branches.length > 0
        ? [...u.allowed_branches]
        : u.requested_branch === "both"
        ? BRANCH_LIST.map((b) => b.id)
        : u.requested_branch && BRANCH_LIST.some((b) => b.id === u.requested_branch)
        ? [u.requested_branch]
        : BRANCH_LIST.map((b) => b.id);

    const existingNormalizedTables = (u.allowed_tables || []).map((t) => {
      if (String(t).includes(".")) return t;
      const found = availableDatasets.find((d) => d.table_name === t);
      return found ? datasetKeyOf(found) : t;
    });

    const defaultTables =
      isPending && existingNormalizedTables.length === 0
        ? matchDatasetsByDepartment(availableDatasets, u.requested_department, initialBranches)
        : existingNormalizedTables;

    setEditingUser(u);
    setExpandedColTable(null);
    setDraft({
      role: u.role || "user",
      access_mode: u.role === "admin" ? "all" : u.access_mode || "selected",
      can_view_dashboard: u.can_view_dashboard !== false,
      can_use_chatbot: u.can_use_chatbot !== false,
      allowed_branches: initialBranches,
      allowed_tables: defaultTables,
      hidden_columns: { ...(u.hidden_columns || {}) }
    });
    setStatusMsg({ type: "", text: "" });
  }

  function closeEditor() {
    setEditingUser(null);
    setDraft(null);
    setExpandedColTable(null);
  }

  function toggleBranch(branchId) {
    setDraft((prev) => {
      if (!prev) return prev;
      const exists = prev.allowed_branches.includes(branchId);
      const nextBranches = exists
        ? prev.allowed_branches.filter((b) => b !== branchId)
        : [...prev.allowed_branches, branchId];
      const nextTables = exists
        ? prev.allowed_tables.filter((t) => !String(t).startsWith(`${branchId}.`))
        : prev.allowed_tables;
      return { ...prev, allowed_branches: nextBranches, allowed_tables: nextTables };
    });
  }

  function toggleTable(ds) {
    const key = datasetKeyOf(ds);
    const br = ds.branch || BRANCH_ALFA;
    setDraft((prev) => {
      if (!prev) return prev;
      const exists = prev.allowed_tables.includes(key) || prev.allowed_tables.includes(ds.table_name);
      const nextTables = exists
        ? prev.allowed_tables.filter((t) => t !== key && t !== ds.table_name)
        : [...prev.allowed_tables, key];
      const nextBranches =
        !exists && !prev.allowed_branches.includes(br)
          ? [...prev.allowed_branches, br]
          : prev.allowed_branches;
      return { ...prev, allowed_branches: nextBranches, allowed_tables: nextTables };
    });
  }

  function toggleHiddenColumn(dsKey, colName) {
    const tblKey = dsKey.toLowerCase();
    const colKey = colName.toLowerCase();
    setDraft((prev) => {
      if (!prev) return prev;
      const cur = prev.hidden_columns[tblKey] || [];
      const nextCols = cur.includes(colKey) ? cur.filter((c) => c !== colKey) : [...cur, colKey];
      const nextMap = { ...prev.hidden_columns };
      if (nextCols.length > 0) nextMap[tblKey] = nextCols;
      else delete nextMap[tblKey];
      return { ...prev, hidden_columns: nextMap };
    });
  }

  function hideFinancialColsForTable(ds) {
    const tblKey = datasetKeyOf(ds).toLowerCase();
    const finCols = (ds.columns || []).filter((c) => FINANCIAL_COL_REGEX.test(c)).map((c) => c.toLowerCase());
    setDraft((prev) => ({
      ...prev,
      hidden_columns: { ...prev.hidden_columns, [tblKey]: finCols }
    }));
  }

  async function handleSavePermissions(e) {
    e.preventDefault();
    if (!editingUser || !draft) return;
    setSavingUser(true);
    setStatusMsg({ type: "", text: "" });
    try {
      const payload = {
        role: draft.role,
        access_mode: draft.role === "admin" ? "all" : draft.access_mode,
        can_view_dashboard: draft.role === "admin" ? true : draft.can_view_dashboard,
        can_use_chatbot: draft.role === "admin" ? true : draft.can_use_chatbot,
        allowed_branches: draft.role === "admin" ? BRANCH_LIST.map((b) => b.id) : draft.allowed_branches,
        allowed_tables: draft.allowed_tables,
        hidden_columns: draft.hidden_columns
      };

      const needsApprove = editingUser.status === "pending" || editingUser.status === "rejected";
      const empLabel = editingUser.employee_id || editingUser.username;
      if (needsApprove) {
        await api.approveUser(editingUser.user_id, payload);
        setStatusMsg({
          type: "success",
          text: `Employee ID ${empLabel} approved with ${payload.access_mode === "all" ? "full" : payload.allowed_tables.length} dataset access.`
        });
      } else {
        await api.updateUser(editingUser.user_id, payload);
        setStatusMsg({
          type: "success",
          text: `Updated live Dashboard & Chatbot permissions for ${empLabel}.`
        });
      }
      closeEditor();
      await loadUsers();
    } catch (err) {
      setStatusMsg({ type: "error", text: err.message || "Failed to save permissions." });
    } finally {
      setSavingUser(false);
    }
  }

  async function handleReject(u) {
    const empLabel = u.employee_id || u.username;
    if (!window.confirm(`Reject registration for Employee ID ${empLabel}?`)) return;
    try {
      await api.rejectUser(u.user_id);
      setStatusMsg({ type: "success", text: `Registration rejected for Employee ID ${empLabel}.` });
      if (editingUser?.user_id === u.user_id) closeEditor();
      await loadUsers();
    } catch (err) {
      setStatusMsg({ type: "error", text: err.message || "Reject failed." });
    }
  }

  async function handleToggleStatus(u) {
    const nextStatus = u.status === "approved" ? "disabled" : "approved";
    const actionLabel = nextStatus === "disabled" ? "disable" : "re-enable";
    const empLabel = u.employee_id || u.username;
    if (!window.confirm(`Are you sure you want to ${actionLabel} Employee ID ${empLabel}?`)) return;
    try {
      await api.updateUser(u.user_id, { status: nextStatus });
      setStatusMsg({ type: "success", text: `Employee ID ${empLabel} marked as ${nextStatus}.` });
      await loadUsers();
    } catch (err) {
      setStatusMsg({ type: "error", text: err.message || "Status update failed." });
    }
  }

  async function handleResetPassword(userId) {
    if (resetPassword.length < 8) {
      setStatusMsg({ type: "error", text: "New password must be at least 8 characters." });
      return;
    }
    setSavingReset(true);
    try {
      await api.updateUser(userId, { new_password: resetPassword });
      setResetTargetId(null);
      setResetPassword("");
      setStatusMsg({ type: "success", text: "User password updated successfully." });
    } catch (err) {
      setStatusMsg({ type: "error", text: err.message || "Password reset failed." });
    } finally {
      setSavingReset(false);
    }
  }

  async function handleDeleteUser(u) {
    const empLabel = u.employee_id || u.username;
    const confirmed = window.confirm(
      `Permanently delete ${u.full_name} (ID: ${empLabel})?\n\nTheir Dashboard and AI Chatbot access will be revoked immediately and they will not be able to sign in.`
    );
    if (!confirmed) return;
    setDeletingUserId(u.user_id);
    setStatusMsg({ type: "", text: "" });
    try {
      await api.deleteUser(u.user_id);
      if (editingUser?.user_id === u.user_id) closeEditor();
      if (resetTargetId === u.user_id) {
        setResetTargetId(null);
        setResetPassword("");
      }
      setStatusMsg({
        type: "success",
        text: `User ${u.full_name} (ID: ${empLabel}) permanently deleted and access revoked.`
      });
      await loadUsers();
    } catch (err) {
      setStatusMsg({ type: "error", text: err.message || "Failed to delete user." });
    } finally {
      setDeletingUserId(null);
    }
  }

  const visibleUsers = users.filter((u) => filterStatus === "all" || u.status === filterStatus);

  return (
    <div className="bg-white border border-slate-200 rounded-2xl p-5 sm:p-6 shadow-xs space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-base font-bold text-slate-900 flex items-center gap-2">
            <Users className="w-5 h-5 text-blue-600" />
            User Approvals &amp; Information Permissions
            {pendingCount > 0 && (
              <span className="px-2.5 py-0.5 rounded-full text-xs font-bold bg-amber-100 text-amber-900 border border-amber-200">
                {pendingCount} Pending
              </span>
            )}
          </h2>
          <p className="text-xs text-slate-500">
            Admin decides exact datasets, sensitive column visibility, and Dashboard/Chatbot modules for every user.
          </p>
        </div>

        <div className="flex items-center gap-2">
          <div className="inline-flex rounded-xl bg-slate-100 p-1 text-xs font-semibold">
            {["all", "pending", "approved", "disabled", "rejected"].map((st) => (
              <button
                key={st}
                type="button"
                onClick={() => setFilterStatus(st)}
                className={`px-2.5 py-1 rounded-lg capitalize transition ${
                  filterStatus === st ? "bg-white text-slate-900 shadow-xs" : "text-slate-600 hover:text-slate-900"
                }`}
              >
                {st}
              </button>
            ))}
          </div>
          <button
            type="button"
            onClick={loadUsers}
            className="p-2 rounded-xl border border-slate-200 text-slate-600 hover:bg-slate-50"
            title="Refresh users"
          >
            <RefreshCw className={`w-4 h-4 ${loading ? "animate-spin" : ""}`} />
          </button>
        </div>
      </div>

      {statusMsg.text && (
        <div
          className={`text-xs font-medium px-3 py-2.5 rounded-xl border ${
            statusMsg.type === "error"
              ? "bg-rose-50 border-rose-200 text-rose-700"
              : "bg-emerald-50 border-emerald-200 text-emerald-800"
          }`}
        >
          {statusMsg.text}
        </div>
      )}

      {/* Permission Editor Drawer / Panel */}
      {editingUser && draft && (
        <form
          onSubmit={handleSavePermissions}
          className="border-2 border-blue-200 bg-blue-50/40 rounded-2xl p-4 sm:p-5 space-y-4"
        >
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-blue-100 pb-3">
            <div>
              <div className="text-sm font-bold text-slate-900">
                Configure Access: {editingUser.full_name} (ID: {editingUser.employee_id || editingUser.username})
              </div>
              <div className="text-xs text-slate-500">
                {editingUser.email} • Requested Dept:{" "}
                <span className="font-semibold uppercase text-slate-700">{editingUser.requested_department}</span>
                {" • "}Requested Branch:{" "}
                <span className="font-semibold text-slate-700">
                  {editingUser.requested_branch === "both"
                    ? "Both Branches"
                    : getBranchMeta(editingUser.requested_branch).name}
                </span>
              </div>
            </div>
            <button
              type="button"
              onClick={closeEditor}
              className="text-xs font-semibold text-slate-500 hover:text-slate-800 px-2.5 py-1 rounded-lg hover:bg-white"
            >
              Cancel
            </button>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            {/* Role */}
            <div className="bg-white border border-slate-200 rounded-xl p-3 space-y-2">
              <label className="text-xs font-bold text-slate-700 flex items-center gap-1.5">
                <Shield className="w-3.5 h-3.5 text-blue-600" />
                Account Role
              </label>
              <select
                value={draft.role}
                disabled={editingUser.username === "admin"}
                onChange={(e) =>
                  setDraft((prev) => ({
                    ...prev,
                    role: e.target.value,
                    access_mode: e.target.value === "admin" ? "all" : prev.access_mode
                  }))
                }
                className="w-full px-3 py-2 rounded-lg border border-slate-200 text-xs font-medium bg-white"
              >
                <option value="user">Standard User (Admin-Scoped Data)</option>
                <option value="admin">Administrator (Full Control)</option>
              </select>
            </div>

            {/* Modules */}
            <div className="bg-white border border-slate-200 rounded-xl p-3 space-y-2">
              <div className="text-xs font-bold text-slate-700 flex items-center gap-1.5">
                <SlidersHorizontal className="w-3.5 h-3.5 text-teal-600" />
                Allowed Modules
              </div>
              <div className="flex flex-wrap gap-3 pt-1">
                <label className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-700 cursor-pointer">
                  <input
                    type="checkbox"
                    disabled={draft.role === "admin"}
                    checked={draft.role === "admin" ? true : draft.can_view_dashboard}
                    onChange={(e) => setDraft((p) => ({ ...p, can_view_dashboard: e.target.checked }))}
                    className="rounded border-slate-300 text-blue-600"
                  />
                  <BarChart3 className="w-3.5 h-3.5 text-blue-600" />
                  Dashboard
                </label>
                <label className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-700 cursor-pointer">
                  <input
                    type="checkbox"
                    disabled={draft.role === "admin"}
                    checked={draft.role === "admin" ? true : draft.can_use_chatbot}
                    onChange={(e) => setDraft((p) => ({ ...p, can_use_chatbot: e.target.checked }))}
                    className="rounded border-slate-300 text-blue-600"
                  />
                  <Bot className="w-3.5 h-3.5 text-teal-600" />
                  ERP Chatbot
                </label>
              </div>
            </div>

            {/* Access Scope Mode */}
            <div className="bg-white border border-slate-200 rounded-xl p-3 space-y-2">
              <div className="text-xs font-bold text-slate-700 flex items-center gap-1.5">
                <Database className="w-3.5 h-3.5 text-indigo-600" />
                Information Scope
              </div>
              <div className="flex gap-2">
                <button
                  type="button"
                  disabled={draft.role === "admin"}
                  onClick={() => setDraft((p) => ({ ...p, access_mode: "selected" }))}
                  className={`flex-1 py-1.5 px-2 rounded-lg text-[11px] font-semibold border transition ${
                    draft.access_mode === "selected" && draft.role !== "admin"
                      ? "bg-blue-600 text-white border-blue-600"
                      : "bg-slate-50 text-slate-600 border-slate-200"
                  }`}
                >
                  Selected Only
                </button>
                <button
                  type="button"
                  onClick={() => setDraft((p) => ({ ...p, access_mode: "all" }))}
                  className={`flex-1 py-1.5 px-2 rounded-lg text-[11px] font-semibold border transition ${
                    draft.access_mode === "all" || draft.role === "admin"
                      ? "bg-emerald-600 text-white border-emerald-600"
                      : "bg-slate-50 text-slate-600 border-slate-200"
                  }`}
                >
                  All Datasets
                </button>
              </div>
            </div>
          </div>

          {draft.role !== "admin" && (
            <div className="bg-white border border-slate-200 rounded-xl p-3.5 space-y-2.5">
              <div className="text-xs font-bold text-slate-800">
                Allowed Company Branches ({draft.allowed_branches.length} of {BRANCH_LIST.length} enabled)
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                {BRANCH_LIST.map((b) => {
                  const checked = draft.allowed_branches.includes(b.id);
                  return (
                    <label
                      key={b.id}
                      className={`flex items-center justify-between gap-2 px-3 py-2.5 rounded-xl border cursor-pointer transition text-xs font-semibold ${
                        checked ? b.badgeClass : "bg-slate-50 border-slate-200 text-slate-600"
                      }`}
                    >
                      <span className="inline-flex items-center gap-2">
                        <input
                          type="checkbox"
                          checked={checked}
                          onChange={() => toggleBranch(b.id)}
                          className="rounded border-slate-300 text-blue-600"
                        />
                        {b.id === BRANCH_ALFA ? <Factory className="w-3.5 h-3.5" /> : <Building2 className="w-3.5 h-3.5" />}
                        <span>{b.name}</span>
                      </span>
                      <span className="text-[10px] opacity-75">{b.schema}</span>
                    </label>
                  );
                })}
              </div>
            </div>
          )}

          {draft.role !== "admin" && draft.access_mode === "selected" && (
            <div className="bg-white border border-slate-200 rounded-xl p-3.5 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="text-xs font-bold text-slate-800">
                  Approved Datasets ({draft.allowed_tables.length} / {availableDatasets.length} selected)
                </div>
                <div className="flex flex-wrap gap-1.5 text-[11px]">
                  <button
                    type="button"
                    onClick={() =>
                      setDraft((p) => ({
                        ...p,
                        allowed_tables: matchDatasetsByDepartment(
                          availableDatasets,
                          editingUser.requested_department,
                          p.allowed_branches
                        )
                      }))
                    }
                    className="px-2.5 py-1 rounded-lg bg-blue-50 hover:bg-blue-100 text-blue-700 font-semibold"
                  >
                    Match {editingUser.requested_department}
                  </button>
                  <button
                    type="button"
                    onClick={() =>
                      setDraft((p) => ({
                        ...p,
                        allowed_tables: availableDatasets
                          .filter((d) => p.allowed_branches.includes(d.branch || BRANCH_ALFA))
                          .map((d) => datasetKeyOf(d))
                      }))
                    }
                    className="px-2.5 py-1 rounded-lg bg-slate-100 hover:bg-slate-200 text-slate-700 font-semibold"
                  >
                    Select All in Branch
                  </button>
                  <button
                    type="button"
                    onClick={() => setDraft((p) => ({ ...p, allowed_tables: [], hidden_columns: {} }))}
                    className="px-2.5 py-1 rounded-lg bg-slate-100 hover:bg-slate-200 text-slate-700 font-semibold"
                  >
                    Clear
                  </button>
                </div>
              </div>

              {availableDatasets.length === 0 ? (
                <div className="text-xs text-slate-400">No live ERP datasets synced yet.</div>
              ) : (
                <div className="space-y-3">
                  {BRANCH_LIST.map((b) => {
                    const branchDatasets = availableDatasets.filter((d) => (d.branch || BRANCH_ALFA) === b.id);
                    const branchAllowed = draft.allowed_branches.includes(b.id);
                    return (
                      <div key={b.id} className="space-y-2 rounded-xl border border-slate-200 p-3 bg-slate-50/40">
                        <div className="flex items-center justify-between gap-2">
                          <span className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[11px] font-bold border ${b.badgeClass}`}>
                            {b.name} ({branchDatasets.length})
                          </span>
                          {!branchAllowed && (
                            <span className="text-[10px] font-semibold text-amber-700">
                              Branch disabled above (selecting a table auto-enables branch)
                            </span>
                          )}
                        </div>
                        {branchDatasets.length === 0 ? (
                          <div className="text-[11px] text-slate-400 italic">No active datasets in {b.name}.</div>
                        ) : (
                          branchDatasets.map((ds) => {
                            const dsKey = datasetKeyOf(ds);
                            const checked =
                              draft.allowed_tables.includes(dsKey) || draft.allowed_tables.includes(ds.table_name);
                            const hiddenCols =
                              draft.hidden_columns[dsKey.toLowerCase()] ||
                              draft.hidden_columns[ds.table_name.toLowerCase()] ||
                              [];
                            const isColsOpen = expandedColTable === dsKey;
                            return (
                              <div
                                key={dsKey}
                                className={`rounded-xl border p-2.5 transition ${
                                  checked ? "border-blue-300 bg-blue-50/40" : "border-slate-200 bg-white"
                                }`}
                              >
                                <div className="flex flex-wrap items-center justify-between gap-2">
                                  <label className="flex items-center gap-2 cursor-pointer text-xs">
                                    <input
                                      type="checkbox"
                                      checked={checked}
                                      onChange={() => toggleTable(ds)}
                                      className="rounded border-slate-300 text-blue-600"
                                    />
                                    <span className="font-bold text-slate-800">{ds.table_name}</span>
                                    <span className="px-2 py-0.5 rounded-full bg-white border border-slate-200 text-[10px] font-semibold text-slate-600">
                                      {ds.department}
                                    </span>
                                  </label>

                                  {checked && ds.columns?.length > 0 && (
                                    <button
                                      type="button"
                                      onClick={() => setExpandedColTable(isColsOpen ? null : dsKey)}
                                      className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-white border border-slate-200 hover:border-slate-300 text-[11px] font-semibold text-slate-700"
                                    >
                                      <EyeOff className="w-3 h-3 text-slate-500" />
                                      {hiddenCols.length > 0
                                        ? `${hiddenCols.length} Hidden Column${hiddenCols.length === 1 ? "" : "s"}`
                                        : "Restrict Columns (Optional)"}
                                      {isColsOpen ? <ChevronUp className="w-3 h-3" /> : <ChevronDown className="w-3 h-3" />}
                                    </button>
                                  )}
                                </div>

                                {checked && isColsOpen && (
                                  <div className="mt-2.5 pt-2.5 border-t border-blue-100 space-y-2">
                                    <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-500">
                                      <span>Click columns to HIDE them from this user&apos;s Dashboard &amp; Chatbot:</span>
                                      <div className="flex gap-1.5">
                                        <button
                                          type="button"
                                          onClick={() => hideFinancialColsForTable(ds)}
                                          className="px-2 py-0.5 rounded bg-amber-100 text-amber-900 font-semibold hover:bg-amber-200"
                                        >
                                          Hide Rate / Amount / GST
                                        </button>
                                        <button
                                          type="button"
                                          onClick={() =>
                                            setDraft((prev) => {
                                              const next = { ...prev.hidden_columns };
                                              delete next[dsKey.toLowerCase()];
                                              delete next[ds.table_name.toLowerCase()];
                                              return { ...prev, hidden_columns: next };
                                            })
                                          }
                                          className="px-2 py-0.5 rounded bg-slate-100 text-slate-700 font-semibold hover:bg-slate-200"
                                        >
                                          Show All Columns
                                        </button>
                                      </div>
                                    </div>
                                    <div className="flex flex-wrap gap-1.5">
                                      {ds.columns.map((col) => {
                                        const isHidden = hiddenCols.includes(col.toLowerCase());
                                        return (
                                          <button
                                            key={col}
                                            type="button"
                                            onClick={() => toggleHiddenColumn(dsKey, col)}
                                            className={`px-2 py-0.5 rounded-full text-[10px] font-semibold border transition ${
                                              isHidden
                                                ? "bg-rose-100 border-rose-300 text-rose-800 line-through"
                                                : "bg-white border-slate-200 text-slate-700 hover:border-blue-300"
                                            }`}
                                          >
                                            {col}
                                          </button>
                                        );
                                      })}
                                    </div>
                                  </div>
                                )}
                              </div>
                            );
                          })
                        )}
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          )}

          <div className="flex flex-wrap justify-end gap-2">
            {(editingUser.status === "pending" || editingUser.status === "rejected") && (
              <button
                type="button"
                onClick={() => handleReject(editingUser)}
                className="px-4 py-2 rounded-xl border border-rose-200 bg-rose-50 hover:bg-rose-100 text-rose-700 text-xs font-semibold"
              >
                Reject Signup
              </button>
            )}
            <button
              type="submit"
              disabled={savingUser}
              className={`inline-flex items-center gap-1.5 px-5 py-2 rounded-xl text-xs font-bold shadow-xs disabled:opacity-60 ${
                theme?.ctaBtnClass || "bg-blue-600 text-white hover:bg-blue-700"
              }`}
            >
              {savingUser ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <CheckCircle2 className="w-3.5 h-3.5" />}
              {editingUser.status === "pending" || editingUser.status === "rejected"
                ? "Approve User & Apply Permissions"
                : "Save Live Permissions"}
            </button>
          </div>
        </form>
      )}

      {/* Users Table/List */}
      {loading ? (
        <div className="py-8 text-center text-xs text-slate-400">Loading users...</div>
      ) : visibleUsers.length === 0 ? (
        <div className="py-6 text-center text-xs text-slate-400 border border-dashed border-slate-200 rounded-xl">
          No users found in &quot;{filterStatus}&quot; view.
        </div>
      ) : (
        <div className="space-y-2">
          {visibleUsers.map((u) => {
            const hiddenTotal = Object.values(u.hidden_columns || {}).reduce(
              (acc, list) => acc + (Array.isArray(list) ? list.length : 0),
              0
            );
            const isPrimaryAdmin = u.username === "admin";
            const isSelf =
              Boolean(currentUser?.username) &&
              String(u.username).toLowerCase() === String(currentUser.username).toLowerCase();
            return (
              <div
                key={u.user_id}
                className={`border rounded-xl p-3.5 flex flex-col lg:flex-row lg:items-center lg:justify-between gap-3 ${
                  u.status === "pending" ? "border-amber-200 bg-amber-50/30" : "border-slate-200 bg-slate-50/40"
                }`}
              >
                <div className="space-y-1 min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-sm font-bold text-slate-900">{u.full_name}</span>
                    <span className="px-2 py-0.5 rounded-md bg-white border border-slate-200 text-xs font-mono font-bold text-slate-700">
                      ID: {u.employee_id || u.username}
                    </span>
                    <span
                      className={`px-2 py-0.5 rounded-full border text-[10px] font-bold uppercase ${
                        STATUS_BADGE[u.status] || STATUS_BADGE.disabled
                      }`}
                    >
                      {u.status}
                    </span>
                    <span className="px-2 py-0.5 rounded-full bg-white border border-slate-200 text-[10px] font-semibold text-slate-700 uppercase">
                      {u.role} • {u.requested_department}
                    </span>
                  </div>

                  <div className="text-xs text-slate-500 flex flex-wrap items-center gap-x-3 gap-y-1">
                    <span>{u.email}</span>
                    {u.status === "approved" && (
                      <>
                        <span className="text-slate-300">|</span>
                        <span className="font-semibold text-blue-700">
                          Branches:{" "}
                          {u.role === "admin"
                            ? "All Branches"
                            : (u.allowed_branches || []).map((b) => getBranchMeta(b).shortName).join(", ") || "None"}
                        </span>
                        <span className="text-slate-300">|</span>
                        <span className="font-semibold text-slate-700">
                          {u.role === "admin" || u.access_mode === "all"
                            ? "All Datasets"
                            : u.allowed_tables?.length
                            ? `Datasets: ${u.allowed_tables.join(", ")}`
                            : "No Datasets Assigned"}
                        </span>
                        {hiddenTotal > 0 && (
                          <span className="text-rose-700 font-semibold">({hiddenTotal} hidden col{hiddenTotal === 1 ? "" : "s"})</span>
                        )}
                        <span className="text-slate-300">|</span>
                        <span>
                          Modules: {[u.can_view_dashboard ? "Dashboard" : null, u.can_use_chatbot ? "Chatbot" : null]
                            .filter(Boolean)
                            .join(" + ") || "None"}
                        </span>
                      </>
                    )}
                  </div>
                </div>

                <div className="flex flex-wrap items-center gap-1.5 shrink-0">
                  {u.status === "pending" || u.status === "rejected" ? (
                    <>
                      <button
                        type="button"
                        onClick={() => openEditor(u)}
                        className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-semibold"
                      >
                        <UserCheck className="w-3.5 h-3.5" />
                        Review &amp; Approve
                      </button>
                      {u.status === "pending" && (
                        <button
                          type="button"
                          onClick={() => handleReject(u)}
                          className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-rose-200 bg-white hover:bg-rose-50 text-rose-700 text-xs font-semibold"
                        >
                          <UserX className="w-3.5 h-3.5" />
                          Reject
                        </button>
                      )}
                    </>
                  ) : (
                    <>
                      {!isPrimaryAdmin && (
                        <button
                          type="button"
                          onClick={() => openEditor(u)}
                          className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg border border-slate-200 bg-white hover:bg-blue-50 hover:border-blue-300 text-slate-700 hover:text-blue-700 text-xs font-semibold"
                        >
                          <SlidersHorizontal className="w-3.5 h-3.5" />
                          Edit Access
                        </button>
                      )}
                      {!isPrimaryAdmin && (
                        <button
                          type="button"
                          onClick={() => handleToggleStatus(u)}
                          className={`inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border text-xs font-semibold ${
                            u.status === "approved"
                              ? "border-slate-200 bg-white hover:bg-rose-50 text-slate-700 hover:text-rose-700"
                              : "border-emerald-200 bg-emerald-50 hover:bg-emerald-100 text-emerald-700"
                          }`}
                        >
                          <Ban className="w-3.5 h-3.5" />
                          {u.status === "approved" ? "Disable" : "Enable"}
                        </button>
                      )}
                      <button
                        type="button"
                        onClick={() => {
                          setResetTargetId(resetTargetId === u.user_id ? null : u.user_id);
                          setResetPassword("");
                        }}
                        className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-slate-200 bg-white hover:bg-slate-100 text-slate-700 text-xs font-semibold"
                      >
                        <KeyRound className="w-3.5 h-3.5" />
                        Reset Password
                      </button>
                    </>
                  )}
                  {!isPrimaryAdmin && !isSelf && (
                    <button
                      type="button"
                      disabled={deletingUserId === u.user_id}
                      onClick={() => handleDeleteUser(u)}
                      className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-rose-200 bg-white hover:bg-rose-50 hover:border-rose-300 text-rose-700 text-xs font-semibold disabled:opacity-60"
                      title="Permanently delete user and revoke Chatbot/Dashboard access"
                    >
                      {deletingUserId === u.user_id ? (
                        <Loader2 className="w-3.5 h-3.5 animate-spin" />
                      ) : (
                        <Trash2 className="w-3.5 h-3.5" />
                      )}
                      Delete
                    </button>
                  )}
                </div>

                {resetTargetId === u.user_id && (
                  <div className="w-full lg:w-auto flex items-center gap-2 pt-2 border-t border-slate-200 lg:border-t-0 lg:pt-0">
                    <input
                      type="password"
                      minLength={8}
                      value={resetPassword}
                      onChange={(e) => setResetPassword(e.target.value)}
                      placeholder="Strong password (A-Z, a-z, 0-9, @#)"
                      className="px-2.5 py-1.5 rounded-lg border border-slate-300 bg-white text-xs w-56"
                    />
                    <button
                      type="button"
                      disabled={savingReset}
                      onClick={() => handleResetPassword(u.user_id)}
                      className="px-3 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 text-white text-xs font-semibold disabled:opacity-60"
                    >
                      Save
                    </button>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
