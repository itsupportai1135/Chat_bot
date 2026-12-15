import React, { useEffect } from "react";
import { Navigate, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { App as CapApp } from "@capacitor/app";
import { Loader2, ShieldAlert } from "lucide-react";
import { isNativeApp } from "./api/client";
import Layout from "./components/Layout";
import { AuthProvider, useAuth } from "./context/AuthContext";
import { ThemeProvider } from "./context/ThemeContext";
import AdminPage from "./pages/AdminPage";
import BranchSelectPage from "./pages/BranchSelectPage";
import ChatPage from "./pages/ChatPage";
import DashboardPage from "./pages/DashboardPage";
import LoginPage from "./pages/LoginPage";
import RegisterPage from "./pages/RegisterPage";

function homePathForUser(user) {
  if (!user) return "/login";
  if (user.role === "admin" || user.can_view_dashboard !== false) return "/dashboard";
  if (user.can_use_chatbot !== false) return "/chat";
  return "/dashboard";
}

function RequireAuth({ children }) {
  const { user, authChecking } = useAuth();
  if (authChecking) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-slate-50 text-slate-600 gap-2">
        <Loader2 className="w-5 h-5 animate-spin text-blue-600" />
        <span className="text-sm font-medium">Verifying access permissions...</span>
      </div>
    );
  }
  if (!user?.access_token) {
    return <Navigate to="/login" replace />;
  }
  return children;
}

function RequireBranch({ children }) {
  const { activeBranch } = useAuth();
  if (!activeBranch) {
    return <Navigate to="/select-branch" replace />;
  }
  return children;
}

function RedirectIfAuthenticated({ children }) {
  const { user, authChecking, activeBranch } = useAuth();
  if (!authChecking && user?.access_token) {
    return <Navigate to={activeBranch ? homePathForUser(user) : "/select-branch"} replace />;
  }
  return children;
}

function RequireAdmin({ children }) {
  const { user } = useAuth();
  if (user?.role !== "admin") {
    return <Navigate to={homePathForUser(user)} replace />;
  }
  return children;
}

function ModuleDisabledCard({ title }) {
  return (
    <div className="bg-white border border-amber-200 rounded-2xl p-8 text-center space-y-2 max-w-lg mx-auto mt-10">
      <ShieldAlert className="w-8 h-8 text-amber-500 mx-auto" />
      <h2 className="text-sm font-bold text-slate-900">{title} Access Disabled</h2>
      <p className="text-xs text-slate-500">
        Admin has not enabled permission for this module on your account. Please contact your Administrator.
      </p>
    </div>
  );
}

function RequireDashboard({ children }) {
  const { user } = useAuth();
  if (user?.role !== "admin" && user?.can_view_dashboard === false) {
    if (user?.can_use_chatbot !== false) return <Navigate to="/chat" replace />;
    return <ModuleDisabledCard title="Dashboard" />;
  }
  return children;
}

function RequireChatbot({ children }) {
  const { user } = useAuth();
  if (user?.role !== "admin" && user?.can_use_chatbot === false) {
    if (user?.can_view_dashboard !== false) return <Navigate to="/dashboard" replace />;
    return <ModuleDisabledCard title="ERP Chatbot" />;
  }
  return children;
}

function AndroidBackButtonHandler() {
  const navigate = useNavigate();
  const location = useLocation();

  useEffect(() => {
    if (!isNativeApp()) return;
    let listenerHandle = null;
    CapApp.addListener("backButton", ({ canGoBack }) => {
      const rootPaths = ["/login", "/select-branch", "/dashboard"];
      if (canGoBack && !rootPaths.includes(location.pathname)) {
        navigate(-1);
      } else if (location.pathname !== "/select-branch" && location.pathname !== "/login") {
        navigate("/select-branch");
      } else {
        CapApp.exitApp();
      }
    }).then((h) => {
      listenerHandle = h;
    });
    return () => {
      listenerHandle?.remove?.();
    };
  }, [location.pathname, navigate]);

  return null;
}

export default function App() {
  return (
    <ThemeProvider>
      <AuthProvider>
        <AndroidBackButtonHandler />
        <Routes>
          <Route
            path="/login"
            element={
              <RedirectIfAuthenticated>
                <LoginPage />
              </RedirectIfAuthenticated>
            }
          />
          <Route
            path="/register"
            element={
              <RedirectIfAuthenticated>
                <RegisterPage />
              </RedirectIfAuthenticated>
            }
          />
          <Route
            path="/select-branch"
            element={
              <RequireAuth>
                <BranchSelectPage />
              </RequireAuth>
            }
          />
          <Route
            path="/"
            element={
              <RequireAuth>
                <RequireBranch>
                  <Layout />
                </RequireBranch>
              </RequireAuth>
            }
          >
            <Route index element={<Navigate to="/dashboard" replace />} />
            <Route
              path="dashboard"
              element={
                <RequireDashboard>
                  <DashboardPage />
                </RequireDashboard>
              }
            />
            <Route
              path="chat"
              element={
                <RequireChatbot>
                  <ChatPage />
                </RequireChatbot>
              }
            />
            <Route
              path="admin"
              element={
                <RequireAdmin>
                  <AdminPage />
                </RequireAdmin>
              }
            />
          </Route>
          <Route path="*" element={<Navigate to="/dashboard" replace />} />
        </Routes>
      </AuthProvider>
    </ThemeProvider>
  );
}
