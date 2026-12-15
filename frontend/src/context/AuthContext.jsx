import React, { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { api, getStoredAuth, setStoredAuth } from "../api/client";
import { BRANCH_ALFA, BRANCH_HRBL } from "../constants/branches";

const AuthContext = createContext(null);
const ACTIVE_BRANCH_KEY = "erp_active_branch_v1";

function readStoredBranch() {
  try {
    return sessionStorage.getItem(ACTIVE_BRANCH_KEY) || null;
  } catch {
    return null;
  }
}

function writeStoredBranch(branchId) {
  try {
    if (!branchId) sessionStorage.removeItem(ACTIVE_BRANCH_KEY);
    else sessionStorage.setItem(ACTIVE_BRANCH_KEY, branchId);
  } catch {
    // ignore storage errors
  }
}

export function AuthProvider({ children }) {
  const [user, setUser] = useState(() => getStoredAuth());
  const [authChecking, setAuthChecking] = useState(() => Boolean(getStoredAuth()?.access_token));
  const [rawBranch, setRawBranch] = useState(() => readStoredBranch());

  const allowedBranches = useMemo(() => {
    if (!user) return [];
    if (user.role === "admin") return [BRANCH_ALFA, BRANCH_HRBL];
    return Array.isArray(user.allowed_branches) ? user.allowed_branches : [];
  }, [user]);

  const activeBranch = useMemo(() => {
    if (!user || !rawBranch) return null;
    return allowedBranches.includes(rawBranch) ? rawBranch : null;
  }, [user, rawBranch, allowedBranches]);

  const selectBranch = useCallback(
    (branchId) => {
      if (!branchId) return false;
      if (user && user.role !== "admin" && Array.isArray(user.allowed_branches) && !user.allowed_branches.includes(branchId)) {
        return false;
      }
      writeStoredBranch(branchId);
      setRawBranch(branchId);
      return true;
    },
    [user]
  );

  const clearBranch = useCallback(() => {
    writeStoredBranch(null);
    setRawBranch(null);
  }, []);

  const logout = useCallback(() => {
    writeStoredBranch(null);
    setRawBranch(null);
    setStoredAuth(null);
    setUser(null);
  }, []);

  const refreshUser = useCallback(async () => {
    const stored = getStoredAuth();
    if (!stored?.access_token) {
      setUser(null);
      setAuthChecking(false);
      return null;
    }
    try {
      const profile = await api.getMe();
      const merged = { ...stored, ...profile };
      setStoredAuth(merged);
      setUser(merged);
      return merged;
    } catch {
      writeStoredBranch(null);
      setRawBranch(null);
      setStoredAuth(null);
      setUser(null);
      return null;
    } finally {
      setAuthChecking(false);
    }
  }, []);

  useEffect(() => {
    refreshUser();
  }, [refreshUser]);

  useEffect(() => {
    const handleExpired = () => {
      writeStoredBranch(null);
      setRawBranch(null);
      setUser(null);
    };
    window.addEventListener("erp-auth-expired", handleExpired);
    return () => window.removeEventListener("erp-auth-expired", handleExpired);
  }, []);

  async function login(username, password) {
    const data = await api.login(username, password);
    writeStoredBranch(null);
    setRawBranch(null);
    setStoredAuth(data);
    setUser(data);
    return data;
  }

  async function register(payload) {
    return api.register(payload);
  }

  return (
    <AuthContext.Provider
      value={{
        user,
        authChecking,
        activeBranch,
        allowedBranches,
        selectBranch,
        clearBranch,
        login,
        register,
        logout,
        refreshUser
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
}
