import axios from "axios";

const api = axios.create({
  baseURL: import.meta.env.VITE_API_URL || "/api/v1/",
  withCredentials: true,
  withXSRFToken: true,
  headers: { "Content-Type": "application/json" },
});

let accessToken = null;
let refreshPromise = null;

export function setAccessToken(token) {
  accessToken = token || null;
  if (accessToken) {
    api.defaults.headers.common.Authorization = `Bearer ${accessToken}`;
  } else {
    delete api.defaults.headers.common.Authorization;
  }
}

export function getCsrfToken() {
  if (typeof document === "undefined") return "";
  const entry = document.cookie.split(";").map((part) => part.trim())
    .find((part) => part.startsWith("csrftoken="));
  return entry ? decodeURIComponent(entry.slice("csrftoken=".length)) : "";
}

export async function initializeCsrfCookie() {
  await api.get("auth/csrf/", { _skipAuthRefresh: true });
}

export function refreshAccessToken() {
  if (!refreshPromise) {
    refreshPromise = (async () => {
      await initializeCsrfCookie();
      const response = await api.post("auth/refresh/", {}, {
        _skipAuthRefresh: true,
        headers: { "X-CSRFToken": getCsrfToken() },
      });
      setAccessToken(response.data.access);
      return response.data.access;
    })().finally(() => {
      refreshPromise = null;
    });
  }
  return refreshPromise;
}

function notifySessionExpired() {
  setAccessToken(null);
  if (typeof window !== "undefined") {
    window.dispatchEvent(new CustomEvent("omni:session-expired"));
  }
}

api.interceptors.response.use(
  (response) => response,
  async (error) => {
    const original = error.config;
    const requestUrl = original?.url || "";
    const isAuthOperation = /auth\/(login|refresh|logout|csrf)\//.test(requestUrl);
    if (error.response?.status !== 401 || !original || original._skipAuthRefresh || original._authRetry || isAuthOperation) {
      return Promise.reject(error);
    }

    original._authRetry = true;
    try {
      await refreshAccessToken();
      return api(original);
    } catch (refreshError) {
      notifySessionExpired();
      return Promise.reject(refreshError);
    }
  },
);

export default api;
