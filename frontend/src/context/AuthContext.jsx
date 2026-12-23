import { useEffect, useState } from "react";
import { AuthContext } from "./contextStore";
import api, { getCsrfToken, initializeCsrfCookie, refreshAccessToken, setAccessToken } from "../api/client";

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [isLoading, setIsLoading] = useState(true);
  const [sessionExpired, setSessionExpired] = useState(false);

  useEffect(() => {
    let active = true;
    const expireSession = () => {
      setAccessToken(null);
      setUser(null);
      setSessionExpired(true);
      window.sessionStorage.removeItem("omni-authenticated");
    };
    window.addEventListener("omni:session-expired", expireSession);

    (async () => {
      const hadSessionMarker = window.sessionStorage.getItem("omni-authenticated") === "yes";
      try {
        const token = await refreshAccessToken();
        if (!active) return;
        setAccessToken(token);
        const profile = await api.get("auth/me/");
        if (active) {
          setUser(profile.data);
          window.sessionStorage.setItem("omni-authenticated", "yes");
        }
      } catch {
        if (active) {
          setAccessToken(null);
          setUser(null);
          if (hadSessionMarker) setSessionExpired(true);
          window.sessionStorage.removeItem("omni-authenticated");
        }
      } finally {
        if (active) setIsLoading(false);
      }
    })();

    return () => {
      active = false;
      window.removeEventListener("omni:session-expired", expireSession);
    };
  }, []);

  const login = async (username, password) => {
    await initializeCsrfCookie();
    const response = await api.post("auth/login/", { username, password }, {
      _skipAuthRefresh: true,
      headers: {
        "X-CSRFToken": getCsrfToken(),
      },
    });
    setAccessToken(response.data.access);
    try {
      const profile = await api.get("auth/me/");
      setUser(profile.data);
      window.sessionStorage.setItem("omni-authenticated", "yes");
      setSessionExpired(false);
      return profile.data;
    } catch (error) {
      try {
        await initializeCsrfCookie();
        await api.post("auth/logout/", {}, { headers: {
          "X-CSRFToken": getCsrfToken(),
        } });
      } catch {
        // Clear the in-memory session even if the network is unavailable.
      }
      setAccessToken(null);
      setUser(null);
      window.sessionStorage.removeItem("omni-authenticated");
      throw error;
    }
  };

  const logout = async () => {
    try {
      await initializeCsrfCookie();
      const token = getCsrfToken();
      await api.post("auth/logout/", {}, { headers: { "X-CSRFToken": token } });
    } finally {
      setAccessToken(null);
      setUser(null);
      setSessionExpired(false);
      window.sessionStorage.removeItem("omni-authenticated");
    }
  };

  const clearSessionMessage = () => setSessionExpired(false);

  return (
    <AuthContext.Provider value={{ user, isLoading, sessionExpired, clearSessionMessage, login, logout }}>
      {children}
    </AuthContext.Provider>
  );
}

