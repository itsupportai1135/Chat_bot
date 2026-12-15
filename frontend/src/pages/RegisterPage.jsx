import React, { Suspense, lazy, useState } from "react";
import { Link } from "react-router-dom";
import {
  ArrowLeft,
  BadgeCheck,
  Building2,
  CheckCircle2,
  Eye,
  EyeOff,
  KeyRound,
  Loader2,
  Mail,
  User,
  UserPlus
} from "lucide-react";
import { BRANCH_ALFA, BRANCH_HRBL } from "../constants/branches";
import { useAuth } from "../context/AuthContext";
import { useTheme } from "../context/ThemeContext";

const AutoCoat3DScene = lazy(() => import("../components/3d/AutoCoat3DScene"));

const DEPARTMENTS = [
  { value: "sales", label: "Sales & Dispatch" },
  { value: "purchase", label: "Purchase & Vendor" },
  { value: "store", label: "Store & Inventory" },
  { value: "production", label: "Production & Quality" },
  { value: "accounts", label: "Accounts & Billing" },
  { value: "management", label: "Management" },
  { value: "general", label: "General Staff" }
];

const BRANCH_CHOICES = [
  { value: BRANCH_ALFA, label: "Alfa Cotec ERP" },
  { value: BRANCH_HRBL, label: "HRBL ALFA COTEC" },
  { value: "both", label: "Both Branches" }
];

const PASSWORD_RULES = [
  { id: "len", shortLabel: "8+ chars", label: "8+ chars", test: (pw) => pw.length >= 8 },
  { id: "upper", shortLabel: "A-Z", label: "Capital (A-Z)", test: (pw) => /[A-Z]/.test(pw) },
  { id: "lower", shortLabel: "a-z", label: "Small (a-z)", test: (pw) => /[a-z]/.test(pw) },
  { id: "digit", shortLabel: "0-9", label: "Number (0-9)", test: (pw) => /[0-9]/.test(pw) },
  { id: "symbol", shortLabel: "@#!", label: "Symbol (@#!)", test: (pw) => /[^A-Za-z0-9\s]/.test(pw) }
];

