import React, { createContext, useContext, useEffect, useState } from "react";
import { api } from "../services/api";
import { User, UserRole } from "../types";

interface AuthContextValue {
  user: User | null;
  token: string | null;
  loading: boolean;
  login: (email: string, password: string) => Promise<User>;
  register: (payload: Record<string, unknown>) => Promise<User>;
  logout: () => void;
}

const AuthContext = createContext<AuthContextValue | undefined>(undefined);

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [user, setUser] = useState<User | null>(null);
  const [token, setToken] = useState<string | null>(() => localStorage.getItem("tomato_token"));
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    const init = async () => {
      if (!token) {
        setLoading(false);
        return;
      }
      try {
        const res = await api.get<User>("/api/auth/me");
        setUser(res.data);
      } catch {
        localStorage.removeItem("tomato_token");
        setToken(null);
        setUser(null);
      } finally {
        setLoading(false);
      }
    };
    init();
  }, [token]);

  const login = async (email: string, password: string): Promise<User> => {
    const res = await api.post<{ access_token: string; user: User }>("/api/auth/login", {
      email,
      password,
    });
    localStorage.setItem("tomato_token", res.data.access_token);
    setToken(res.data.access_token);
    setUser(res.data.user);
    return res.data.user;
  };

  const register = async (payload: Record<string, unknown>): Promise<User> => {
    const res = await api.post<{ access_token: string; user: User }>("/api/auth/register", payload);
    localStorage.setItem("tomato_token", res.data.access_token);
    setToken(res.data.access_token);
    setUser(res.data.user);
    return res.data.user;
  };

  const logout = () => {
    localStorage.removeItem("tomato_token");
    setToken(null);
    setUser(null);
  };

  return (
    <AuthContext.Provider value={{ user, token, loading, login, register, logout }}>
      {children}
    </AuthContext.Provider>
  );
};

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used within AuthProvider");
  return ctx;
}

export function getHomeRouteForRole(role: UserRole): string {
  switch (role) {
    case "CUSTOMER":
      return "/customer/dashboard";
    case "RESTAURANT":
      return "/restaurant/dashboard";
    case "RIDER":
      return "/rider/dashboard";
    case "ADMIN":
      return "/admin/dashboard";
  }
}
