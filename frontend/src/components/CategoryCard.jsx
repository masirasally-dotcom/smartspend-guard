import { useState } from "react";
import { ShieldCheck, AlertTriangle, Lock } from "lucide-react";

const STATE_STYLES = {
  NORMAL: {
    badge: "bg-emerald-500/15 text-emerald-400 border-emerald-500/30",
    bar: "bg-emerald-500",
    Icon: ShieldCheck,
  },
  WARNING: {
    badge: "bg-amber-500/15 text-amber-400 border-amber-500/30",
    bar: "bg-amber-400",
    Icon: AlertTriangle,
  },
  RESTRICTED: {
    badge: "bg-rose-500/15 text-rose-400 border-rose-500/30",
    bar: "bg-rose-500",
    Icon: Lock,
  },
};

export default function CategoryCard({ budget, onUpdateBudget }) {
  const [editing, setEditing] = useState(false);
  const [limit, setLimit] = useState(budget.monthly_limit);
  const [level, setLevel] = useState(budget.enforcement_level);
  const [saving, setSaving] = useState(false);

  const style = STATE_STYLES[budget.state] || STATE_STYLES.NORMAL;
  const Icon = style.Icon;
  const barWidth = Math.min(100, budget.pct_used);

  async function handleSave(e) {
    e.preventDefault();
    setSaving(true);
    try {
      await onUpdateBudget(budget.category, Number(limit), Number(level));
      setEditing(false);
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="rounded-xl border border-slate-800 bg-slate-900/80 p-4 flex flex-col gap-3">
      <div className="flex items-start justify-between gap-2">
        <div>
          <h3 className="font-semibold text-white">{budget.category}</h3>
          <p className="text-xs text-slate-400">
            Level {budget.enforcement_level}:{" "}
            {budget.enforcement_level === 1
              ? "Alert"
              : budget.enforcement_level === 2
              ? "24h Friction"
              : "Hard Lock"}
          </p>
        </div>
        <span
          className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-xs font-medium ${style.badge}`}
        >
          <Icon className="h-3.5 w-3.5" />
          {budget.state}
        </span>
      </div>

      <div>
        <div className="flex justify-between text-sm mb-1">
          <span className="text-slate-300 font-medium">${budget.spent.toFixed(2)}</span>
          <span className="text-slate-400">
            / ${budget.monthly_limit.toFixed(2)} ({budget.pct_used}%)
          </span>
        </div>
        <div className="h-2.5 w-full rounded-full bg-slate-800 overflow-hidden">
          <div
            className={`h-full transition-all duration-300 ${style.bar}`}
            style={{ width: `${barWidth}%` }}
          />
        </div>
      </div>

      <p className="text-xs text-slate-400 leading-relaxed">{budget.forecast.warning_message}</p>

      <div className="flex items-center justify-between text-[11px] text-slate-400 border-t border-slate-800 pt-2">
        <span>
          Markov end-of-month risk:{" "}
          <strong className="text-slate-200">{budget.markov.restricted_pct}%</strong>
        </span>
        <button
          type="button"
          onClick={() => {
            setLimit(budget.monthly_limit);
            setLevel(budget.enforcement_level);
            setEditing((prev) => !prev);
          }}
          className="text-indigo-400 hover:text-indigo-300 font-medium cursor-pointer"
        >
          {editing ? "Close" : "Configure"}
        </button>
      </div>

      {editing && (
        <form onSubmit={handleSave} className="mt-1 space-y-2 border-t border-slate-800 pt-3">
          <div className="flex gap-2">
            <input
              type="number"
              min="10"
              step="10"
              value={limit}
              onChange={(e) => setLimit(e.target.value)}
              className="w-1/2 rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-white"
              placeholder="Limit ($)"
            />
            <select
              value={level}
              onChange={(e) => setLevel(e.target.value)}
              className="w-1/2 rounded-lg border border-slate-700 bg-slate-950 px-2 py-1.5 text-xs text-white"
            >
              <option value="1">L1: Alert Only</option>
              <option value="2">L2: 24h Friction</option>
              <option value="3">L3: Hard Lock</option>
            </select>
          </div>
          <button
            type="submit"
            disabled={saving}
            className="w-full rounded-lg bg-indigo-600 py-1.5 text-xs font-medium text-white hover:bg-indigo-500 disabled:opacity-50 cursor-pointer"
          >
            {saving ? "Saving..." : "Save Rule"}
          </button>
        </form>
      )}
    </div>
  );
}