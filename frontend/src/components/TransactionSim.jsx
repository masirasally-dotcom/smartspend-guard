import { useState } from "react";
import { CreditCard, Clock, CheckCircle2, XCircle, KeyRound } from "lucide-react";

const MCC_OPTIONS = [
  { code: "5812", label: "5812 — Restaurants (Dining Out)" },
  { code: "5411", label: "5411 — Supermarkets (Groceries)" },
  { code: "7832", label: "7832 — Movie Theaters (Entertainment)" },
  { code: "4900", label: "4900 — Electric/Gas (Utilities)" },
  { code: "5999", label: "5999 — Pharmacy / Retail (Other)" },
];

const STATUS_BADGE = {
  APPROVED: "bg-emerald-500/15 text-emerald-400 border-emerald-500/30",
  OVERRIDE_APPROVED: "bg-indigo-500/15 text-indigo-300 border-indigo-500/30",
  PENDING_24H: "bg-amber-500/15 text-amber-400 border-amber-500/30",
  BLOCKED: "bg-rose-500/15 text-rose-400 border-rose-500/30",
};

export default function TransactionSim({
  currentDay,
  categories,
  transactions,
  pendingApprovals,
  onSimulate,
  onRecategorize,
  onResolvePending,
  onOpenOverride,
}) {
  const [merchant, setMerchant] = useState("Skyline Bistro");
  const [mcc, setMcc] = useState("5812");
  const [amount, setAmount] = useState("110");
  const [day, setDay] = useState(currentDay);
  const [feedback, setFeedback] = useState(null);
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(e) {
    e.preventDefault();
    setSubmitting(true);
    setFeedback(null);
    try {
      const res = await onSimulate({
        merchant,
        mcc,
        amount: Number(amount),
        day_of_month: Number(day),
      });
      setFeedback(res);
    } catch (err) {
      setFeedback({ status: "ERROR", reason: err.message });
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="space-y-6">
      <div className="grid gap-6 lg:grid-cols-2">
        <div className="rounded-xl border border-slate-800 bg-slate-900/80 p-5">
          <div className="flex items-center gap-2 mb-4">
            <CreditCard className="h-5 w-5 text-indigo-400" />
            <h2 className="font-semibold text-white">Banking API Gateway Simulator</h2>
          </div>

          <form onSubmit={handleSubmit} className="space-y-3">
            <div>
              <label className="text-xs text-slate-400 block mb-1">Merchant Name</label>
              <input
                type="text"
                required
                value={merchant}
                onChange={(e) => setMerchant(e.target.value)}
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
              />
            </div>

            <div>
              <label className="text-xs text-slate-400 block mb-1">Merchant Category Code (MCC)</label>
              <select
                value={mcc}
                onChange={(e) => setMcc(e.target.value)}
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
              >
                {MCC_OPTIONS.map((m) => (
                  <option key={m.code} value={m.code}>
                    {m.label}
                  </option>
                ))}
              </select>
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="text-xs text-slate-400 block mb-1">Amount ($)</label>
                <input
                  type="number"
                  min="1"
                  step="0.01"
                  required
                  value={amount}
                  onChange={(e) => setAmount(e.target.value)}
                  className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
                />
              </div>
              <div>
                <label className="text-xs text-slate-400 block mb-1">Day of Month (1–30)</label>
                <input
                  type="number"
                  min="1"
                  max="30"
                  required
                  value={day}
                  onChange={(e) => setDay(e.target.value)}
                  className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
                />
              </div>
            </div>

            <button
              type="submit"
              disabled={submitting}
              className="w-full rounded-lg bg-indigo-600 py-2.5 text-sm font-medium text-white hover:bg-indigo-500 disabled:opacity-50 cursor-pointer"
            >
              {submitting ? "Evaluating Rules..." : "Simulate Card Transaction"}
            </button>
          </form>

          {feedback && (
            <div
              className={`mt-4 rounded-lg border p-3 text-xs ${
                feedback.status === "BLOCKED" || feedback.status === "ERROR"
                  ? "border-rose-500/40 bg-rose-500/10 text-rose-300"
                  : feedback.status === "PENDING_24H"
                  ? "border-amber-500/40 bg-amber-500/10 text-amber-300"
                  : "border-emerald-500/40 bg-emerald-500/10 text-emerald-300"
              }`}
            >
              <p className="font-semibold">{feedback.status}</p>
              <p className="mt-0.5">{feedback.reason}</p>
              {feedback.status === "BLOCKED" && (
                <button
                  type="button"
                  onClick={() =>
                    onOpenOverride({ merchant, mcc, amount: Number(amount), day_of_month: Number(day) })
                  }
                  className="mt-2 inline-flex items-center gap-1.5 rounded-md bg-rose-600 px-3 py-1 text-xs font-medium text-white hover:bg-rose-500 cursor-pointer"
                >
                  <KeyRound className="h-3.5 w-3.5" />
                  Use Emergency Break-Glass Override
                </button>
              )}
            </div>
          )}
        </div>

        <div className="rounded-xl border border-slate-800 bg-slate-900/80 p-5">
          <div className="flex items-center gap-2 mb-4">
            <Clock className="h-5 w-5 text-amber-400" />
            <h2 className="font-semibold text-white">Level 2 Impulse Friction Queue (24h Hold)</h2>
          </div>

          {pendingApprovals.length === 0 ? (
            <p className="text-sm text-slate-400">
              No transactions held for 24-hour cooling-off. Try swiping &gt;$30 under MCC 7832 (Entertainment).
            </p>
          ) : (
            <div className="space-y-3">
              {pendingApprovals.map((tx) => (
                <div
                  key={tx.id}
                  className="rounded-lg border border-amber-500/30 bg-amber-500/5 p-3 flex flex-col gap-2"
                >
                  <div className="flex justify-between items-start">
                    <div>
                      <p className="text-sm font-medium text-white">{tx.merchant}</p>
                      <p className="text-xs text-slate-400">
                        {tx.category} · Day {tx.day_of_month}
                      </p>
                    </div>
                    <span className="text-sm font-semibold text-amber-300">
                      ${tx.amount.toFixed(2)}
                    </span>
                  </div>
                  <p className="text-xs text-slate-400">{tx.reason}</p>
                  <div className="flex gap-2">
                    <button
                      type="button"
                      onClick={() => onResolvePending(tx.id, "approve")}
                      className="inline-flex items-center gap-1 rounded-md bg-emerald-600 px-3 py-1 text-xs font-medium text-white hover:bg-emerald-500 cursor-pointer"
                    >
                      <CheckCircle2 className="h-3.5 w-3.5" /> Approve
                    </button>
                    <button
                      type="button"
                      onClick={() => onResolvePending(tx.id, "cancel")}
                      className="inline-flex items-center gap-1 rounded-md bg-slate-700 px-3 py-1 text-xs font-medium text-white hover:bg-slate-600 cursor-pointer"
                    >
                      <XCircle className="h-3.5 w-3.5" /> Cancel Impulse
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      <div className="rounded-xl border border-slate-800 bg-slate-900/80 p-5 overflow-x-auto">
        <h2 className="font-semibold text-white mb-1">Recent Transactions & One-Tap Categorization</h2>
        <p className="text-xs text-slate-400 mb-4">
          Changing a category immediately recalculates FSM states and trains the merchant lookup model.
        </p>

        <table className="w-full text-left text-xs min-w-[680px]">
          <thead className="border-b border-slate-800 text-slate-400 uppercase">
            <tr>
              <th className="py-2 pr-3">Day</th>
              <th className="py-2 pr-3">Merchant</th>
              <th className="py-2 pr-3">MCC</th>
              <th className="py-2 pr-3">Category (Override)</th>
              <th className="py-2 pr-3">Amount</th>
              <th className="py-2">Status</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-800/70">
            {transactions.map((tx) => (
              <tr key={tx.id} className="hover:bg-slate-800/30">
                <td className="py-2.5 pr-3 text-slate-400">D{tx.day_of_month}</td>
                <td className="py-2.5 pr-3">
                  <div className="font-medium text-slate-200">{tx.merchant}</div>
                  <div className="text-[11px] text-slate-500">{tx.reason}</div>
                </td>
                <td className="py-2.5 pr-3 font-mono text-slate-400">{tx.mcc}</td>
                <td className="py-2.5 pr-3">
                  <select
                    value={tx.category}
                    onChange={(e) => onRecategorize(tx.id, e.target.value)}
                    className="rounded border border-slate-700 bg-slate-950 px-2 py-1 text-xs text-slate-200"
                  >
                    {categories.map((cat) => (
                      <option key={cat} value={cat}>
                        {cat}
                      </option>
                    ))}
                  </select>
                </td>
                <td className="py-2.5 pr-3 font-medium text-white">${tx.amount.toFixed(2)}</td>
                <td className="py-2.5">
                  <span
                    className={`inline-block rounded-full border px-2 py-0.5 text-[11px] font-medium ${
                      STATUS_BADGE[tx.status] || STATUS_BADGE.APPROVED
                    }`}
                  >
                    {tx.status}
                  </span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}