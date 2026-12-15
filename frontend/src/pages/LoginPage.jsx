import React, { Suspense, lazy, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { BadgeCheck, CheckCircle2, Eye, EyeOff, KeyRound, Loader2, Server, Shield, UserPlus } from "lucide-react";
import { getApiBaseUrl, getSavedServerUrl, isNativeApp, setApiBaseUrl, testServerConnection } from "../api/client";
import Tilt3DCard from "../components/3d/Tilt3DCard";
import { useAuth } from "../context/AuthContext";
import { useTheme } from "../context/ThemeContext";

const AutoCoat3DScene = lazy(() => import("../components/3d/AutoCoat3DScene"));

export default function LoginPage() {
  const { login } = useAuth();
  const { themeId, theme, themes, setThemeId, fx3d, toggleFx3d } = useTheme();
  const navigate = useNavigate();

  const [employeeId, setEmployeeId] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [showServerConfig, setShowServerConfig] = useState(false);
  const [serverUrlInput, setServerUrlInput] = useState(() => getSavedServerUrl() || getApiBaseUrl());
  const [testingServer, setTestingServer] = useState(false);
  const [serverStatus, setServerStatus] = useState(null);

  async function handleSaveTestServer() {
    setTestingServer(true);
    setServerStatus(null);
    try {
      const cleaned = setApiBaseUrl(serverUrlInput);
      const res = await testServerConnection(cleaned);
      setServerUrlInput(cleaned);
      setServerStatus({ ok: true, text: `Connected (${res.baseUrl})` });
    } catch (err) {
      setServerStatus({ ok: false, text: err.message || "Connection failed" });
    } finally {
      setTestingServer(false);
    }
  }

  async function handleSubmit(e) {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      await login(employeeId.trim(), password);
      navigate("/select-branch", { replace: true });
    } catch (err) {
      setError(err.message || "Invalid credentials");
    } finally {
      setLoading(false);
    }
  }

  const isPendingError = /pending|awaiting|approval/i.test(error);

  return (
    <div className={`relative overflow-hidden min-h-screen ${theme.heroClass} flex items-center justify-center p-4`}>
      <Suspense fallback={null}>
        <AutoCoat3DScene variant="auth" />
      </Suspense>

      {/* Quick Theme & 3D Preview Pill */}
      <div className="fixed top-4 right-4 z-20 flex items-center gap-2 px-3 py-1.5 rounded-full bg-white/15 backdrop-blur-md border border-white/25 text-white shadow-lg">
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
              className={`w-4 h-4 rounded-full border transition ${
                t.id === themeId ? "ring-2 ring-white scale-110 border-white" : "border-white/40 opacity-75 hover:opacity-100"
              }`}
              style={{ background: t.swatch }}
            />
          ))}
        </div>
      </div>

      <Tilt3DCard maxTilt={4} scale={1.008} className="relative z-10 w-full max-w-md rounded-3xl animate-3d-enter">
        <div className="w-full erp-auth-card backdrop-blur-2xl rounded-3xl border shadow-2xl p-6 sm:p-8 space-y-6">
        <div className="flex items-center gap-3 depth-layer-sm">
          <div className="h-11 px-2 rounded-xl aci-logo-pill border border-slate-200/70 flex items-center justify-center shrink-0 shadow-xs">
            <img
              src="/alfa-logo.png"
              alt="Alfa Cotec Industries"
              className="h-7 w-auto max-w-[60px] object-contain"
            />
          </div>
          <div>
            <h1 className="text-base font-extrabold text-slate-900">Alfa Cotec Industries</h1>
            <p className="text-xs text-slate-500">Secure ERP Dashboard &amp; AI Copilot</p>
          </div>
        </div>

        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label className="block text-xs font-semibold text-slate-700 mb-1.5">
              Employee ID (Registration ID) or Email
            </label>
            <div className="relative">
              <BadgeCheck className="w-4 h-4 text-slate-400 absolute left-3.5 top-3" />
              <input
                type="text"
                value={employeeId}
                onChange={(e) => setEmployeeId(e.target.value)}
                required
                autoComplete="username"
                className="w-full pl-10 pr-3 py-2.5 rounded-xl border border-slate-200 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                placeholder="Enter Employee ID (e.g. ACI-101) or Email"
              />
            </div>
          </div>

          <div>
            <label className="block text-xs font-semibold text-slate-700 mb-1.5">Password</label>
            <div className="relative">
              <KeyRound className="w-4 h-4 text-slate-400 absolute left-3.5 top-3" />
              <input
                type={showPassword ? "text" : "password"}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                required
                autoComplete="current-password"
                className="w-full pl-10 pr-10 py-2.5 rounded-xl border border-slate-200 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                placeholder="Enter password"
              />
              <button
                type="button"
                onClick={() => setShowPassword((prev) => !prev)}
                className="absolute right-3 top-2.5 text-slate-400 hover:text-slate-600"
                title={showPassword ? "Hide password" : "Show password"}
              >
                {showPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
              </button>
            </div>
          </div>

          {error && (
            <div
              className={`text-xs font-medium rounded-xl px-3 py-2.5 border ${
                isPendingError
                  ? "text-amber-800 bg-amber-50 border-amber-200"
                  : "text-rose-700 bg-rose-50 border-rose-200"
              }`}
            >
              {error}
            </div>
          )}

          <button
            type="submit"
            disabled={loading}
            className={`w-full py-3 rounded-xl active:scale-[0.99] text-white font-semibold text-sm flex items-center justify-center gap-2 transition disabled:opacity-60 depth-layer-sm ${theme.ctaBtnClass}`}
          >
            {loading ? <Loader2 className="w-4 h-4 animate-spin" /> : <Shield className="w-4 h-4" />}
            Sign In
          </button>
        </form>

        <div className="pt-4 border-t border-slate-100 space-y-3">
          <div className="flex items-center justify-between text-xs text-slate-500">
            <span>New employee or team member?</span>
            <Link
              to="/register"
              className={`inline-flex items-center gap-1.5 font-semibold hover:underline ${theme.accentTextClass}`}
            >
              <UserPlus className="w-3.5 h-3.5" />
              Register Account
            </Link>
          </div>

          <div className="flex items-center justify-between text-[11px] text-slate-500">
            <button
              type="button"
              onClick={() => setShowServerConfig((prev) => !prev)}
              className="inline-flex items-center gap-1.5 font-semibold text-slate-500 hover:text-slate-800 transition"
            >
              <Server className="w-3.5 h-3.5" />
              <span>Backend Server: {getSavedServerUrl() || (isNativeApp() ? getApiBaseUrl() : "Auto")}</span>
            </button>
            <button
              type="button"
              onClick={() => setShowServerConfig((prev) => !prev)}
              className="font-semibold underline hover:text-slate-800"
            >
              {showServerConfig ? "Hide" : "Configure"}
            </button>
          </div>

          {showServerConfig && (
            <div className="rounded-xl border border-slate-200 bg-slate-50/80 p-3 space-y-2">
              <label className="block text-[11px] font-semibold text-slate-700">
                Backend Server URL (LAN IP or HTTPS Domain)
              </label>
              <div className="flex items-center gap-2">
                <input
                  type="url"
                  value={serverUrlInput}
                  onChange={(e) => setServerUrlInput(e.target.value)}
                  placeholder="http://192.168.1.55:8000"
                  className="flex-1 min-w-0 px-2.5 py-1.5 rounded-lg border border-slate-200 bg-white text-xs focus:outline-none focus:ring-2 focus:ring-blue-500"
                />
                <button
                  type="button"
                  disabled={testingServer}
                  onClick={handleSaveTestServer}
                  className="px-3 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 text-white text-[11px] font-semibold transition disabled:opacity-50 shrink-0"
                >
                  {testingServer ? "Testing..." : "Test & Save"}
                </button>
              </div>
              {serverStatus && (
                <div
                  className={`text-[11px] font-semibold flex items-center gap-1.5 ${
                    serverStatus.ok ? "text-emerald-700" : "text-rose-700"
                  }`}
                >
                  {serverStatus.ok && <CheckCircle2 className="w-3.5 h-3.5 shrink-0" />}
                  <span>{serverStatus.text}</span>
                </div>
              )}
              {getSavedServerUrl() && (
                <button
                  type="button"
                  onClick={() => {
                    setApiBaseUrl("");
                    setServerUrlInput(getApiBaseUrl());
                    setServerStatus({ ok: true, text: "Reset to automatic server detection." });
                  }}
                  className="text-[10px] font-semibold text-slate-500 hover:underline"
                >
                  Reset to Auto
                </button>
              )}
            </div>
          )}
        </div>
        </div>
      </Tilt3DCard>
    </div>
  );
}
