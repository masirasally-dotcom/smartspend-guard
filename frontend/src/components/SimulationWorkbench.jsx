import {
  ResponsiveContainer,
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
} from "recharts";
import { FlaskConical } from "lucide-react";

export default function SimulationWorkbench({ result, loading, onRun }) {
  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-800 bg-slate-900/80 p-5">
        <div>
          <div className="flex items-center gap-2">
            <FlaskConical className="h-5 w-5 text-indigo-400" />
            <h2 className="text-base font-semibold text-white">
              Mathematical Simulation Workbench (1,000 Accounts)
            </h2>
          </div>
          <p className="text-xs text-slate-400 mt-1">
            Evaluates Day-10 Linear Regression + Exponential Smoothing forecast accuracy against Day-30 actuals.
          </p>
        </div>
        <button
          type="button"
          disabled={loading}
          onClick={() => onRun(1000)}
          className="rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-500 disabled:opacity-50 cursor-pointer"
        >
          {loading ? "Simulating 1,000 Accounts..." : "Run 1,000-Account Simulation"}
        </button>
      </div>

      {result && (
        <>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <Metric label="Forecast Accuracy" value={`${result.accuracy_pct}%`} accent="text-emerald-400" />
            <Metric label="Precision / Recall" value={`${result.precision_pct}% / ${result.recall_pct}%`} accent="text-indigo-300" />
            <Metric label="True Positives (Caught)" value={result.true_positives} accent="text-amber-300" />
            <Metric label="Avg. Overspend Prevented" value={`$${result.avg_overspend_prevented}`} accent="text-rose-300" />
          </div>

          <div className="grid gap-6 lg:grid-cols-2">
            <div className="rounded-xl border border-slate-800 bg-slate-900/80 p-5">
              <h3 className="text-sm font-semibold text-white mb-4">
                Day-30 Budget Utilization Distribution
              </h3>
              <div className="h-64 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={result.histogram}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                    <XAxis dataKey="range" stroke="#64748b" tick={{ fontSize: 11 }} />
                    <YAxis stroke="#64748b" tick={{ fontSize: 11 }} />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: "#0f172a",
                        border: "1px solid #334155",
                        borderRadius: "0.5rem",
                        fontSize: "12px",
                      }}
                    />
                    <Bar dataKey="accounts" fill="#6366f1" radius={[6, 6, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>

            <div className="rounded-xl border border-slate-800 bg-slate-900/80 p-5">
              <h3 className="text-sm font-semibold text-white mb-3">Confusion Matrix Summary</h3>
              <div className="grid grid-cols-2 gap-3 text-center mb-4">
                <Cell label="True Positive" value={result.true_positives} color="border-emerald-500/30 bg-emerald-500/10 text-emerald-300" />
                <Cell label="False Positive" value={result.false_positives} color="border-amber-500/30 bg-amber-500/10 text-amber-300" />
                <Cell label="False Negative" value={result.false_negatives} color="border-rose-500/30 bg-rose-500/10 text-rose-300" />
                <Cell label="True Negative" value={result.true_negatives} color="border-indigo-500/30 bg-indigo-500/10 text-indigo-300" />
              </div>
              <p className="text-xs text-slate-400">
                Sample accounts inspected from {result.accounts_simulated.toLocaleString()} stochastic Monte Carlo runs with impulse-spike injection.
              </p>
            </div>
          </div>

          <div className="rounded-xl border border-slate-800 bg-slate-900/80 p-5 overflow-x-auto">
            <h3 className="text-sm font-semibold text-white mb-3">Sample Simulated Accounts</h3>
            <table className="w-full text-left text-xs min-w-[600px]">
              <thead className="border-b border-slate-800 text-slate-400 uppercase">
                <tr>
                  <th className="py-2 pr-3">Account</th>
                  <th className="py-2 pr-3">Budget</th>
                  <th className="py-2 pr-3">Day 10</th>
                  <th className="py-2 pr-3">Predicted D30</th>
                  <th className="py-2 pr-3">Actual D30</th>
                  <th className="py-2">Outcome</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {result.sample_accounts.map((acc) => (
                  <tr key={acc.account_id}>
                    <td className="py-2 pr-3 font-mono text-slate-300">{acc.account_id}</td>
                    <td className="py-2 pr-3">${acc.budget}</td>
                    <td className="py-2 pr-3">${acc.day_10_spent}</td>
                    <td className="py-2 pr-3 text-indigo-300">${acc.predicted_30}</td>
                    <td className="py-2 pr-3 text-white">${acc.actual_30}</td>
                    <td className="py-2">
                      <span
                        className={`rounded-full px-2 py-0.5 text-[11px] font-medium ${
                          acc.accurate
                            ? "bg-emerald-500/15 text-emerald-400"
                            : "bg-rose-500/15 text-rose-400"
                        }`}
                      >
                        {acc.accurate ? "Matched" : "Missed"}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </div>
  );
}

function Metric({ label, value, accent }) {
  return (
    <div className="rounded-xl border border-slate-800 bg-slate-900/80 p-4">
      <p className="text-xs text-slate-400">{label}</p>
      <p className={`text-2xl font-bold mt-1 ${accent}`}>{value}</p>
    </div>
  );
}

function Cell({ label, value, color }) {
  return (
    <div className={`rounded-lg border p-3 ${color}`}>
      <p className="text-[11px] opacity-80">{label}</p>
      <p className="text-xl font-bold mt-0.5">{value}</p>
    </div>
  );
}