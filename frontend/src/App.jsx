import { useEffect, useState } from "react";
import {
  ShieldCheck,
  Vault,
  Activity,
  RefreshCw,
  AlertTriangle,
  TrendingUp,
  LogOut,
  User,
} from "lucide-react";
import { api, clearToken, getToken } from "./api";
import AuthScreen from "./components/AuthScreen";
import CategoryCard from "./components/CategoryCard";
import ForecastChart from "./components/ForecastChart";
import TransactionSim from "./components/TransactionSim";
import OverrideModal from "./components/OverrideModal";
import SimulationWorkbench from "./components/SimulationWorkbench";
import ModelComparisonPanel from "./components/ModelComparisonPanel";
export default function App() {
  const [user, setUser] = useState(null);
  const [authChecked, setAuthChecked] = useState(false);
  const [data, setData] = useState(null);
  const [tab, setTab] = useState("dashboard");
  const [error, setError] = useState("");
  const [toast, setToast] = useState("");
  const [overridePayload, setOverridePayload] = useState(null);
  const [simResult, setSimResult] = useState(null);
  const [simLoading, setSimLoading] = useState(false);

  function logout() {
    clearToken();
    setUser(null);
    setData(null);
    setSimResult(null);
    setToast("");
    setError("");
    setTab("dashboard");
  }

  async function refresh() {
    try {
      const dash = await api.getDashboard();
      setUser(dash.user);
      setData(dash);
      setError("");
    } catch (err) {
      if (err.status === 401) {
        logout();
        return;
      }
      setError(`Could not reach FastAPI backend at http://127.0.0.1:8000 (${err.message}).`);
    }
  }

  useEffect(() => {
    async function init() {
      if (!getToken()) {
        setAuthChecked(true);
        return;
      }
      await refresh();
      setAuthChecked(true);
    }
    init();
  }, []);

  function notify(msg) {
    setToast(msg);
    setTimeout(() => setToast(""), 3500);
  }

  async function handleAuthSuccess(loggedInUser) {
    setUser(loggedInUser);
    setData(null);
    setError("");
    await refresh();
  }

  async function handleApiError(err) {
    if (err.status === 401) {
      logout();
      return;
    }
    notify(err.message);
  }

  async function handleUpdateBudget(category, monthlyLimit, enforcementLevel) {
    try {
      await api.updateBudget(category, {
        monthly_limit: monthlyLimit,
        enforcement_level: enforcementLevel,
      });
      notify(`Updated ${category} limit & enforcement rule.`);
      await refresh();
    } catch (err) {
      await handleApiError(err);
    }
  }

  async function handleSimulateTx(payload) {
    try {
      const res = await api.simulateTx(payload);
      await refresh();
      return res;
    } catch (err) {
      if (err.status === 401) {
        logout();
      }
      throw err;
    }
  }

  async function handleRecategorize(txId, newCategory) {
    try {
      const res = await api.recategorize(txId, newCategory);
      notify(res.message);
      await refresh();
    } catch (err) {
      await handleApiError(err);
    }
  }

  async function handleResolvePending(txId, action) {
    try {
      const res = await api.resolvePending(txId, action);
      notify(res.note);
      await refresh();
    } catch (err) {
      await handleApiError(err);
    }
  }

  async function handleDivertVault() {
    try {
      const res = await api.divertVault();
      notify(`Diverted $${res.diverted.toFixed(2)} into locked Emergency Vault!`);
      await refresh();
    } catch (err) {
      await handleApiError(err);
    }
  }

  async function handleRunSimulation(numAccounts) {
    setSimLoading(true);
    try {
      const res = await api.runSimulation(numAccounts);
      setSimResult(res);
    } catch (err) {
      await handleApiError(err);
    } finally {
      setSimLoading(false);
    }
  }

  async function handleReset() {
    try {
      await api.resetDemo();
      notify("Demo data reset to Day 10 seed.");
      await refresh();
    } catch (err) {
      await handleApiError(err);
    }
  }

  if (!authChecked) {
    return (
      <div className="min-h-screen bg-slate-950 text-slate-300 flex items-center justify-center">
        Checking session...
      </div>
    );
  }

  if (error) {
    return (
      <div className="min-h-screen bg-slate-950 text-slate-200 flex items-center justify-center p-6">
        <div className="max-w-md rounded-xl border border-rose-500/40 bg-slate-900 p-6 space-y-3">
          <h1 className="text-lg font-semibold text-rose-400">Backend Connection Needed</h1>
          <p className="text-sm text-slate-300">{error}</p>
          <p className="text-xs text-slate-400">
            Start the backend in VS Code terminal:{" "}
            <code className="text-indigo-300">cd backend && fastapi dev main.py</code>
          </p>
          <div className="flex gap-2">
            <button
              type="button"
              onClick={refresh}
              className="rounded-lg bg-indigo-600 px-4 py-2 text-sm text-white cursor-pointer"
            >
              Retry Connection
            </button>
            <button
              type="button"
              onClick={logout}
              className="rounded-lg border border-slate-700 px-4 py-2 text-sm text-slate-300 cursor-pointer"
            >
              Back to Sign In
            </button>
          </div>
        </div>
      </div>
    );
  }

  if (!user) {
    return <AuthScreen onAuthSuccess={handleAuthSuccess} />;
  }

  if (!data) {
    return (
      <div className="min-h-screen bg-slate-950 text-slate-300 flex items-center justify-center">
        Loading SmartSpend Guard...
      </div>
    );
  }

  const remainingTotal = Math.max(0, data.total_limit - data.total_spent);

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100">
      <header className="sticky top-0 z-30 border-b border-slate-800 bg-slate-950/90 backdrop-blur">
        <div className="mx-auto max-w-7xl px-4 py-3 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <div className="rounded-lg bg-indigo-600 p-2">
              <ShieldCheck className="h-5 w-5 text-white" />
            </div>
            <div>
              <h1 className="font-bold text-white leading-tight">SmartSpend Guard</h1>
              <p className="text-[11px] text-slate-400">
                Active Financial Monitoring · Day {data.current_day} of 30
              </p>
            </div>
          </div>

          <nav className="flex items-center gap-1 rounded-lg border border-slate-800 bg-slate-900 p-1">
            {[
              { id: "dashboard", label: "Dashboard" },
              { id: "simulator", label: "Bank Simulator" },
              { id: "workbench", label: "Math Workbench" },
            ].map((item) => (
              <button
                key={item.id}
                type="button"
                onClick={() => setTab(item.id)}
                className={`rounded-md px-3 py-1.5 text-xs font-medium transition cursor-pointer ${
                  tab === item.id
                    ? "bg-indigo-600 text-white"
                    : "text-slate-400 hover:text-white"
                }`}
              >
                {item.label}
              </button>
            ))}
          </nav>

          <div className="flex items-center gap-2">
            <span className="inline-flex items-center gap-1.5 rounded-lg border border-slate-800 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-300">
              <User className="h-3.5 w-3.5 text-indigo-400" />
              {user.username}
            </span>
            <button
              type="button"
              onClick={handleReset}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs text-slate-300 hover:text-white cursor-pointer"
            >
              <RefreshCw className="h-3.5 w-3.5" /> Reset Demo
            </button>
            <button
              type="button"
              onClick={logout}
              className="inline-flex items-center gap-1.5 rounded-lg border border-rose-500/30 bg-rose-500/10 px-3 py-1.5 text-xs text-rose-300 hover:bg-rose-500/20 cursor-pointer"
            >
              <LogOut className="h-3.5 w-3.5" /> Log Out
            </button>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-7xl px-4 py-6 space-y-6">
        {toast && (
          <div className="rounded-lg border border-indigo-500/40 bg-indigo-500/15 px-4 py-2 text-xs text-indigo-200">
            {toast}
          </div>
        )}

        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <KpiCard
            icon={TrendingUp}
            label="Total Spent / Limit"
            value={`$${data.total_spent.toFixed(2)}`}
            sub={`of $${data.total_limit.toFixed(2)} ($${remainingTotal.toFixed(2)} left)`}
            accent="text-white"
          />
          <KpiCard
            icon={Activity}
            label="Financial Health Score"
            value={`${data.health_score.score} / 100`}
            sub={`${data.health_score.label} (+${data.health_score.vault_bonus} vault bonus)`}
            accent={
              data.health_score.score >= 80
                ? "text-emerald-400"
                : data.health_score.score >= 55
                ? "text-amber-400"
                : "text-rose-400"
            }
          />
          <KpiCard
            icon={Vault}
            label="Locked Savings Vault"
            value={`$${data.vault.balance.toFixed(2)}`}
            sub={`$${data.vault.eligible_surplus.toFixed(2)} surplus ready to divert`}
            accent="text-indigo-300"
            action={
              <button
                type="button"
                disabled={data.vault.eligible_surplus <= 0}
                onClick={handleDivertVault}
                className="mt-2 rounded-md bg-indigo-600 px-2.5 py-1 text-[11px] font-medium text-white hover:bg-indigo-500 disabled:opacity-40 cursor-pointer"
              >
                Auto-Divert Surplus
              </button>
            }
          />
          <KpiCard
            icon={AlertTriangle}
            label="Active Guardrail Alerts"
            value={data.alerts.length}
            sub={`${data.pending_approvals.length} pending 24h approvals`}
            accent={data.alerts.length > 0 ? "text-amber-400" : "text-emerald-400"}
          />
        </div>

        {tab === "dashboard" && (
          <>
            {data.alerts.length > 0 && (
              <div className="space-y-2">
                {data.alerts.map((a, idx) => (
                  <div
                    key={idx}
                    className={`rounded-lg border px-4 py-2 text-xs flex items-center gap-2 ${
                      a.level === "red"
                        ? "border-rose-500/40 bg-rose-500/10 text-rose-300"
                        : "border-amber-500/40 bg-amber-500/10 text-amber-300"
                    }`}
                  >
                    <AlertTriangle className="h-4 w-4 shrink-0" />
                    <span>{a.text}</span>
                  </div>
                ))}
              </div>
            )}

            <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
              {data.budgets.map((budget) => (
                <CategoryCard
                  key={budget.category}
                  budget={budget}
                  onUpdateBudget={handleUpdateBudget}
                />
              ))}
            </div>

            <ForecastChart forecast={data.overall_forecast} />

            {data.override_logs.length > 0 && (
              <div className="rounded-xl border border-slate-800 bg-slate-900/80 p-5">
                <h2 className="text-sm font-semibold text-white mb-2">
                  Break-Glass Cooling-Off Ledger
                </h2>
                <ul className="space-y-2 text-xs text-slate-300">
                  {data.override_logs.map((log) => (
                    <li
                      key={log.id}
                      className="rounded-lg border border-slate-800 bg-slate-950 px-3 py-2"
                    >
                      <span className="text-rose-400 font-medium">TX #{log.transaction_id}:</span>{" "}
                      {log.rationale}
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </>
        )}

        {tab === "simulator" && (
          <TransactionSim
            currentDay={data.current_day}
            categories={data.categories}
            transactions={data.transactions}
            pendingApprovals={data.pending_approvals}
            onSimulate={handleSimulateTx}
            onRecategorize={handleRecategorize}
            onResolvePending={handleResolvePending}
            onOpenOverride={setOverridePayload}
          />
        )}

        {tab === "workbench" && (
  <>
    <SimulationWorkbench
      result={simResult}
      loading={simLoading}
      onRun={handleRunSimulation}
    />
    <div className="mt-6">
      <ModelComparisonPanel token={getToken()} />
    </div>
  </>
)}
      </main>

      <OverrideModal
        txPayload={overridePayload}
        onClose={() => setOverridePayload(null)}
        onVerified={() => {
          notify("Emergency Break-Glass override approved and logged.");
          refresh();
        }}
      />
    </div>
  );
}

function KpiCard({ icon: Icon, label, value, sub, accent, action }) {
  return (
    <div className="rounded-xl border border-slate-800 bg-slate-900/80 p-4 flex flex-col justify-between">
      <div>
        <div className="flex items-center justify-between text-slate-400">
          <span className="text-xs">{label}</span>
          <Icon className="h-4 w-4" />
        </div>
        <p className={`text-2xl font-bold mt-1 ${accent}`}>{value}</p>
        <p className="text-[11px] text-slate-400 mt-0.5">{sub}</p>
      </div>
      {action}
    </div>
  );
}

