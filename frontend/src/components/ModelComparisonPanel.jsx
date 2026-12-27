import { useState } from "react";

const API_BASE = "http://127.0.0.1:8000";

export default function ModelComparisonPanel({ token }) {
  const [config, setConfig] = useState({
    num_accounts: 500,
    observed_days: 10,
    monthly_limit: 1200,
    alpha: 0.35,
    blend_weight_ols: 0.5,
    seed: 42,
  });
  const [result, setResult] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const handleRun = async () => {
    setLoading(true);
    setError("");
    try {
      const res = await fetch(`${API_BASE}/api/simulation/compare`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify(config),
      });
      const data = await res.json();
      if (!res.ok) {
        throw new Error(data.detail || "Failed to run model comparison.");
      }
      setResult(data);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="rounded-xl border border-slate-700 bg-slate-900/70 p-5 text-slate-100">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h3 className="text-lg font-semibold">Forecasting Model Comparison</h3>
          <p className="text-sm text-slate-400">
            Benchmark OLS Linear Regression, Exponential Smoothing (EWMA), and the Blended Predictor on Day-30 budget breach prediction.
          </p>
        </div>
        <button
          onClick={handleRun}
          disabled={loading}
          className="rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-500 disabled:opacity-50"
        >
          {loading ? "Running..." : "Run Comparison"}
        </button>
      </div>

      <div className="mb-4 grid grid-cols-2 gap-3 sm:grid-cols-3 md:grid-cols-5">
        <label className="text-xs text-slate-300">
          Accounts
          <input
            type="number"
            min={100}
            max={5000}
            value={config.num_accounts}
            onChange={(e) => setConfig({ ...config, num_accounts: Number(e.target.value) })}
            className="mt-1 w-full rounded border border-slate-700 bg-slate-800 px-2 py-1 text-sm text-white"
          />
        </label>
        <label className="text-xs text-slate-300">
          Observed Days
          <input
            type="number"
            min={3}
            max={25}
            value={config.observed_days}
            onChange={(e) => setConfig({ ...config, observed_days: Number(e.target.value) })}
            className="mt-1 w-full rounded border border-slate-700 bg-slate-800 px-2 py-1 text-sm text-white"
          />
        </label>
        <label className="text-xs text-slate-300">
          Monthly Limit ($)
          <input
            type="number"
            min={100}
            value={config.monthly_limit}
            onChange={(e) => setConfig({ ...config, monthly_limit: Number(e.target.value) })}
            className="mt-1 w-full rounded border border-slate-700 bg-slate-800 px-2 py-1 text-sm text-white"
          />
        </label>
        <label className="text-xs text-slate-300">
          EWMA Alpha (α)
          <input
            type="number"
            step="0.05"
            min={0.1}
            max={0.95}
            value={config.alpha}
            onChange={(e) => setConfig({ ...config, alpha: Number(e.target.value) })}
            className="mt-1 w-full rounded border border-slate-700 bg-slate-800 px-2 py-1 text-sm text-white"
          />
        </label>
        <label className="text-xs text-slate-300">
          OLS Blend Weight
          <input
            type="number"
            step="0.1"
            min={0}
            max={1}
            value={config.blend_weight_ols}
            onChange={(e) => setConfig({ ...config, blend_weight_ols: Number(e.target.value) })}
            className="mt-1 w-full rounded border border-slate-700 bg-slate-800 px-2 py-1 text-sm text-white"
          />
        </label>
      </div>

      {error && (
        <div className="mb-3 rounded border border-red-700 bg-red-950/60 px-3 py-2 text-sm text-red-200">
          {error}
        </div>
      )}

      {result && (
        <div className="overflow-x-auto">
          <div className="mb-2 flex flex-wrap items-center gap-4 text-xs text-slate-300">
            <span>
              Actual Breach Rate:{" "}
              <strong className="text-white">{(result.breach_rate * 100).toFixed(1)}%</strong>
            </span>
            <span>
              Best by RMSE:{" "}
              <strong className="text-emerald-400">{result.best_model_by_rmse}</strong>
            </span>
          </div>

          <table className="w-full border-collapse text-left text-sm">
            <thead>
              <tr className="border-b border-slate-700 text-xs uppercase text-slate-400">
                <th className="py-2 pr-4">Model</th>
                <th className="py-2 px-3 text-right">MAE ($)</th>
                <th className="py-2 px-3 text-right">RMSE ($)</th>
                <th className="py-2 px-3 text-right">Precision</th>
                <th className="py-2 px-3 text-right">Recall</th>
                <th className="py-2 pl-3 text-right">F1 Score</th>
              </tr>
            </thead>
            <tbody>
              {result.models.map((m) => {
                const isBest = m.model === result.best_model_by_rmse;
                return (
                  <tr
                    key={m.model}
                    className={`border-b border-slate-800 ${
                      isBest ? "bg-emerald-950/30" : ""
                    }`}
                  >
                    <td className="py-2.5 pr-4 font-medium">
                      {m.model}
                      {isBest && (
                        <span className="ml-2 rounded bg-emerald-600/30 px-1.5 py-0.5 text-[10px] font-semibold text-emerald-300">
                          BEST RMSE
                        </span>
                      )}
                    </td>
                    <td className="py-2.5 px-3 text-right tabular-nums">{m.mae.toFixed(2)}</td>
                    <td className="py-2.5 px-3 text-right tabular-nums font-medium">{m.rmse.toFixed(2)}</td>
                    <td className="py-2.5 px-3 text-right tabular-nums">{m.precision.toFixed(3)}</td>
                    <td className="py-2.5 px-3 text-right tabular-nums">{m.recall.toFixed(3)}</td>
                    <td className="py-2.5 pl-3 text-right tabular-nums font-semibold text-indigo-300">
                      {m.f1.toFixed(3)}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
