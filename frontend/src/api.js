const API_BASE = "http://127.0.0.1:8000/api";

async function request(path, options = {}) {
  const res = await fetch(`${API_BASE}${path}`, {
    headers: { "Content-Type": "application/json", ...options.headers },
    ...options,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(data.detail || `Request failed (${res.status})`);
  }
  return data;
}

export const api = {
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