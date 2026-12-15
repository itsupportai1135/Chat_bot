import React, { Suspense, lazy } from "react";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import {
  ArrowLeftRight,
  BarChart3,
  Bot,
  Box,
  Building2,
  Factory,
  LogOut,
  Palette,
  ShieldCheck,
  SlidersHorizontal,
  UserCheck
} from "lucide-react";
import { BRANCH_ALFA, BRANCH_LIST, getBranchMeta } from "../constants/branches";
import { useAuth } from "../context/AuthContext";
import { useTheme } from "../context/ThemeContext";

const Scene3DBackdrop = lazy(() => import("./3d/Scene3DBackdrop"));

export default function Layout() {
  const { user, activeBranch, allowedBranches, selectBranch, logout } = useAuth();
  const { themeId, theme, themes, setThemeId, fx3d, toggleFx3d } = useTheme();
  const navigate = useNavigate();
  const location = useLocation();
  const isChatRoute = location.pathname.startsWith("/chat");
  const isAdmin = user?.role === "admin";
  const canDashboard = isAdmin || user?.can_view_dashboard !== false;
  const canChatbot = isAdmin || user?.can_use_chatbot !== false;
  const approvedCount = Array.isArray(user?.allowed_tables) ? user.allowed_tables.length : 0;
  const branchMeta = getBranchMeta(activeBranch);
  const canSwitchBranch = isAdmin || allowedBranches.length > 1;

  const handleLogout = () => {
    if (logout) logout();
    navigate("/login", { replace: true });
  };

  const navLinkClass = ({ isActive }) =>
    `flex items-center gap-3 px-4 py-3 rounded-xl text-sm font-medium transition-all duration-200 ${
      isActive
        ? `${theme.navActiveClass} translate-x-0.5`
        : "text-slate-600 hover:bg-slate-100 hover:text-slate-900 hover:translate-x-1"
    }`;

  const mobileNavClass = ({ isActive }) =>
    `flex flex-col items-center justify-center flex-1 py-2 text-xs font-medium transition-colors ${
      isActive ? theme.mobileActiveClass : "text-slate-500 hover:text-slate-800"
    }`;

  return (
    <div className="relative min-h-screen flex flex-col md:flex-row">
      {/* Ambient Full-Screen 3D Holographic Backdrop for Dashboard & Admin Workspaces */}
      {fx3d && !isChatRoute && (
        <div
          aria-hidden="true"
          className="pointer-events-none fixed inset-0 md:left-64 z-0 overflow-hidden opacity-75"
        >
          <Suspense fallback={null}>
            <Scene3DBackdrop variant="chat" />
          </Suspense>
        </div>
      )}

      {/* Desktop Sidebar */}
      <aside className={`hidden md:flex md:w-64 md:flex-col md:fixed md:inset-y-0 ${theme.sidebarClass} border-r border-slate-200 z-30 shadow-sm`}>
        <div className="flex items-center gap-3 px-4 py-4 border-b border-slate-100">
          <div className="h-9 px-2 rounded-xl aci-logo-pill border border-slate-200/70 flex items-center justify-center shrink-0 shadow-xs animate-3d-float">
            <img
              src="/alfa-logo.png"
              alt="Alfa Cotec Industries"
              className="h-6 w-auto max-w-[54px] object-contain"
            />
          </div>
          <div className="min-w-0">
            <h1 className="text-sm font-extrabold text-slate-900 leading-tight">
              Alfa Cotec Industries
            </h1>
            <p className="text-[11px] text-slate-500 truncate">ERP Intelligence &amp; AI</p>
          </div>
        </div>

        <div className="px-4 pt-3 pb-1 space-y-2">
          <div className="rounded-xl border border-slate-200 bg-slate-50/90 p-2.5 space-y-2">
            <div className="flex items-center justify-between text-[10px] font-bold uppercase tracking-wider text-slate-500">
              <span>Active Section</span>
              <button
                type="button"
                onClick={() => navigate("/select-branch")}
                className="inline-flex items-center gap-1 text-blue-600 hover:text-blue-700 font-semibold normal-case tracking-normal"
              >
                <ArrowLeftRight className="w-3 h-3" />
                Switch
              </button>
            </div>
            <div className="grid grid-cols-1 gap-1.5">
              {BRANCH_LIST.map((b) => {
                const isSelected = activeBranch === b.id;
                const hasAccess = isAdmin || allowedBranches.includes(b.id);
                if (!hasAccess) return null;
                return (
                  <button
                    key={b.id}
                    type="button"
                    onClick={() => selectBranch(b.id)}
                    className={`w-full flex items-center justify-between gap-2 px-2.5 py-2 rounded-lg text-xs font-bold border transition ${
                      isSelected
                        ? b.activePillClass
                        : "bg-white text-slate-700 border-slate-200 hover:bg-slate-100"
                    }`}
                  >
                    <span className="inline-flex items-center gap-1.5 truncate">
                      {b.id === BRANCH_ALFA ? <Factory className="w-3.5 h-3.5 shrink-0" /> : <Building2 className="w-3.5 h-3.5 shrink-0" />}
                      <span className="truncate">{b.name}</span>
                    </span>
                    {isSelected && <span className="w-2 h-2 rounded-full bg-white shrink-0" />}
                  </button>
                );
              })}
            </div>
          </div>
        </div>

        <nav className="flex-1 px-4 py-3 space-y-1.5">
          {canDashboard && (
            <NavLink to="/dashboard" className={navLinkClass}>
              <BarChart3 className="w-5 h-5" />
              <span>Dashboard</span>
            </NavLink>
          )}

          {canChatbot && (
            <NavLink to="/chat" className={navLinkClass}>
              <Bot className="w-5 h-5" />
              <span>ERP Chatbot</span>
            </NavLink>
          )}

          {isAdmin && (
            <NavLink to="/admin" className={navLinkClass}>
              <SlidersHorizontal className="w-5 h-5" />
              <span>Admin Control</span>
            </NavLink>
          )}
        </nav>

        <div className="p-4 border-t border-slate-100 space-y-3">
          {/* Live Theme Switcher + 3D FX Toggle */}
          <div className="rounded-xl border border-slate-200 bg-slate-50 p-2.5 space-y-2">
            <div className="flex items-center justify-between text-[11px] font-semibold text-slate-600">
              <span className="inline-flex items-center gap-1.5">
                <Palette className="w-3.5 h-3.5" />
                Theme
              </span>
              <div className="flex items-center gap-1.5">
                <button
                  type="button"
                  onClick={toggleFx3d}
                  title="Toggle 3D WebGL & Depth Effects"
                  className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-bold border transition ${
                    fx3d
                      ? "bg-indigo-600 text-white border-indigo-600 shadow-xs"
                      : "bg-white text-slate-500 border-slate-200 hover:text-slate-800"
                  }`}
                >
                  <Box className="w-2.5 h-2.5" />
                  3D {fx3d ? "ON" : "OFF"}
                </button>
                <span className="text-[10px] font-bold text-slate-800">{theme.label}</span>
              </div>
            </div>
            <div className="grid grid-cols-4 gap-1.5">
              {Object.values(themes).map((t) => {
                const active = t.id === themeId;
                return (
                  <button
                    key={t.id}
                    type="button"
                    onClick={() => setThemeId(t.id)}
                    title={`Switch to ${t.label} theme`}
                    className={`flex items-center justify-center gap-1 py-1.5 rounded-lg text-[10px] font-semibold border transition ${
                      active
                        ? "border-slate-900 bg-white shadow-xs text-slate-900"
                        : "border-transparent hover:bg-white/70 text-slate-500"
                    }`}
                  >
                    <span
                      className="w-3.5 h-3.5 rounded-full shrink-0 border border-black/15"
                      style={{ background: t.swatch }}
                    />
                  </button>
                );
              })}
            </div>
          </div>

          <div className="space-y-2.5">
            <div
              className={`px-3 py-2 rounded-lg text-xs font-semibold space-y-0.5 ${
                isAdmin ? "bg-emerald-50 text-emerald-800" : "bg-blue-50 text-blue-800"
              }`}
            >
              <div className="flex items-center gap-2">
                {isAdmin ? (
                  <ShieldCheck className="w-4 h-4 shrink-0" />
                ) : (
                  <UserCheck className="w-4 h-4 shrink-0" />
                )}
                <span className="truncate">{user?.full_name || user?.employee_id || user?.username || "Signed In"}</span>
              </div>
              <div className="text-[10px] opacity-80 pl-6">
                {isAdmin
                  ? `Admin • All Datasets`
                  : `${user?.employee_id ? `${user.employee_id} • ` : ""}${
                      user?.access_mode === "all"
                        ? "Full Read Access"
                        : `${approvedCount} Dataset${approvedCount === 1 ? "" : "s"}`
                    }`}
              </div>
            </div>

            <button
              onClick={handleLogout}
              className="w-full flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl border border-slate-200 text-slate-700 hover:bg-red-50 hover:text-red-600 hover:border-red-200 text-sm font-medium transition-colors"
            >
              <LogOut className="w-4 h-4" />
              <span>Logout</span>
            </button>
          </div>
        </div>
      </aside>

      {/* Mobile Top Header */}
      <header className="md:hidden sticky top-0 z-30 bg-white border-b border-slate-200 px-3 py-2.5 space-y-2">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2 min-w-0">
            <div className="h-8 px-1.5 rounded-lg aci-logo-pill border border-slate-200/70 flex items-center justify-center shrink-0 shadow-xs">
              <img
                src="/alfa-logo.png"
                alt="Alfa Cotec Industries"
                className="h-5 w-auto max-w-[44px] object-contain"
              />
            </div>
            <div className="min-w-0">
              <div className="font-extrabold text-slate-900 text-xs truncate">
                Alfa Cotec Industries
              </div>
              <div className="text-[10px] font-bold text-slate-500 truncate">
                {branchMeta.name}
              </div>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={toggleFx3d}
              title="Toggle 3D FX"
              className={`inline-flex items-center gap-1 px-2 py-1 rounded-full text-[10px] font-bold border transition ${
                fx3d
                  ? "bg-indigo-600 text-white border-indigo-600"
                  : "bg-slate-100 text-slate-500 border-slate-200"
              }`}
            >
              <Box className="w-3 h-3" />
              3D
            </button>
            <div className="inline-flex items-center gap-1 px-1.5 py-1 rounded-full bg-slate-100 border border-slate-200">
              {Object.values(themes).map((t) => (
                <button
                  key={t.id}
                  type="button"
                  onClick={() => setThemeId(t.id)}
                  title={`${t.label} theme`}
                  className={`w-4 h-4 rounded-full border transition ${
                    t.id === themeId ? "ring-2 ring-slate-900 scale-110 border-white" : "border-black/15 opacity-75"
                  }`}
                  style={{ background: t.swatch }}
                />
              ))}
            </div>

            <div className="flex items-center gap-1.5">
              <span
                className={`inline-flex items-center gap-1 px-2 py-1 rounded-full text-[11px] font-semibold ${
                  isAdmin ? "bg-emerald-50 text-emerald-700" : "bg-blue-50 text-blue-700"
                }`}
              >
                {isAdmin ? <ShieldCheck className="w-3.5 h-3.5" /> : <UserCheck className="w-3.5 h-3.5" />}
                {user?.employee_id || user?.username || "User"}
              </span>
              <button
                onClick={handleLogout}
                className="p-1.5 rounded-lg text-slate-500 hover:text-red-600 hover:bg-red-50"
                title="Logout"
              >
                <LogOut className="w-4 h-4" />
              </button>
            </div>
          </div>
        </div>

        {canSwitchBranch && (
          <div className="flex items-center gap-1.5">
            {BRANCH_LIST.map((b) => {
              const hasAccess = isAdmin || allowedBranches.includes(b.id);
              if (!hasAccess) return null;
              const isSelected = activeBranch === b.id;
              return (
                <button
                  key={b.id}
                  type="button"
                  onClick={() => selectBranch(b.id)}
                  className={`flex-1 py-1.5 px-2.5 rounded-lg text-[11px] font-bold border transition truncate ${
                    isSelected ? b.activePillClass : "bg-slate-50 text-slate-600 border-slate-200"
                  }`}
                >
                  {b.name}
                </button>
              );
            })}
          </div>
        )}
      </header>

      {/* Main Page Content */}
      <main className="relative z-10 flex-1 min-w-0 w-full md:pl-64 pb-20 md:pb-8">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-6">
          <Outlet />
        </div>
      </main>

      {/* Mobile Bottom Navigation */}
      <nav className="md:hidden fixed bottom-0 inset-x-0 bg-white border-t border-slate-200 flex items-center justify-around z-30">
        {canDashboard && (
          <NavLink to="/dashboard" className={mobileNavClass}>
            <BarChart3 className="w-5 h-5 mb-0.5" />
            <span>Dashboard</span>
          </NavLink>
        )}

        {canChatbot && (
          <NavLink to="/chat" className={mobileNavClass}>
            <Bot className="w-5 h-5 mb-0.5" />
            <span>Chatbot</span>
          </NavLink>
        )}

        {isAdmin && (
          <NavLink to="/admin" className={mobileNavClass}>
            <SlidersHorizontal className="w-5 h-5 mb-0.5" />
            <span>Admin</span>
          </NavLink>
        )}
      </nav>
    </div>
  );
}
