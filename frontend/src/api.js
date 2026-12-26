const API_BASE = "http://127.0.0.1:8000/api";
const TOKEN_KEY = "smartspend_token";

export const getToken = () => localStorage.getItem(TOKEN_KEY);
export const setToken = (token) => localStorage.setItem(TOKEN_KEY, token);
export const clearToken = () => localStorage.removeItem(TOKEN_KEY);

async function request(path, options = {}) {
  const token = getToken();
  const headers = {
    "Content-Type": "application/json",
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
    ...options.headers,
  };
  const res = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const err = new Error(data.detail || `Request failed (${res.status})`);
    err.status = res.status;
    throw err;
  }
  return data;
}

export const api = {
  register: (username, password) =>
    request("/auth/register", {
      method: "POST",
      body: JSON.stringify({ username, password }),
    }),
  login: (username, password) =>
    request("/auth/login", {
      method: "POST",
      body: JSON.stringify({ username, password }),
    }),
  me: () => request("/auth/me"),
  getDashboard: () => request("/dashboard"),
  simulateTx: (body) =>
    request("/transactions/simulate", { method: "POST", body: JSON.stringify(body) }),
  updateBudget: (category, body) =>
    request(`/budgets/${encodeURIComponent(category)}`, {
      method: "PUT",
      body: JSON.stringify(body),
    }),
  recategorize: (txId, newCategory) =>
    request(`/transactions/${txId}/recategorize`, {
      method: "POST",
      body: JSON.stringify({ new_category: newCategory }),
    }),
  resolvePending: (txId, action) =>
    request(`/transactions/${txId}/resolve-pending`, {
      method: "POST",
      body: JSON.stringify({ action }),
    }),
  requestOtp: (body) =>
    request("/override/request-otp", { method: "POST", body: JSON.stringify(body) }),
  verifyOverride: (body) =>
    request("/override/verify", { method: "POST", body: JSON.stringify(body) }),
  divertVault: (amount = null) =>
    request("/vault/divert", {
      method: "POST",
      body: JSON.stringify(amount ? { amount } : {}),
    }),
  runSimulation: (numAccounts = 1000, seed = 42) =>
    request("/simulation/run", {
      method: "POST",
      body: JSON.stringify({ num_accounts: numAccounts, seed }),
    }),
  resetDemo: () => request("/reset", { method: "POST" }),
};