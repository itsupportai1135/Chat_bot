import React, { Suspense, lazy, useEffect, useState } from "react";
import {
  Activity,
  AlertTriangle,
  BarChart3,
  Building2,
  CheckCircle2,
  Clock,
  Database,
  Download,
  Eye,
  Factory,
  FolderKanban,
  History,
  Layers,
  Loader2,
  MessageSquare,
  RefreshCw,
  RotateCcw,
  Server,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Trash2
} from "lucide-react";
import { api } from "../api/client";
import AnimatedCounter from "../components/3d/AnimatedCounter";
import Tilt3DCard from "../components/3d/Tilt3DCard";
import UserAccessManager from "../components/UserAccessManager";
import { BRANCH_ALFA, BRANCH_HRBL, BRANCH_LIST, getBranchMeta } from "../constants/branches";
import { useAuth } from "../context/AuthContext";
import { useTheme } from "../context/ThemeContext";

const AutoCoat3DScene = lazy(() => import("../components/3d/AutoCoat3DScene"));

function formatINR(val) {
  return `₹${Number(val || 0).toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

export default function AdminPage() {
  const { activeBranch, selectBranch } = useAuth();
  const { theme, fx3d } = useTheme();
  const branchMeta = getBranchMeta(activeBranch);

  const [oracleStatus, setOracleStatus] = useState(null);
  const [loadingOracle, setLoadingOracle] = useState(true);
  const [syncingOracle, setSyncingOracle] = useState(false);
  const [savingSchedule, setSavingSchedule] = useState(false);
  const [oracleResult, setOracleResult] = useState(null);
  const [oracleError, setOracleError] = useState("");

  const [reports, setReports] = useState({ datasets: [] });
  const [loadingReports, setLoadingReports] = useState(true);
  const [allActiveFiles, setAllActiveFiles] = useState([]);
  const [loadingAllActive, setLoadingAllActive] = useState(true);
  const [deletingTable, setDeletingTable] = useState(null);
  const [downloadingAll, setDownloadingAll] = useState(false);
  const [downloadingTable, setDownloadingTable] = useState(null);

  const [previewTable, setPreviewTable] = useState(null);
  const [previewData, setPreviewData] = useState({ columns: [], rows: [] });
  const [loadingPreview, setLoadingPreview] = useState(false);

  const [history, setHistory] = useState([]);
  const [loadingHistory, setLoadingHistory] = useState(true);
  const [rollingBackId, setRollingBackId] = useState(null);
  const [usersRefreshKey, setUsersRefreshKey] = useState(0);

  const [analytics, setAnalytics] = useState(null);
  const [loadingAnalytics, setLoadingAnalytics] = useState(true);

  async function loadReports(targetBranch = activeBranch) {
    if (!targetBranch) return;
    setLoadingReports(true);
    try {
      const res = await api.getAdminReports(targetBranch);
      setReports({
        datasets: res.datasets || []
      });
    } catch {
      setReports({ datasets: [] });
    } finally {
      setLoadingReports(false);
    }
  }

  async function loadAllActiveFiles() {
    setLoadingAllActive(true);
    try {
      const res = await api.getAdminReports();
      setAllActiveFiles(res.active_excel_files || []);
    } catch {
      setAllActiveFiles([]);
    } finally {
      setLoadingAllActive(false);
    }
  }

  async function loadHistory(targetBranch = activeBranch) {
    if (!targetBranch) return;
    setLoadingHistory(true);
    try {
      const res = await api.getUploadHistory(targetBranch);
      setHistory(res.history || []);
    } catch {
      setHistory([]);
    } finally {
      setLoadingHistory(false);
    }
  }

  async function loadAnalytics(targetBranch = activeBranch) {
    if (!targetBranch) return;
    setLoadingAnalytics(true);
    try {
      const res = await api.getQuestionAnalytics(10, targetBranch);
      setAnalytics(res);
    } catch {
      setAnalytics(null);
    } finally {
      setLoadingAnalytics(false);
    }
  }

  async function loadOracleStatus() {
    setLoadingOracle(true);
    try {
      const res = await api.getOracleSyncStatus();
      setOracleStatus(res);
    } catch {
      setOracleStatus(null);
    } finally {
      setLoadingOracle(false);
    }
  }

  async function refreshAll(targetBranch = activeBranch) {
    await Promise.all([
      loadOracleStatus(),
      loadReports(targetBranch),
      loadAllActiveFiles(),
      loadHistory(targetBranch),
      loadAnalytics(targetBranch)
    ]);
    setUsersRefreshKey((k) => k + 1);
  }

  useEffect(() => {
    setPreviewTable(null);
    setPreviewData({ columns: [], rows: [] });
    refreshAll(activeBranch);
  }, [activeBranch]);

  async function handleOracleSyncNow() {
    setSyncingOracle(true);
    setOracleError("");
    setOracleResult(null);
    try {
      const res = await api.triggerOracleSyncNow();
      setOracleStatus(res);
      setOracleResult(res.run || res.last_sync || null);
      if (activeBranch !== BRANCH_HRBL) {
        selectBranch(BRANCH_HRBL);
      } else {
        await refreshAll(BRANCH_HRBL);
      }
    } catch (err) {
      setOracleError(err.message || "Oracle sync failed");
    } finally {
      setSyncingOracle(false);
    }
  }

  async function handleToggleAutoRefresh(nextEnabled) {
    setSavingSchedule(true);
    setOracleError("");
    try {
      const res = await api.updateOracleSyncSchedule({ auto_refresh_enabled: nextEnabled });
      setOracleStatus(res);
    } catch (err) {
      setOracleError(err.message || "Failed to update auto-refresh schedule");
    } finally {
      setSavingSchedule(false);
    }
  }

  async function handleIntervalChange(minutes) {
    setSavingSchedule(true);
    setOracleError("");
    try {
      const res = await api.updateOracleSyncSchedule({ interval_minutes: Number(minutes) });
      setOracleStatus(res);
    } catch (err) {
      setOracleError(err.message || "Failed to update refresh interval");
    } finally {
      setSavingSchedule(false);
    }
  }

  async function handleDeleteDataset(tableName) {
    if (
      !window.confirm(
        `Delete dataset "${tableName}" from ${branchMeta.name}?`
      )
    ) {
      return;
    }
    setDeletingTable(tableName);
    try {
      await api.deleteDataset(tableName, activeBranch);
      if (previewTable === tableName) {
        setPreviewTable(null);
        setPreviewData({ columns: [], rows: [] });
      }
      await refreshAll(activeBranch);
    } catch (err) {
      alert(err.message || "Failed to delete dataset");
    } finally {
      setDeletingTable(null);
    }
  }

  async function handlePreviewDataset(tableName) {
    if (previewTable === tableName) {
      setPreviewTable(null);
      setPreviewData({ columns: [], rows: [] });
      return;
    }
    setPreviewTable(tableName);
    setLoadingPreview(true);
    try {
      const res = await api.getDatasetPreview(tableName, 20, activeBranch);
      setPreviewData(res);
    } catch {
      setPreviewData({ columns: [], rows: [] });
    } finally {
      setLoadingPreview(false);
    }
  }

  async function handleDownloadDataset(tableName, targetBranch = activeBranch) {
    setDownloadingTable(tableName);
    try {
      await api.downloadAdminDatasetExcel(tableName, targetBranch);
    } catch (err) {
      alert(err.message || "Export failed");
    } finally {
      setDownloadingTable(null);
    }
  }

  async function handleDownloadAllReports() {
    setDownloadingAll(true);
    try {
      await api.downloadAllAdminReports(activeBranch);
    } catch (err) {
      alert(err.message || "Download all reports failed");
    } finally {
      setDownloadingAll(false);
    }
  }

  async function handleRollback(batchId) {
    if (!window.confirm(`Rollback batch ${batchId}? Inserted rows will be deleted and updated rows restored.`)) {
      return;
    }
    setRollingBackId(batchId);
    try {
      await api.rollbackBatch(batchId);
      await refreshAll(activeBranch);
    } catch (err) {
      alert(err.message || "Rollback failed");
    } finally {
      setRollingBackId(null);
    }
  }

  const totalBranchRows = (reports?.datasets || []).reduce((acc, d) => acc + Number(d.row_count || 0), 0);
  const totalAllActiveRows = allActiveFiles.reduce((acc, f) => acc + Number(f.live_rows || 0), 0);

  return (
    <div className="space-y-6">
      {/* Executive Admin Hero Banner with 3D AutoCoat Backdrop */}
      <div className={`relative overflow-hidden rounded-2xl ${theme.heroClass} text-white p-5 sm:p-6 shadow-md space-y-4 animate-3d-enter`}>
        {fx3d && (
          <Suspense fallback={null}>
            <AutoCoat3DScene variant="hero" className="opacity-80" />
          </Suspense>
        )}
        <div className="relative z-10 flex flex-wrap items-center justify-between gap-3">
          <div className="space-y-1">
            <div className="inline-flex items-center gap-2 px-2.5 py-1 rounded-full aci-logo-pill text-[11px] font-extrabold shadow-xs">
              <img src="/alfa-logo.png" alt="ACI" className="h-3.5 w-auto object-contain" />
              {branchMeta.name}
            </div>
            <h1 className="text-xl sm:text-2xl font-bold tracking-tight">
              {branchMeta.name} — Admin Control &amp; All Reports
            </h1>
            <p className="text-xs sm:text-sm text-slate-300">
              Monitor live read-only Oracle ERP synchronization, manage isolated branch datasets &amp; user permissions, and export branch reports
            </p>
          </div>
          <button
            type="button"
            disabled={downloadingAll || reports.datasets.length === 0}
            onClick={handleDownloadAllReports}
            className={`inline-flex items-center gap-2 px-4 py-2.5 rounded-xl text-xs font-bold shadow-sm transition disabled:opacity-50 ${theme.ctaBtnClass}`}
          >
            {downloadingAll ? <Loader2 className="w-4 h-4 animate-spin" /> : <Download className="w-4 h-4" />}
            Download {branchMeta.shortName} Reports (.xlsx)
          </button>
        </div>

        {/* Branch Filter Tabs for Admin Reports / History / Learning */}
        <div className="relative z-10 flex flex-wrap items-center gap-2 pt-2 border-t border-white/15">
          <span className="text-[11px] font-semibold text-slate-300 mr-1">Viewing Branch Workspace:</span>
          {BRANCH_LIST.map((b) => {
            const active = activeBranch === b.id;
            return (
              <button
                key={b.id}
                type="button"
                onClick={() => selectBranch(b.id)}
                className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-bold border transition ${
                  active
                    ? "bg-white text-slate-900 border-white shadow-sm"
                    : "bg-white/10 text-slate-200 border-white/15 hover:bg-white/20"
                }`}
              >
                {b.id === BRANCH_ALFA ? <Factory className="w-3.5 h-3.5" /> : <Building2 className="w-3.5 h-3.5" />}
                {b.name}
              </button>
            );
          })}
        </div>
      </div>

      {/* 4 Interactive 3D Admin Telemetry Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="animate-3d-levitate h-full">
          <Tilt3DCard
            maxTilt={7}
            scale={1.02}
            glowColor="rgba(59, 130, 246, 0.22)"
            topBeamClass="bg-gradient-to-r from-blue-600 via-indigo-500 to-cyan-400"
            className="h-full erp-surface-cobalt border rounded-2xl p-4 erp-card-3d hover:shadow-2xl transition-all animate-3d-enter"
          >
            <div className="flex items-center justify-between pt-0.5">
              <span className="text-[11px] font-bold uppercase tracking-wide text-indigo-700">
                Active Datasets
              </span>
              <div className="w-9 h-9 rounded-xl bg-gradient-to-br from-blue-600 to-indigo-600 text-white flex items-center justify-center shadow-md shadow-indigo-500/25 depth-layer-md animate-3d-float">
                <Database className="w-4 h-4" />
              </div>
            </div>
            <div className="text-2xl font-extrabold text-slate-900 tabular-nums mt-2 depth-layer-sm">
              <AnimatedCounter value={reports.datasets.length} />
            </div>
            <div className="text-[11px] text-slate-600 mt-0.5 truncate">{branchMeta.name} tables</div>
          </Tilt3DCard>
        </div>

        <div className="animate-3d-levitate float-delay-1 h-full">
          <Tilt3DCard
            maxTilt={7}
            scale={1.02}
            glowColor="rgba(20, 184, 166, 0.22)"
            topBeamClass="bg-gradient-to-r from-teal-500 via-emerald-500 to-cyan-400"
            className="h-full erp-surface-emerald border rounded-2xl p-4 erp-card-3d hover:shadow-2xl transition-all animate-3d-enter"
          >
            <div className="flex items-center justify-between pt-0.5">
              <span className="text-[11px] font-bold uppercase tracking-wide text-teal-700">
                Total Branch Rows
              </span>
              <div className="w-9 h-9 rounded-xl bg-gradient-to-br from-teal-500 to-emerald-600 text-white flex items-center justify-center shadow-md shadow-emerald-500/25 depth-layer-md animate-3d-float float-delay-1">
                <Layers className="w-4 h-4" />
              </div>
            </div>
            <div className="text-2xl font-extrabold text-slate-900 tabular-nums mt-2 depth-layer-sm">
              <AnimatedCounter value={totalBranchRows} />
            </div>
            <div className="text-[11px] text-slate-600 mt-0.5">Indexed isolated records</div>
          </Tilt3DCard>
        </div>

        <div className="animate-3d-levitate float-delay-2 h-full">
          <Tilt3DCard
            maxTilt={7}
            scale={1.02}
            glowColor="rgba(245, 158, 11, 0.22)"
            topBeamClass="bg-gradient-to-r from-amber-500 via-orange-500 to-rose-500"
            className="h-full erp-surface-amber border rounded-2xl p-4 erp-card-3d hover:shadow-2xl transition-all animate-3d-enter"
          >
            <div className="flex items-center justify-between pt-0.5">
              <span className="text-[11px] font-bold uppercase tracking-wide text-amber-700">
                Sync Batches
              </span>
              <div className="w-9 h-9 rounded-xl bg-gradient-to-br from-amber-500 to-orange-500 text-white flex items-center justify-center shadow-md shadow-amber-500/25 depth-layer-md animate-3d-float float-delay-2">
                <History className="w-4 h-4" />
              </div>
            </div>
            <div className="text-2xl font-extrabold text-slate-900 tabular-nums mt-2 depth-layer-sm">
              <AnimatedCounter value={history.length} />
            </div>
            <div className="text-[11px] text-slate-600 mt-0.5">Rollback-safe history</div>
          </Tilt3DCard>
        </div>

        <div className="animate-3d-levitate float-delay-3 h-full">
          <Tilt3DCard
            maxTilt={7}
            scale={1.02}
            glowColor="rgba(217, 70, 239, 0.22)"
            topBeamClass="bg-gradient-to-r from-violet-600 via-fuchsia-500 to-pink-500"
            className="h-full erp-surface-violet border rounded-2xl p-4 erp-card-3d hover:shadow-2xl transition-all animate-3d-enter"
          >
            <div className="flex items-center justify-between pt-0.5">
              <span className="text-[11px] font-bold uppercase tracking-wide text-violet-700">
                Staff AI Queries
              </span>
              <div className="w-9 h-9 rounded-xl bg-gradient-to-br from-violet-500 to-fuchsia-600 text-white flex items-center justify-center shadow-md shadow-fuchsia-500/25 depth-layer-md animate-3d-float float-delay-3">
                <Sparkles className="w-4 h-4" />
              </div>
            </div>
            <div className="text-2xl font-extrabold text-slate-900 tabular-nums mt-2 depth-layer-sm">
              <AnimatedCounter value={analytics?.total_queries ?? 0} />
            </div>
            <div className="text-[11px] text-slate-600 mt-0.5">Branch Copilot activity</div>
          </Tilt3DCard>
        </div>
      </div>

      {/* Active Datasets Currently Live in Database (All Branches Overview) */}
      <div className="bg-white border border-slate-200 rounded-2xl p-4 sm:p-5 shadow-sm space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <div className="flex items-center gap-2 font-bold text-sm sm:text-base text-slate-900">
              <Database className="w-4 h-4 text-emerald-600" />
              <span>Active Datasets in Database (Live Across Branches)</span>
              <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full bg-emerald-50 border border-emerald-200 text-emerald-700 text-[11px] font-bold">
                <span className="w-1.5 h-1.5 rounded-full bg-emerald-500 animate-pulse" />
                {allActiveFiles.length} Active Source{allActiveFiles.length === 1 ? "" : "s"}
              </span>
            </div>
            <p className="text-xs text-slate-500 mt-0.5">
              Live ERP tables synced into DuckDB ({totalAllActiveRows.toLocaleString("en-IN")} live rows total). Superseded, rolled-back, and deleted batches are excluded automatically.
            </p>
          </div>
          <button
            type="button"
            onClick={() => refreshAll(activeBranch)}
            className="text-xs font-semibold px-3 py-1.5 rounded-xl bg-slate-100 hover:bg-slate-200 text-slate-700 transition"
          >
            Refresh Active Data
          </button>
        </div>

        {loadingAllActive ? (
          <div className="py-6 text-center text-xs text-slate-400">Checking live database tables...</div>
        ) : (
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            {BRANCH_LIST.map((b) => {
              const branchFilesList = allActiveFiles.filter((f) => f.branch === b.id);
              const isAlfa = b.id === BRANCH_ALFA;
              return (
                <div
                  key={b.id}
                  className="rounded-xl border border-slate-200 bg-slate-50/70 p-3.5 space-y-2.5"
                >
                  <div className="flex items-center justify-between gap-2 pb-2 border-b border-slate-200/80">
                    <div className="flex items-center gap-2">
                      <span
                        className={`w-7 h-7 rounded-lg text-white flex items-center justify-center shadow-xs ${
                          isAlfa
                            ? "bg-gradient-to-br from-blue-600 to-indigo-600"
                            : "bg-gradient-to-br from-teal-500 to-emerald-600"
                        }`}
                      >
                        {isAlfa ? <Factory className="w-3.5 h-3.5" /> : <Building2 className="w-3.5 h-3.5" />}
                      </span>
                      <div>
                        <div className="text-xs font-bold text-slate-900">{b.name}</div>
                        <div className="text-[10px] text-slate-500">Schema: {b.id}</div>
                      </div>
                    </div>
                    <span className="px-2 py-0.5 rounded-full bg-white border border-slate-200 text-[11px] font-bold text-slate-700">
                      {branchFilesList.length} Active Table{branchFilesList.length === 1 ? "" : "s"}
                    </span>
                  </div>

                  {branchFilesList.length === 0 ? (
                    <div className="py-4 text-center text-xs text-slate-400 border border-dashed border-slate-200 rounded-lg">
                      No active datasets in {b.name} right now.
                    </div>
                  ) : (
                    <div className="space-y-2">
                      {branchFilesList.map((f, idx) => (
                        <div
                          key={f.batch_id || `${f.branch}-${f.table_name}-${idx}`}
                          className="rounded-xl border border-slate-200 bg-white p-3 space-y-2"
                        >
                          <div className="flex items-start justify-between gap-2">
                            <div className="min-w-0 space-y-0.5">
                              <div className="flex flex-wrap items-center gap-1.5">
                                <span className="w-2 h-2 rounded-full bg-emerald-500 shrink-0" />
                                <span className="text-xs font-bold text-slate-900 break-all">
                                  {f.file_name}
                                </span>
                                <span className="px-2 py-0.5 rounded-full bg-emerald-50 border border-emerald-200 text-emerald-700 text-[10px] font-bold">
                                  {String(f.batch_id || "").startsWith("ora_") ? "ORACLE LIVE" : "ACTIVE"}
                                </span>
                              </div>
                              <div className="text-[11px] text-slate-600">
                                Table: <strong>{f.table_name}</strong> • {f.department}
                              </div>
                            </div>
                            <span className="shrink-0 px-2 py-0.5 rounded-lg bg-blue-50 border border-blue-200 text-blue-700 text-[11px] font-bold tabular-nums">
                              {Number(f.live_rows || 0).toLocaleString("en-IN")} live rows
                            </span>
                          </div>

                          <div className="flex flex-wrap items-center justify-between gap-2 text-[10px] text-slate-500 pt-1 border-t border-slate-100">
                            <div className="flex flex-wrap items-center gap-2">
                              {f.date_range && <span>Dates: {f.date_range}</span>}
                              {f.upload_timestamp && (
                                <span>Synced: {new Date(f.upload_timestamp).toLocaleString()}</span>
                              )}
                              <span>By: {f.uploaded_by || "admin"}</span>
                            </div>
                            <div className="flex flex-wrap items-center gap-1.5">
                              <button
                                type="button"
                                onClick={() => {
                                  if (f.branch !== activeBranch) {
                                    selectBranch(f.branch);
                                  } else {
                                    handlePreviewDataset(f.table_name);
                                  }
                                }}
                                className="inline-flex items-center gap-1 px-2 py-1 rounded-lg border border-slate-200 bg-slate-50 hover:bg-slate-100 text-slate-700 text-[11px] font-semibold transition"
                              >
                                <Eye className="w-3 h-3" />
                                {f.branch === activeBranch ? "Preview" : "Inspect Branch"}
                              </button>
                              <button
                                type="button"
                                disabled={downloadingTable === f.table_name}
                                onClick={() => handleDownloadDataset(f.table_name, f.branch)}
                                className="inline-flex items-center gap-1 px-2 py-1 rounded-lg bg-teal-600 hover:bg-teal-700 text-white text-[11px] font-semibold transition disabled:opacity-50"
                              >
                                <Download className="w-3 h-3" />
                                Export
                              </button>
                              {f.batch_id && !String(f.batch_id).startsWith("ora_") && (
                                <button
                                  type="button"
                                  disabled={rollingBackId === f.batch_id}
                                  onClick={() => handleRollback(f.batch_id)}
                                  className="inline-flex items-center gap-1 px-2 py-1 rounded-lg bg-amber-600 hover:bg-amber-700 text-white text-[11px] font-semibold transition disabled:opacity-50"
                                >
                                  <RotateCcw className="w-3 h-3" />
                                  Rollback
                                </button>
                              )}
                            </div>
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </div>

      {/* User Registration Approval & Per-Branch + Per-User Data Permissions */}
      <UserAccessManager datasetsRefreshKey={usersRefreshKey} theme={theme} />

      {/* Live Oracle 11g Read-Only ERP Sync & Auto-Refresh Control Center */}
      <div className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-base font-bold text-slate-900 flex items-center gap-2">
              <Server className="w-5 h-5 text-teal-600" />
              Live Oracle 11g ERP Sync &amp; Auto-Refresh
            </h2>
            <p className="text-xs text-slate-500">
              Direct strict read-only Oracle extraction replacing manual Excel uploads — zero write queries on Oracle ERP.
            </p>
          </div>
          <button
            type="button"
            onClick={loadOracleStatus}
            className="text-xs font-semibold px-3 py-1.5 rounded-xl bg-slate-100 hover:bg-slate-200 text-slate-700 transition"
          >
            Refresh Sync Status
          </button>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          {/* Card 1: HRBL ALFA COTEC (Live TESTHRBL Oracle Sync) */}
          <Tilt3DCard
            maxTilt={4}
            scale={1.012}
            glowColor="rgba(20, 184, 166, 0.22)"
            topBeamClass="bg-gradient-to-r from-teal-500 via-emerald-500 to-cyan-400"
            className="border rounded-2xl p-4 sm:p-5 erp-card-3d hover:shadow-xl space-y-4 transition-all animate-3d-enter erp-surface-emerald"
          >
            <div className="flex items-start justify-between gap-2 pt-0.5">
              <div className="flex items-center gap-2.5">
                <div className="w-9 h-9 rounded-xl flex items-center justify-center shadow-xs depth-layer-sm bg-teal-100 text-teal-700">
                  <Building2 className="w-4 h-4" />
                </div>
                <div>
                  <div className="text-sm font-extrabold text-slate-900">HRBL ALFA COTEC — Oracle Sync</div>
                  <div className="text-[11px] text-slate-600 flex items-center gap-1.5">
                    <ShieldCheck className="w-3.5 h-3.5 text-emerald-600 shrink-0" />
                    <span>
                      {oracleStatus?.source_schema || "TESTHRBL"} @ {oracleStatus?.host || "103.99.37.9"}:
                      {oracleStatus?.port || "1524"}/{oracleStatus?.service_name || "ORCL"} (Read-Only)
                    </span>
                  </div>
                </div>
              </div>
              <span className="px-2.5 py-0.5 rounded-full text-[10px] font-bold border bg-emerald-50 border-emerald-200 text-emerald-700">
                Unit {oracleStatus?.source_unitcode || "UC2"}
              </span>
            </div>

            {loadingOracle && !oracleStatus ? (
              <div className="py-5 text-center text-xs text-slate-500">Checking Oracle ERP bridge...</div>
            ) : (
              <div className="space-y-3">
                <div className="grid grid-cols-2 gap-2.5 text-xs">
                  <div className="rounded-xl bg-white/90 border border-slate-200 p-2.5">
                    <div className="text-[10px] font-semibold uppercase text-slate-500">Scope</div>
                    <div className="font-bold text-slate-900 mt-0.5">Sales (INVOICE) + Purchase (MRN)</div>
                    <div className="text-[10px] text-slate-500">UC2 • HRBLALFA -GGN (2020–2026)</div>
                  </div>
                  <div className="rounded-xl bg-white/90 border border-slate-200 p-2.5">
                    <div className="text-[10px] font-semibold uppercase text-slate-500">Last Sync</div>
                    <div className="font-bold text-slate-900 mt-0.5">
                      {oracleStatus?.last_sync?.completed_at
                        ? new Date(oracleStatus.last_sync.completed_at).toLocaleString()
                        : "Not synced yet"}
                    </div>
                    <div className="text-[10px] text-slate-500">
                      {oracleStatus?.last_sync?.status === "SUCCESS"
                        ? `${Number(oracleStatus.last_sync.total_rows || 0).toLocaleString("en-IN")} rows • ${oracleStatus.last_sync.duration_ms} ms`
                        : oracleStatus?.last_sync?.status || "Ready to sync"}
                    </div>
                  </div>
                </div>

                {/* Auto Refresh Scheduler Controls */}
                <div className="rounded-xl bg-white/90 border border-slate-200 p-3 flex flex-wrap items-center justify-between gap-2 text-xs">
                  <div className="flex items-center gap-2">
                    <Clock className="w-4 h-4 text-teal-600 shrink-0" />
                    <div>
                      <div className="font-bold text-slate-800">Auto Refresh Scheduler</div>
                      <div className="text-[10px] text-slate-500">
                        {oracleStatus?.auto_refresh_enabled && oracleStatus?.next_sync_at
                          ? `Next run: ${new Date(oracleStatus.next_sync_at).toLocaleTimeString()}`
                          : "Automatic background polling paused"}
                      </div>
                    </div>
                  </div>
                  <div className="flex items-center gap-2">
                    <select
                      aria-label="Auto refresh interval"
                      disabled={savingSchedule}
                      value={oracleStatus?.interval_minutes || 15}
                      onChange={(e) => handleIntervalChange(e.target.value)}
                      className="rounded-lg border border-slate-200 bg-white px-2 py-1 text-xs font-semibold text-slate-700"
                    >
                      <option value={5}>Every 5 min</option>
                      <option value={15}>Every 15 min</option>
                      <option value={30}>Every 30 min</option>
                      <option value={60}>Every 60 min</option>
                    </select>
                    <button
                      type="button"
                      disabled={savingSchedule}
                      onClick={() => handleToggleAutoRefresh(!oracleStatus?.auto_refresh_enabled)}
                      className={`px-3 py-1 rounded-lg text-[11px] font-bold border transition ${
                        oracleStatus?.auto_refresh_enabled
                          ? "bg-emerald-600 text-white border-emerald-600"
                          : "bg-slate-100 text-slate-700 border-slate-200"
                      }`}
                    >
                      {oracleStatus?.auto_refresh_enabled ? "Auto ON" : "Auto OFF"}
                    </button>
                  </div>
                </div>

                {oracleError && (
                  <div className="flex items-start gap-2 text-xs text-rose-700 bg-rose-50 border border-rose-200 rounded-xl p-2.5">
                    <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
                    <span>{oracleError}</span>
                  </div>
                )}

                {oracleResult && (
                  <div className="bg-emerald-50 border border-emerald-200 rounded-xl p-3 space-y-1.5 text-xs">
                    <div className="flex items-center justify-between gap-2 font-bold text-emerald-900">
                      <span className="inline-flex items-center gap-1.5">
                        <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0" />
                        Oracle Sync Completed ({oracleResult.duration_ms} ms)
                      </span>
                      <span className="px-2 py-0.5 rounded-full bg-white border border-emerald-200 text-[10px]">
                        {Number(oracleResult.total_rows || 0).toLocaleString("en-IN")} total rows
                      </span>
                    </div>
                    <div className="flex flex-wrap gap-2 text-[11px] text-emerald-800">
                      {(oracleResult.tables || []).map((t) => (
                        <span key={t.table_name}>
                          <strong>{t.table_name}</strong>: {Number(t.rows || 0).toLocaleString("en-IN")} rows
                          {t.date_range ? ` (${t.date_range})` : ""}
                        </span>
                      ))}
                    </div>
                  </div>
                )}

                <button
                  type="button"
                  disabled={syncingOracle || oracleStatus?.syncing || !oracleStatus?.configured}
                  onClick={handleOracleSyncNow}
                  className="w-full px-4 py-2.5 rounded-xl text-white text-xs sm:text-sm font-semibold flex items-center justify-center gap-2 transition shadow-md depth-layer-sm bg-teal-600 hover:bg-teal-700 disabled:opacity-50"
                >
                  {syncingOracle || oracleStatus?.syncing ? (
                    <Loader2 className="w-4 h-4 animate-spin" />
                  ) : (
                    <RefreshCw className="w-4 h-4" />
                  )}
                  {syncingOracle || oracleStatus?.syncing ? "Syncing TESTHRBL (UC2)..." : "Sync Now (TESTHRBL HRBL)"}
                </button>
              </div>
            )}
          </Tilt3DCard>

          {/* Card 2: Alfa Cotec ERP Status & Recent Oracle Sync History */}
          <Tilt3DCard
            maxTilt={4}
            scale={1.012}
            glowColor="rgba(59, 130, 246, 0.2)"
            topBeamClass="bg-gradient-to-r from-blue-600 via-indigo-500 to-cyan-400"
            className="border rounded-2xl p-4 sm:p-5 erp-card-3d hover:shadow-xl space-y-4 transition-all animate-3d-enter erp-surface-cobalt"
          >
            <div className="flex items-start justify-between gap-2 pt-0.5">
              <div className="flex items-center gap-2.5">
                <div className="w-9 h-9 rounded-xl flex items-center justify-center shadow-xs depth-layer-sm bg-blue-100 text-blue-700">
                  <Factory className="w-4 h-4" />
                </div>
                <div>
                  <div className="text-sm font-extrabold text-slate-900">Alfa Cotec ERP — Database Status</div>
                  <div className="text-[11px] text-slate-600">Isolated Branch Schema: {BRANCH_ALFA}</div>
                </div>
              </div>
              <span className="px-2.5 py-0.5 rounded-full text-[10px] font-bold border bg-blue-50 border-blue-200 text-blue-700">
                ACI
              </span>
            </div>

            <div className="rounded-xl bg-white/90 border border-slate-200 p-3 text-xs text-slate-700 space-y-1.5">
              <div className="font-bold text-slate-900">Alfa Cotec ERP Cleared — Live Fetch Only in HRBL</div>
              <p className="text-[11px] text-slate-600 leading-relaxed">
                All static Excel data in <strong>Alfa Cotec ERP</strong> has been removed (0 active datasets). Only{" "}
                <strong>live read-only Oracle fetch (TESTHRBL)</strong> is active in{" "}
                <strong>HRBL ALFA COTEC</strong> right now.
              </p>
            </div>

            <div className="space-y-1.5">
              <div className="text-[11px] font-bold uppercase tracking-wide text-slate-600">Recent Oracle Sync Runs</div>
              {oracleStatus?.recent_runs?.length ? (
                <div className="space-y-1.5 max-h-40 overflow-y-auto">
                  {oracleStatus.recent_runs.slice(0, 5).map((run) => (
                    <div
                      key={run.run_id}
                      className="flex items-center justify-between gap-2 rounded-lg bg-white/90 border border-slate-200 px-2.5 py-1.5 text-[11px]"
                    >
                      <div className="min-w-0 truncate">
                        <span
                          className={`inline-block px-1.5 py-0.5 rounded font-bold mr-1.5 text-[10px] ${
                            run.status === "SUCCESS"
                              ? "bg-emerald-100 text-emerald-700"
                              : "bg-rose-100 text-rose-700"
                          }`}
                        >
                          {run.status}
                        </span>
                        <span className="font-semibold text-slate-800">{run.trigger_type}</span>
                        <span className="text-slate-500 ml-1">
                          • {Number(run.total_rows || 0).toLocaleString("en-IN")} rows
                        </span>
                      </div>
                      <span className="shrink-0 text-[10px] text-slate-500">
                        {run.started_at ? new Date(run.started_at).toLocaleTimeString() : ""}
                      </span>
                    </div>
                  ))}
                </div>
              ) : (
                <div className="text-xs text-slate-500 bg-white/80 rounded-xl border border-dashed border-slate-200 p-3 text-center">
                  No Oracle sync runs logged yet.
                </div>
              )}
            </div>
          </Tilt3DCard>
        </div>
      </div>

      {/* Active Branch Datasets: Full Reports Export + Delete Dataset */}
      <div className="bg-white border border-slate-200 rounded-2xl p-4 sm:p-5 shadow-sm space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2 font-bold text-sm text-slate-800">
            <FolderKanban className="w-4 h-4 text-blue-600" />
            <span>{branchMeta.name} — Active Datasets &amp; Full Reports</span>
          </div>
          <span className="text-xs text-slate-400">{reports.datasets.length} active dataset(s)</span>
        </div>

        {loadingReports ? (
          <div className="py-6 text-center text-xs text-slate-400">Loading active datasets...</div>
        ) : reports.datasets.length === 0 ? (
          <div className="py-6 text-center text-xs text-slate-400 border border-dashed border-slate-200 rounded-xl">
            No active datasets in {branchMeta.name}. Only live Oracle ERP fetch in HRBL ALFA COTEC is active right now.
          </div>
        ) : (
          <div className="space-y-3">
            {reports.datasets.map((ds) => (
              <div key={ds.table_name} className="rounded-xl border border-slate-200 bg-slate-50/70 p-3.5 space-y-3">
                <div className="flex flex-col md:flex-row md:items-center justify-between gap-3">
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-bold text-sm text-slate-900">{ds.table_name}</span>
                      <span className="text-[11px] font-semibold px-2.5 py-0.5 rounded-full bg-blue-100 text-blue-800">
                        {ds.department}
                      </span>
                      <span className="text-[11px] text-slate-500">
                        {ds.row_count.toLocaleString("en-IN")} rows • {ds.column_count} cols
                      </span>
                    </div>

                    <div className="text-[11px] text-slate-600 flex flex-wrap items-center gap-3">
                      {ds.highlights?.total_value !== undefined && (
                        <span>
                          Total ({ds.highlights.value_column}):{" "}
                          <strong className="text-slate-900">{formatINR(ds.highlights.total_value)}</strong>
                        </span>
                      )}
                      {ds.highlights?.total_gst !== undefined && (
                        <span>
                          GST: <strong className="text-slate-900">{formatINR(ds.highlights.total_gst)}</strong>
                        </span>
                      )}
                      {ds.highlights?.date_range && <span>Dates: {ds.highlights.date_range}</span>}
                    </div>

                    {ds.active_files?.length > 0 && (
                      <div className="flex flex-wrap items-center gap-1.5 pt-1">
                        <span className="text-[11px] font-semibold text-slate-500">Active Source(s):</span>
                        {ds.active_files.map((af, idx) => (
                          <span
                            key={af.batch_id || `${af.file_name}-${idx}`}
                            className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-emerald-50 border border-emerald-200 text-emerald-700 text-[11px] font-semibold"
                          >
                            <Database className="w-3 h-3" />
                            {af.file_name} ({Number(af.live_rows || 0).toLocaleString("en-IN")} rows)
                          </span>
                        ))}
                      </div>
                    )}
                  </div>

                  <div className="flex flex-wrap items-center gap-2">
                    <button
                      type="button"
                      onClick={() => handlePreviewDataset(ds.table_name)}
                      className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl border border-slate-200 bg-white hover:bg-slate-100 text-slate-700 text-xs font-semibold transition"
                    >
                      <Eye className="w-3.5 h-3.5" />
                      {previewTable === ds.table_name ? "Hide Preview" : "Preview"}
                    </button>

                    <button
                      type="button"
                      disabled={downloadingTable === ds.table_name}
                      onClick={() => handleDownloadDataset(ds.table_name)}
                      className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl bg-teal-600 hover:bg-teal-700 text-white text-xs font-semibold transition disabled:opacity-50"
                    >
                      {downloadingTable === ds.table_name ? (
                        <Loader2 className="w-3.5 h-3.5 animate-spin" />
                      ) : (
                        <Download className="w-3.5 h-3.5" />
                      )}
                      Export Full (.xlsx)
                    </button>

                    <button
                      type="button"
                      disabled={deletingTable === ds.table_name}
                      onClick={() => handleDeleteDataset(ds.table_name)}
                      className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl bg-rose-600 hover:bg-rose-700 text-white text-xs font-semibold transition disabled:opacity-50"
                    >
                      {deletingTable === ds.table_name ? (
                        <Loader2 className="w-3.5 h-3.5 animate-spin" />
                      ) : (
                        <Trash2 className="w-3.5 h-3.5" />
                      )}
                      Delete Dataset
                    </button>
                  </div>
                </div>

                {previewTable === ds.table_name && (
                  <div className="bg-white border border-slate-200 rounded-xl overflow-hidden">
                    {loadingPreview ? (
                      <div className="py-6 text-center text-xs text-slate-400">Loading rows...</div>
                    ) : (
                      <div className="overflow-x-auto max-h-64">
                        <table className="min-w-full text-xs text-left">
                          <thead className="bg-slate-100 text-slate-700 font-semibold sticky top-0">
                            <tr>
                              {previewData.columns.map((col) => (
                                <th key={col} className="px-3 py-2 whitespace-nowrap border-b border-slate-200">
                                  {col}
                                </th>
                              ))}
                            </tr>
                          </thead>
                          <tbody className="divide-y divide-slate-100">
                            {previewData.rows.map((row, rIdx) => (
                              <tr key={rIdx} className="hover:bg-slate-50">
                                {previewData.columns.map((col) => (
                                  <td key={col} className="px-3 py-1.5 whitespace-nowrap text-slate-700">
                                    {row[col] === null || row[col] === undefined ? "-" : String(row[col])}
                                  </td>
                                ))}
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    )}
                  </div>
                )}
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Sync History & Batch Tracking */}
      <div className="bg-white border border-slate-200 rounded-2xl p-4 sm:p-5 shadow-sm space-y-3">
        <div className="flex items-center gap-2 font-bold text-sm text-slate-800">
          <History className="w-4 h-4 text-blue-600" />
          <span>{branchMeta.name} — Data Sync History</span>
        </div>

        {loadingHistory ? (
          <div className="py-6 text-center text-xs text-slate-400">Loading sync history...</div>
        ) : history.length === 0 ? (
          <div className="py-6 text-center text-xs text-slate-400">No sync batches recorded yet.</div>
        ) : (
          <div className="space-y-2.5">
            {history.map((item) => (
              <div
                key={item.batch_id}
                className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 p-3 rounded-xl border border-slate-200 bg-slate-50/70"
              >
                <div className="space-y-0.5">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-bold text-xs text-slate-900">{item.file_name}</span>
                    <span
                      className={`text-[10px] font-bold px-2 py-0.5 rounded-full ${
                        item.status === "ROLLED_BACK" || item.status === "DELETED"
                          ? "bg-rose-100 text-rose-700"
                          : "bg-teal-100 text-teal-800"
                      }`}
                    >
                      {item.status}
                    </span>
                  </div>
                  <div className="text-[11px] text-slate-500">
                    Table: <strong>{item.table_name}</strong> ({item.department}) • PK:{" "}
                    <strong>{item.primary_key_col}</strong> • +{item.rows_inserted} inserted,{" "}
                    {item.rows_updated} updated
                  </div>
                  <div className="text-[10px] text-slate-400">
                    {item.batch_id} • {new Date(item.upload_timestamp).toLocaleString()}
                  </div>
                </div>

                {item.status !== "ROLLED_BACK" && item.status !== "DELETED" && !String(item.batch_id || "").startsWith("ora_") && (
                  <button
                    type="button"
                    disabled={rollingBackId === item.batch_id}
                    onClick={() => handleRollback(item.batch_id)}
                    className="inline-flex items-center justify-center gap-1.5 px-3 py-2 rounded-xl bg-amber-600 hover:bg-amber-700 text-white text-xs font-semibold transition disabled:opacity-50"
                  >
                    {rollingBackId === item.batch_id ? (
                      <Loader2 className="w-3.5 h-3.5 animate-spin" />
                    ) : (
                      <RotateCcw className="w-3.5 h-3.5" />
                    )}
                    Rollback Batch
                  </button>
                )}
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Staff Question Analytics & System Audit Reports */}
      <div className="bg-white border border-slate-200 rounded-2xl p-4 sm:p-5 shadow-sm space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2 font-bold text-sm text-slate-800">
            <BarChart3 className="w-4 h-4 text-teal-600" />
            <span>{branchMeta.name} — Staff Question Analytics &amp; Audit Reports</span>
          </div>
          <button
            type="button"
            onClick={() => refreshAll(activeBranch)}
            className="text-xs font-semibold px-3 py-1.5 rounded-xl bg-slate-100 hover:bg-slate-200 text-slate-700 transition"
          >
            Refresh Reports
          </button>
        </div>

        {loadingAnalytics ? (
          <div className="py-6 text-center text-xs text-slate-400">Loading chatbot analytics...</div>
        ) : !analytics ? (
          <div className="py-6 text-center text-xs text-slate-400">No question analytics available yet.</div>
        ) : (
          <div className="space-y-4">
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
              <div className="rounded-xl border border-slate-200 bg-slate-50/70 p-3">
                <div className="text-slate-500 flex items-center gap-1">
                  <MessageSquare className="w-3.5 h-3.5 text-blue-600" /> Total Queries
                </div>
                <div className="text-lg font-bold text-slate-900 mt-1">{analytics.total_queries}</div>
              </div>
              <div className="rounded-xl border border-slate-200 bg-slate-50/70 p-3">
                <div className="text-slate-500 flex items-center gap-1">
                  <Database className="w-3.5 h-3.5 text-teal-600" /> ERP Data Queries
                </div>
                <div className="text-lg font-bold text-slate-900 mt-1">{analytics.data_queries}</div>
              </div>
              <div className="rounded-xl border border-slate-200 bg-slate-50/70 p-3">
                <div className="text-slate-500 flex items-center gap-1">
                  <ShieldAlert className="w-3.5 h-3.5 text-amber-600" /> Off-Topic / Blocked
                </div>
                <div className="text-lg font-bold text-slate-900 mt-1">
                  {analytics.out_of_scope_queries + analytics.blocked_or_failed}
                </div>
              </div>
              <div className="rounded-xl border border-slate-200 bg-slate-50/70 p-3">
                <div className="text-slate-500 flex items-center gap-1">
                  <Activity className="w-3.5 h-3.5 text-violet-600" /> Avg Latency
                </div>
                <div className="text-lg font-bold text-slate-900 mt-1">{analytics.avg_latency_ms} ms</div>
              </div>
            </div>

            {analytics.language_breakdown && (
              <div className="flex flex-wrap items-center gap-2 text-xs">
                <span className="font-semibold text-slate-600">Languages:</span>
                <span className="px-2.5 py-1 rounded-full bg-blue-50 text-blue-700 font-semibold">
                  English: {analytics.language_breakdown.english || 0}
                </span>
                <span className="px-2.5 py-1 rounded-full bg-teal-50 text-teal-700 font-semibold">
                  Hinglish: {analytics.language_breakdown.hinglish || 0}
                </span>
                <span className="px-2.5 py-1 rounded-full bg-amber-50 text-amber-700 font-semibold">
                  Hindi: {analytics.language_breakdown.hindi_devanagari || 0}
                </span>
              </div>
            )}

            <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
              <div className="border border-slate-200 rounded-xl p-3 space-y-2">
                <div className="text-xs font-bold text-slate-700">Most Asked Staff Questions</div>
                {analytics.top_questions?.length ? (
                  <div className="space-y-1.5 max-h-60 overflow-y-auto">
                    {analytics.top_questions.map((tq, idx) => (
                      <div
                        key={idx}
                        className="flex items-center justify-between gap-2 text-xs bg-slate-50 rounded-lg px-2.5 py-2 border border-slate-100"
                      >
                        <span className="text-slate-800 truncate">{tq.question}</span>
                        <span className="shrink-0 px-2 py-0.5 rounded-full bg-blue-100 text-blue-800 font-bold text-[10px]">
                          {tq.count}×
                        </span>
                      </div>
                    ))}
                  </div>
                ) : (
                  <div className="text-xs text-slate-400 py-3">No questions logged yet.</div>
                )}
              </div>

              <div className="border border-slate-200 rounded-xl p-3 space-y-2">
                <div className="text-xs font-bold text-slate-700">Recent Off-Topic / Blocked Queries</div>
                {analytics.recent_flagged?.length ? (
                  <div className="space-y-1.5 max-h-60 overflow-y-auto">
                    {analytics.recent_flagged.map((rf, idx) => (
                      <div
                        key={idx}
                        className="text-xs bg-amber-50/70 rounded-lg px-2.5 py-2 border border-amber-100 space-y-0.5"
                      >
                        <div className="font-medium text-slate-800 truncate">{rf.question}</div>
                        <div className="text-[10px] text-amber-800 flex items-center justify-between">
                          <span>{rf.reason} • {rf.actor}</span>
                          <span>{rf.timestamp ? new Date(rf.timestamp).toLocaleString() : ""}</span>
                        </div>
                      </div>
                    ))}
                  </div>
                ) : (
                  <div className="text-xs text-slate-400 py-3">No off-topic or blocked queries yet.</div>
                )}
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
