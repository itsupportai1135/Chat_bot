import React, { Suspense, lazy, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  ArrowRight,
  BarChart3,
  Building2,
  Database,
  Factory,
  Layers,
  Loader2,
  Lock,
  LogOut,
  MessageSquare,
  ShieldCheck,
  SlidersHorizontal,
  Sparkles,
  UserCheck
} from "lucide-react";
import AnimatedCounter from "../components/3d/AnimatedCounter";
import Flip3DCard from "../components/3d/Flip3DCard";
import { api } from "../api/client";
import { BRANCH_ALFA, BRANCH_LIST } from "../constants/branches";
import { useAuth } from "../context/AuthContext";
import { useTheme } from "../context/ThemeContext";

const AutoCoat3DScene = lazy(() => import("../components/3d/AutoCoat3DScene"));

export default function BranchSelectPage() {
  const { user, allowedBranches, selectBranch, logout } = useAuth();
  const { theme, themes, themeId, setThemeId, fx3d, toggleFx3d } = useTheme();
  const navigate = useNavigate();

  const [branchStats, setBranchStats] = useState([]);
  const [loading, setLoading] = useState(true);
  const [flippedMap, setFlippedMap] = useState({});

  const isAdmin = user?.role === "admin";
  const canDashboard = isAdmin || user?.can_view_dashboard !== false;
  const canChatbot = isAdmin || user?.can_use_chatbot !== false;

  function toggleFlip(branchId) {
    setFlippedMap((prev) => ({ ...prev, [branchId]: !prev[branchId] }));
  }

  useEffect(() => {
    let active = true;
    setLoading(true);
    api
      .getBranches()
      .then((res) => {
        if (active) setBranchStats(res?.branches || []);
      })
      .catch(() => {
        if (active) setBranchStats([]);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  function getStatsFor(branchId) {
    return branchStats.find((b) => b.id === branchId);
  }

  function handleEnterBranch(branchId, targetRoute = null) {
    if (!selectBranch(branchId)) return;
    if (targetRoute) {
      navigate(targetRoute, { replace: true });
      return;
    }
    if (canDashboard) navigate("/dashboard", { replace: true });
    else if (canChatbot) navigate("/chat", { replace: true });
    else navigate("/dashboard", { replace: true });
  }

  function handleLogout() {
    logout();
    navigate("/login", { replace: true });
  }

  return (
    <div className={`relative overflow-hidden min-h-screen ${theme.heroClass} flex flex-col justify-between p-4 sm:p-8`}>
      <Suspense fallback={null}>
        <AutoCoat3DScene variant="branches" />
      </Suspense>
      <div className="relative z-10 max-w-5xl w-full mx-auto space-y-6 my-auto">
        {/* Top Company Header */}
        <div className="bg-white/10 backdrop-blur-md border border-white/15 rounded-2xl p-4 sm:p-5 flex flex-wrap items-center justify-between gap-4 text-white">
          <div className="flex items-center gap-3">
            <div className="h-11 px-2.5 rounded-xl aci-logo-pill flex items-center justify-center shrink-0 shadow-xs">
              <img
                src="/alfa-logo.png"
                alt="Alfa Cotec Industries"
                className="h-7 w-auto max-w-[60px] object-contain"
              />
            </div>
            <div>
              <h1 className="text-base sm:text-lg font-extrabold tracking-tight">
                Alfa Cotec Industries — Select Company Section
              </h1>
              <p className="text-xs text-slate-200/90">
                Choose a branch workspace below. Each branch keeps completely separate database tables, dashboards, and AI chat.
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2.5">
            <div className="inline-flex items-center gap-2 px-2.5 py-1.5 rounded-xl bg-white/10 border border-white/20">
              <button
                type="button"
                onClick={toggleFx3d}
                className={`px-2 py-0.5 rounded-full text-[10px] font-bold transition ${
                  fx3d ? "aci-logo-pill shadow-xs" : "bg-white/15 text-slate-200"
                }`}
              >
                3D {fx3d ? "ON" : "OFF"}
              </button>
              <div className="flex items-center gap-1.5">
                {Object.values(themes).map((t) => (
                  <button
                    key={t.id}
                    type="button"
                    onClick={() => setThemeId(t.id)}
                    title={`${t.label} theme`}
                    className={`w-3.5 h-3.5 rounded-full border transition ${
                      t.id === themeId
                        ? "ring-2 ring-white scale-110 border-white"
                        : "border-white/40 opacity-75 hover:opacity-100"
                    }`}
                    style={{ background: t.swatch }}
                  />
                ))}
              </div>
            </div>
            <span
              className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-semibold border ${
                isAdmin
                  ? "bg-emerald-500/20 border-emerald-400/40 text-emerald-100"
                  : "bg-blue-500/20 border-blue-400/40 text-blue-100"
              }`}
            >
              {isAdmin ? <ShieldCheck className="w-4 h-4" /> : <UserCheck className="w-4 h-4" />}
              {user?.full_name || user?.employee_id || user?.username}
            </span>
            <button
              type="button"
              onClick={handleLogout}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-white/10 hover:bg-rose-500/30 border border-white/20 text-xs font-semibold text-white transition"
            >
              <LogOut className="w-3.5 h-3.5" />
              Logout
            </button>
          </div>
        </div>

        {/* Two Branch Cards with 3D Flip Animation */}
        {loading ? (
          <div className="bg-white rounded-3xl p-12 text-center text-slate-500 flex items-center justify-center gap-2 shadow-2xl">
            <Loader2 className="w-5 h-5 animate-spin text-blue-600" />
            <span className="text-sm font-medium">Loading company sections...</span>
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-5 items-stretch">
            {BRANCH_LIST.map((branch, idx) => {
              const stats = getStatsFor(branch.id);
              const hasAccess = isAdmin || allowedBranches.includes(branch.id);
              const isAlfa = branch.id === BRANCH_ALFA;
              const dsCount = stats?.dataset_count ?? 0;
              const recCount = stats?.total_records ?? 0;
              const isFlipped = Boolean(flippedMap[branch.id]);

              const frontFace = (
                <div
                  onClick={(e) => {
                    if (e.target.closest("button, a")) return;
                    toggleFlip(branch.id);
                  }}
                  className={`relative h-full backdrop-blur-xl rounded-3xl border-2 p-6 sm:p-7 shadow-2xl flex flex-col justify-between gap-6 transition cursor-pointer select-none ${
                    isAlfa ? "erp-branch-card-alfa" : "erp-branch-card-hrbl"
                  } ${hasAccess ? "" : "opacity-85"}`}
                >
                  <div
                    aria-hidden="true"
                    className="pointer-events-none absolute inset-0 rounded-[inherit] overflow-hidden z-0"
                  >
                    <div
                      className={`erp-top-beam bg-gradient-to-r ${
                        isAlfa ? "from-blue-500 via-indigo-500 to-cyan-400" : "from-teal-500 via-emerald-500 to-cyan-400"
                      }`}
                    />
                  </div>
                  <div className="relative z-10 space-y-4 pt-0.5">
                    <div className="flex items-start justify-between gap-2">
                      <div className="flex items-center gap-3 min-w-0">
                        <div className={`w-12 h-12 rounded-2xl flex items-center justify-center shadow-md shrink-0 depth-layer-md ${branch.iconBgClass}`}>
                          {isAlfa ? <Factory className="w-6 h-6" /> : <Building2 className="w-6 h-6" />}
                        </div>
                        <div className="min-w-0">
                          <span className={`inline-block text-[10px] font-extrabold uppercase tracking-wider px-2.5 py-0.5 rounded-full border ${branch.badgeClass}`}>
                            {branch.code} • DB Schema: {branch.schema}
                          </span>
                          <h2 className="text-xl font-extrabold text-slate-900 mt-1 truncate">{branch.name}</h2>
                        </div>
                      </div>
                    </div>

                    <p className="text-xs sm:text-sm text-slate-600 leading-relaxed">
                      {isAlfa
                        ? "Alfa Cotec ERP branch workspace — cleared of static Excel files (awaiting live Oracle ALFA connection)."
                        : "Dedicated HRBL ALFA COTEC branch workspace — live read-only Oracle ERP Sales & Purchase datasets, KPIs, and AI Chatbot."}
                    </p>

                    <div className="grid grid-cols-2 gap-3 depth-layer-sm">
                      <div className="rounded-2xl erp-kpi-tile border p-3.5">
                        <div className="flex items-center gap-1.5 text-[11px] font-semibold text-slate-500">
                          <Database className={`w-3.5 h-3.5 ${isAlfa ? "text-blue-500" : "text-teal-500"}`} />
                          Active Datasets
                        </div>
                        <div className="text-xl font-extrabold text-slate-900 mt-1 tabular-nums">
                          {hasAccess ? <AnimatedCounter value={dsCount} /> : "—"}
                        </div>
                      </div>
                      <div className="rounded-2xl erp-kpi-tile border p-3.5">
                        <div className="flex items-center gap-1.5 text-[11px] font-semibold text-slate-500">
                          <Layers className={`w-3.5 h-3.5 ${isAlfa ? "text-indigo-500" : "text-emerald-500"}`} />
                          Total Records
                        </div>
                        <div className="text-xl font-extrabold text-slate-900 mt-1 tabular-nums">
                          {hasAccess ? <AnimatedCounter value={recCount} /> : "—"}
                        </div>
                      </div>
                    </div>
                  </div>

                  {hasAccess ? (
                    <div className="relative z-10 space-y-2.5 depth-layer-sm">
                      <button
                        type="button"
                        onClick={() => handleEnterBranch(branch.id)}
                        className={`w-full py-3.5 px-5 rounded-2xl text-sm font-bold flex items-center justify-center gap-2 transition shadow-md text-white ${
                          isAlfa
                            ? "bg-gradient-to-r from-blue-600 via-blue-600 to-indigo-600 hover:brightness-110 shadow-blue-600/25"
                            : "bg-gradient-to-r from-teal-600 via-teal-600 to-emerald-600 hover:brightness-110 shadow-teal-600/25"
                        }`}
                      >
                        <span>Open {branch.name}</span>
                        <ArrowRight className="w-4 h-4" />
                      </button>

                      {isAdmin && (
                        <button
                          type="button"
                          onClick={() => handleEnterBranch(branch.id, "/admin")}
                          className="w-full py-2.5 px-4 rounded-xl border erp-branch-secondary-btn text-xs font-semibold flex items-center justify-center gap-1.5 transition"
                        >
                          <SlidersHorizontal className="w-3.5 h-3.5" />
                          Oracle Sync &amp; Admin Control for {branch.name}
                        </button>
                      )}
                    </div>
                  ) : (
                    <div className="relative z-10 rounded-2xl border border-amber-200 bg-amber-50 p-3.5 flex items-center gap-2.5 text-xs text-amber-900 font-medium">
                      <Lock className="w-4 h-4 text-amber-600 shrink-0" />
                      <span>Branch access not assigned to your Employee ID. Ask Admin to enable {branch.name}.</span>
                    </div>
                  )}
                </div>
              );

              const backFace = (
                <div
                  onClick={(e) => {
                    if (e.target.closest("button, a")) return;
                    toggleFlip(branch.id);
                  }}
                  className={`h-full rounded-3xl border-2 p-6 sm:p-7 shadow-2xl flex flex-col justify-between gap-4 text-white cursor-pointer select-none overflow-y-auto ${
                    isAlfa
                      ? "bg-gradient-to-br from-slate-900 via-blue-950 to-indigo-950 border-blue-400/50"
                      : "bg-gradient-to-br from-slate-900 via-teal-950 to-emerald-950 border-teal-400/50"
                  }`}
                >
                  <div className="space-y-4">
                    <div className="flex items-start justify-between gap-2">
                      <div className="flex items-center gap-3 min-w-0">
                        <div className={`w-11 h-11 rounded-2xl flex items-center justify-center shadow-lg shrink-0 depth-layer-md ${branch.iconBgClass}`}>
                          <Sparkles className="w-5 h-5" />
                        </div>
                        <div className="min-w-0">
                          <span className="inline-block text-[10px] font-extrabold uppercase tracking-wider px-2.5 py-0.5 rounded-full bg-white/10 border border-white/20 text-cyan-200">
                            {branch.code} • {branch.schema}
                          </span>
                          <h3 className="text-lg font-extrabold text-white mt-1 truncate">{branch.name}</h3>
                        </div>
                      </div>
                    </div>

                    <div className="grid grid-cols-3 gap-2.5 depth-layer-sm">
                      <div className="rounded-xl bg-white/10 border border-white/15 p-2.5">
                        <div className="text-[10px] uppercase tracking-wider text-slate-300">Tables</div>
                        <div className="text-base font-extrabold tabular-nums mt-0.5">{hasAccess ? dsCount : "—"}</div>
                      </div>
                      <div className="rounded-xl bg-white/10 border border-white/15 p-2.5">
                        <div className="text-[10px] uppercase tracking-wider text-slate-300">Rows</div>
                        <div className="text-base font-extrabold tabular-nums mt-0.5">
                          {hasAccess ? recCount.toLocaleString("en-IN") : "—"}
                        </div>
                      </div>
                      <div className="rounded-xl bg-white/10 border border-white/15 p-2.5">
                        <div className="text-[10px] uppercase tracking-wider text-slate-300">Isolation</div>
                        <div className="text-xs font-bold text-emerald-300 mt-1">100% Isolated</div>
                      </div>
                    </div>

                    <div className="rounded-xl bg-white/5 border border-white/10 px-3.5 py-2.5 text-[11px] text-slate-200 leading-relaxed">
                      Zero cross-branch mixing. Dedicated KPI cache, schema tables, live Oracle ERP sync pipeline, and branch-aware AI Chatbot prompts.
                    </div>
                  </div>

                  <div className="space-y-2 depth-layer-sm">
                    {hasAccess ? (
                      <>
                        <div className="grid grid-cols-2 gap-2.5">
                          {canDashboard && (
                            <button
                              type="button"
                              onClick={() => handleEnterBranch(branch.id, "/dashboard")}
                              className={`py-2.5 px-3 rounded-xl text-xs font-bold flex items-center justify-center gap-1.5 transition shadow-md ${
                                isAlfa
                                  ? "bg-blue-500 hover:bg-blue-400 text-white"
                                  : "bg-teal-500 hover:bg-teal-400 text-white"
                              }`}
                            >
                              <BarChart3 className="w-3.5 h-3.5" />
                              <span>Dashboard</span>
                            </button>
                          )}
                          {canChatbot && (
                            <button
                              type="button"
                              onClick={() => handleEnterBranch(branch.id, "/chat")}
                              className="py-2.5 px-3 rounded-xl text-xs font-bold bg-white/15 hover:bg-white/25 border border-white/20 text-white flex items-center justify-center gap-1.5 transition"
                            >
                              <MessageSquare className="w-3.5 h-3.5" />
                              <span>AI Copilot</span>
                            </button>
                          )}
                        </div>
                        {isAdmin && (
                          <button
                            type="button"
                            onClick={() => handleEnterBranch(branch.id, "/admin")}
                            className="w-full py-2 px-3 rounded-xl bg-white/10 hover:bg-white/20 border border-white/15 text-[11px] font-semibold text-cyan-100 flex items-center justify-center gap-1.5 transition"
                          >
                            <SlidersHorizontal className="w-3.5 h-3.5" />
                            <span>Manage Oracle Sync &amp; Permissions</span>
                          </button>
                        )}
                      </>
                    ) : (
                      <div className="rounded-xl border border-amber-400/40 bg-amber-500/20 p-3 text-xs text-amber-100 flex items-center gap-2">
                        <Lock className="w-4 h-4 shrink-0" />
                        <span>Access restricted for this branch</span>
                      </div>
                    )}
                  </div>
                </div>
              );

              return (
                <Flip3DCard
                  key={branch.id}
                  flipped={isFlipped}
                  front={frontFace}
                  back={backFace}
                  delayMs={idx * 160}
                  maxTilt={4}
                  glowColor={isAlfa ? "rgba(59, 130, 246, 0.2)" : "rgba(20, 184, 166, 0.2)"}
                />
              );
            })}
          </div>
        )}
      </div>

      <div className="text-center text-[11px] text-slate-300/80 pt-4">
        Isolated Multi-Branch ERP Architecture • Data between Alfa Cotec ERP and HRBL ALFA COTEC is never combined
      </div>
    </div>
  );
}
