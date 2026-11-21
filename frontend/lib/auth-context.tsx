"use client";

import * as React from "react";
import {
  getAccessToken,
  loginUser,
  logoutUser,
  onSessionRevoked,
  refreshAuthSession,
  registerUser,
  setAccessToken,
} from "./api/client";
import type {
  UserLoginRequest,
  UserRegisterRequest,
  UserResponse,
} from "./types/auth";

interface AuthContextValue {
  user: UserResponse | null;
  accessToken: string | null;
  isLoading: boolean;
  isAuthenticated: boolean;
  login: (credentials: UserLoginRequest) => Promise<void>;
  register: (data: UserRegisterRequest) => Promise<void>;
  logout: () => Promise<void>;
  refresh: () => Promise<void>;
}

const AuthContext = React.createContext<AuthContextValue | undefined>(undefined);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = React.useState<UserResponse | null>(null);
  const [token, setToken] = React.useState<string | null>(getAccessToken());
  const [isLoading, setIsLoading] = React.useState<boolean>(true);

  // Attempt silent refresh on initial mount to restore session from HttpOnly cookie
  React.useEffect(() => {
    let isMounted = true;

    async function initAuth() {
      try {
        const response = await refreshAuthSession();
        if (isMounted) {
          setUser(response.user);
          setToken(response.access_token);
        }
      } catch {
        // No valid session cookie found; user remains unauthenticated
        if (isMounted) {
          setUser(null);
          setToken(null);
          setAccessToken(null);
          if (typeof window !== "undefined") {
            try {
              localStorage.removeItem("codeatlas-active-repo");
            } catch {
              // Ignore localStorage errors
            }
          }
        }
      } finally {
        if (isMounted) {
          setIsLoading(false);
        }
      }
    }

    initAuth();

    const unsubscribe = onSessionRevoked(() => {
      if (isMounted) {
        setUser(null);
        setToken(null);
        setAccessToken(null);
        if (typeof window !== "undefined") {
          try {
            localStorage.removeItem("codeatlas-active-repo");
          } catch {
            // Ignore localStorage errors
          }
        }
      }
    });

    return () => {
      isMounted = false;
      unsubscribe();
    };
  }, []);

  const login = React.useCallback(async (credentials: UserLoginRequest) => {
    setIsLoading(true);
    try {
      const response = await loginUser(credentials);
      setUser(response.user);
      setToken(response.access_token);
    } finally {
      setIsLoading(false);
    }
  }, []);

  const register = React.useCallback(async (data: UserRegisterRequest) => {
    setIsLoading(true);
    try {
      const response = await registerUser(data);
      setUser(response.user);
      setToken(response.access_token);
    } finally {
      setIsLoading(false);
    }
  }, []);

  const logout = React.useCallback(async () => {
    setIsLoading(true);
    try {
      await logoutUser();
    } catch {
      // Ignore network errors on logout, still clear local state
    } finally {
      setUser(null);
      setToken(null);
      setAccessToken(null);
      if (typeof window !== "undefined") {
        try {
          localStorage.removeItem("codeatlas-active-repo");
        } catch {
          // Ignore localStorage errors
        }
      }
      setIsLoading(false);
    }
  }, []);

  const refresh = React.useCallback(async () => {
    try {
      const response = await refreshAuthSession();
      setUser(response.user);
      setToken(response.access_token);
    } catch (err) {
      setUser(null);
      setToken(null);
      setAccessToken(null);
      throw err;
    }
  }, []);

  const value = React.useMemo<AuthContextValue>(
    () => ({
      user,
      accessToken: token,
      isLoading,
      isAuthenticated: !!user,
      login,
      register,
      logout,
      refresh,
    }),
    [user, token, isLoading, login, register, logout, refresh]
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const context = React.useContext(AuthContext);
  if (!context) {
    throw new Error("useAuth must be used within an AuthProvider");
  }
  return context;
}