export default function RegisterPage() {
  const { register } = useAuth();
  const { themeId, theme, themes, setThemeId, fx3d, toggleFx3d } = useTheme();

  const [form, setForm] = useState({
    full_name: "",
    employee_id: "",
    email: "",
    requested_department: "sales",
    requested_branch: BRANCH_ALFA,
    password: "",
    confirmPassword: ""
  });
  const [showPassword, setShowPassword] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [submittedUser, setSubmittedUser] = useState(null);

  function updateField(key, value) {
    setForm((prev) => ({ ...prev, [key]: value }));
  }

  const ruleStates = PASSWORD_RULES.map((rule) => ({
    ...rule,
    passed: rule.test(form.password)
  }));
  const allPasswordRulesPassed = ruleStates.every((r) => r.passed);

  async function handleSubmit(e) {
    e.preventDefault();
    setError("");

    const cleanEmpId = form.employee_id.replace(/\s+/g, "").toUpperCase();
    if (!/^[A-Z0-9_.-]{2,32}$/.test(cleanEmpId)) {
      setError("Employee ID must be 2-32 characters (letters, numbers, -, _, .).");
      return;
    }
    const missingRules = ruleStates.filter((r) => !r.passed).map((r) => r.label);
    if (missingRules.length > 0) {
      setError(
        `Password must include: ${missingRules.join(", ")} (e.g. Rahul@2026).`
      );
      return;
    }
    if (form.password !== form.confirmPassword) {
      setError("Password and Confirm Password do not match.");
      return;
    }

    setLoading(true);
    try {
      const res = await register({
        full_name: form.full_name.trim(),
        employee_id: cleanEmpId,
        email: form.email.trim().toLowerCase(),
        requested_department: form.requested_department,
        requested_branch: form.requested_branch,
        password: form.password
      });
      setSubmittedUser(res.user || { employee_id: cleanEmpId, full_name: form.full_name.trim() });
    } catch (err) {
      setError(err.message || "Registration failed.");
    } finally {
      setLoading(false);
    }
  }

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

      <div className="relative z-10 w-full max-w-md erp-auth-card backdrop-blur-2xl border rounded-3xl shadow-2xl p-6 sm:p-8 space-y-5 animate-3d-enter">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-3">
            <div className="h-11 px-2 rounded-xl aci-logo-pill border border-slate-200/70 flex items-center justify-center shrink-0 shadow-xs">
              <img
                src="/alfa-logo.png"
                alt="Alfa Cotec Industries"
                className="h-7 w-auto max-w-[60px] object-contain"
              />
            </div>
            <div>
              <h1 className="text-base font-extrabold text-slate-900">Create ERP Account</h1>
              <p className="text-xs text-slate-500">Your Employee ID will be your Registration ID</p>
            </div>
          </div>
          <Link
            to="/login"
            className={`inline-flex items-center gap-1 text-xs font-semibold hover:underline ${theme.accentTextClass}`}
          >
            <ArrowLeft className="w-3.5 h-3.5" />
            Sign In
          </Link>
        </div>

        {submittedUser ? (
          <div className="bg-emerald-50 border border-emerald-200 rounded-2xl p-5 space-y-3 text-center">
            <CheckCircle2 className="w-10 h-10 text-emerald-600 mx-auto" />
            <h2 className="text-sm font-bold text-emerald-950">Registration Submitted</h2>
            <div className="inline-block px-3 py-1 rounded-full bg-white border border-emerald-200 text-xs font-bold text-emerald-800">
              Employee / Registration ID: {submittedUser.employee_id || submittedUser.username}
            </div>
            <p className="text-xs text-emerald-800 leading-relaxed">
              Your registration request has been submitted for <span className="font-semibold">Admin Approval</span>.
              Once approved by Admin, you can sign in using this Employee ID and Password.
            </p>
            <Link
              to="/login"
              className="inline-flex items-center justify-center gap-1.5 w-full py-2.5 rounded-xl bg-slate-900 hover:bg-slate-800 text-white text-xs font-semibold transition"
            >
              Back to Sign In
            </Link>
          </div>
        ) : (
          <form onSubmit={handleSubmit} className="space-y-3.5">
            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">Full Name</label>
              <div className="relative">
                <User className="w-4 h-4 text-slate-400 absolute left-3.5 top-2.5" />
                <input
                  type="text"
                  required
                  value={form.full_name}
                  onChange={(e) => updateField("full_name", e.target.value)}
                  placeholder="e.g. Rahul Sharma"
                  className="w-full pl-10 pr-3 py-2 rounded-xl border border-slate-200 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                />
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">
                  Employee ID <span className="text-[10px] font-normal text-slate-400">(Reg ID)</span>
                </label>
                <div className="relative">
                  <BadgeCheck className="w-4 h-4 text-slate-400 absolute left-3.5 top-2.5" />
                  <input
                    type="text"
                    required
                    value={form.employee_id}
                    onChange={(e) => updateField("employee_id", e.target.value.toUpperCase())}
                    placeholder="e.g. ACI-101"
                    className="w-full pl-10 pr-3 py-2 rounded-xl border border-slate-200 text-sm uppercase focus:outline-none focus:ring-2 focus:ring-blue-500"
                  />
                </div>
              </div>

              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">Department</label>
                <div className="relative">
                  <Building2 className="w-4 h-4 text-slate-400 absolute left-3.5 top-2.5 pointer-events-none" />
                  <select
                    value={form.requested_department}
                    onChange={(e) => updateField("requested_department", e.target.value)}
                    className="w-full pl-9 pr-3 py-2 rounded-xl border border-slate-200 text-sm bg-white focus:outline-none focus:ring-2 focus:ring-blue-500"
                  >
                    {DEPARTMENTS.map((d) => (
                      <option key={d.value} value={d.value}>
                        {d.label}
                      </option>
                    ))}
                  </select>
                </div>
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">Company Branch</label>
                <select
                  value={form.requested_branch}
                  onChange={(e) => updateField("requested_branch", e.target.value)}
                  className="w-full px-3 py-2 rounded-xl border border-slate-200 text-sm bg-white focus:outline-none focus:ring-2 focus:ring-blue-500"
                >
                  {BRANCH_CHOICES.map((b) => (
                    <option key={b.value} value={b.value}>
                      {b.label}
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">Work Email</label>
                <div className="relative">
                  <Mail className="w-4 h-4 text-slate-400 absolute left-3.5 top-2.5" />
                  <input
                    type="email"
                    required
                    value={form.email}
                    onChange={(e) => updateField("email", e.target.value)}
                    placeholder="name@company.com"
                    className="w-full pl-10 pr-3 py-2 rounded-xl border border-slate-200 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                  />
                </div>
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">Password</label>
                <div className="relative">
                  <KeyRound className="w-4 h-4 text-slate-400 absolute left-3.5 top-2.5" />
                  <input
                    type={showPassword ? "text" : "password"}
                    required
                    minLength={8}
                    value={form.password}
                    onChange={(e) => updateField("password", e.target.value)}
                    placeholder="Min 8 chars"
                    className="w-full pl-10 pr-9 py-2 rounded-xl border border-slate-200 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                  />
                  <button
                    type="button"
                    onClick={() => setShowPassword((prev) => !prev)}
                    className="absolute right-2.5 top-2.5 text-slate-400 hover:text-slate-600"
                  >
                    {showPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                  </button>
                </div>
              </div>

              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">Confirm Password</label>
                <input
                  type={showPassword ? "text" : "password"}
                  required
                  minLength={8}
                  value={form.confirmPassword}
                  onChange={(e) => updateField("confirmPassword", e.target.value)}
                  placeholder="Re-enter password"
                  className="w-full px-3 py-2 rounded-xl border border-slate-200 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                />
              </div>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-x-2 gap-y-0.5 px-0.5 text-[11px] leading-tight">
              <div className="flex flex-wrap items-center gap-1 text-slate-500">
                {allPasswordRulesPassed ? (
                  <span className="inline-flex items-center gap-1 text-emerald-700 font-semibold">
                    <CheckCircle2 className="w-3 h-3 text-emerald-600 shrink-0" />
                    Strong password
                  </span>
                ) : (
                  <>
                    <span className="text-amber-700 font-medium">Use:</span>
                    {ruleStates.map((rule, idx) => (
                      <span
                        key={rule.id}
                        className={
                          rule.passed
                            ? "text-emerald-700 font-semibold"
                            : form.password.length > 0
                            ? "text-rose-600 font-medium"
                            : "text-slate-500"
                        }
                      >
                        {rule.shortLabel}
                        {idx < ruleStates.length - 1 ? " ·" : ""}
                      </span>
                    ))}
                  </>
                )}
              </div>
              {form.confirmPassword.length > 0 && form.password !== form.confirmPassword && (
                <span className="text-[11px] font-medium text-rose-600">Passwords do not match</span>
              )}
            </div>

            {error && (
              <div className="text-xs font-medium text-rose-700 bg-rose-50 border border-rose-200 rounded-xl px-3 py-2">
                {error}
              </div>
            )}

            <button
              type="submit"
              disabled={loading}
              className={`w-full py-2.5 rounded-xl text-white font-semibold text-sm flex items-center justify-center gap-2 transition disabled:opacity-60 ${theme.ctaBtnClass}`}
            >
              {loading ? <Loader2 className="w-4 h-4 animate-spin" /> : <UserPlus className="w-4 h-4" />}
              Submit Registration Request
            </button>
          </form>
        )}
      </div>
    </div>
  );
}
