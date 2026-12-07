"use client";
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import {
  authApi,
  getSelectedTenantId,
  refreshSession,
  setAccessToken,
  setSelectedTenantId,
} from "@/lib/auth";
import type { AuthResponse, Membership, Role, User } from "@/lib/types";

interface AuthState {
  user: User | null;
  memberships: Membership[];
  selectedTenant: Membership | null;
  loading: boolean;
  login: (email: string, password: string) => Promise<AuthResponse>;
  logout: () => Promise<void>;
  logoutAll: () => Promise<void>;
  selectTenant: (tenantId: string) => void;
  refreshMe: () => Promise<void>;
  hasRole: (...roles: Role[]) => boolean;
}

const AuthContext = createContext<AuthState | null>(null);

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside <AuthProvider>");
  return ctx;
}

export default function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [memberships, setMemberships] = useState<Membership[]>([]);
  const [tenantId, setTenantId] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const bootstrapped = useRef(false);

  const applyAuth = useCallback((res: AuthResponse) => {
    setUser(res.user);
    setMemberships(res.memberships);
    const stored = getSelectedTenantId();
    const active = res.memberships.filter((m) => m.status === "active");
    const chosen =
      active.find((m) => m.tenant_id === stored) || active[0] || null;
    setTenantId(chosen?.tenant_id ?? null);
    setSelectedTenantId(chosen?.tenant_id ?? null);
  }, []);

  // Bootstrap: access token is memory-only, so a reload restores the
  // session via the HttpOnly refresh cookie (rotating refresh token).
  useEffect(() => {
    if (bootstrapped.current) return;
    bootstrapped.current = true;
    refreshSession()
      .then(applyAuth)
      .catch(() => {
        setAccessToken(null);
        setUser(null);
        setMemberships([]);
      })
      .finally(() => setLoading(false));
  }, [applyAuth]);

  const login = useCallback(
    async (email: string, password: string) => {
      const res = await authApi.login(email, password);
      applyAuth(res);
      return res;
    },
    [applyAuth],
  );

  const clear = useCallback(() => {
    setUser(null);
    setMemberships([]);
    setTenantId(null);
    setSelectedTenantId(null);
  }, []);

  const logout = useCallback(async () => {
    await authApi.logout();
    clear();
  }, [clear]);

  const logoutAll = useCallback(async () => {
    await authApi.logoutAll();
    clear();
  }, [clear]);

  const selectTenant = useCallback((id: string) => {
    setTenantId(id);
    setSelectedTenantId(id);
  }, []);

  const refreshMe = useCallback(async () => {
    const res = await authApi.me();
    setUser(res.user);
    setMemberships(res.memberships);
  }, []);

  const selectedTenant = useMemo(
    () => memberships.find((m) => m.tenant_id === tenantId) ?? null,
    [memberships, tenantId],
  );

  const hasRole = useCallback(
    (...roles: Role[]) =>
      Boolean(user?.is_super_admin) ||
      (selectedTenant !== null && roles.includes(selectedTenant.role)),
    [user, selectedTenant],
  );

  const value: AuthState = {
    user,
    memberships,
    selectedTenant,
    loading,
    login,
    logout,
    logoutAll,
    selectTenant,
    refreshMe,
    hasRole,
  };
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
