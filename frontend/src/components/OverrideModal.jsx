import { useState } from "react";
import { KeyRound, X } from "lucide-react";
import { api } from "../api";

export default function OverrideModal({ txPayload, onClose, onVerified }) {
  const [step, setStep] = useState(1);
  const [demoOtp, setDemoOtp] = useState("");
  const [otpInput, setOtpInput] = useState("");
  const [rationale, setRationale] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  if (!txPayload) return null;

  async function handleRequestOtp() {
    setLoading(true);
    setError("");
    try {
      const res = await api.requestOtp(txPayload);
      setDemoOtp(res.demo_otp);
      setStep(2);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  async function handleVerify(e) {
    e.preventDefault();
    setLoading(true);
    setError("");
    try {
      await api.verifyOverride({ otp_code: otpInput, rationale });
      onVerified();
      onClose();
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4">
      <div className="w-full max-w-md rounded-xl border border-slate-700 bg-slate-900 p-5 shadow-xl">
        <div className="flex items-center justify-between mb-3">
          <div className="flex items-center gap-2 text-rose-400">
            <KeyRound className="h-5 w-5" />
            <h3 className="font-semibold text-white">Emergency Break-Glass Override</h3>
          </div>
          <button type="button" onClick={onClose} className="text-slate-400 hover:text-white cursor-pointer">
            <X className="h-5 w-5" />
          </button>
        </div>

        <p className="text-xs text-slate-400 mb-4">
          Bypassing Hard Lock for <strong className="text-white">{txPayload.merchant}</strong> ($
          {txPayload.amount.toFixed(2)}). All overrides require 2FA verification and are permanently recorded in the cooling-off ledger.
        </p>

        {error && (
          <div className="mb-3 rounded-lg border border-rose-500/40 bg-rose-500/10 p-2 text-xs text-rose-300">
            {error}
          </div>
        )}

        {step === 1 ? (
          <button
            type="button"
            disabled={loading}
            onClick={handleRequestOtp}
            className="w-full rounded-lg bg-rose-600 py-2 text-sm font-medium text-white hover:bg-rose-500 disabled:opacity-50 cursor-pointer"
          >
            {loading ? "Generating OTP..." : "Send 2FA Verification Code"}
          </button>
        ) : (
          <form onSubmit={handleVerify} className="space-y-3">
            <div className="rounded-lg border border-indigo-500/30 bg-indigo-500/10 p-2.5 text-xs text-indigo-200">
              Sandbox Demo OTP: <span className="font-mono font-bold text-white">{demoOtp}</span>
            </div>

            <div>
              <label className="text-xs text-slate-400 block mb-1">Enter 6-Digit OTP</label>
              <input
                type="text"
                required
                maxLength={6}
                value={otpInput}
                onChange={(e) => setOtpInput(e.target.value)}
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm font-mono text-white"
              />
            </div>

            <div>
              <label className="text-xs text-slate-400 block mb-1">
                Mandatory Rationale (min 8 characters)
              </label>
              <textarea
                required
                minLength={8}
                rows={3}
                value={rationale}
                onChange={(e) => setRationale(e.target.value)}
                placeholder="e.g., Urgent medical prescription at late-night clinic"
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
              />
            </div>

            <button
              type="submit"
              disabled={loading}
              className="w-full rounded-lg bg-rose-600 py-2 text-sm font-medium text-white hover:bg-rose-500 disabled:opacity-50 cursor-pointer"
            >
              {loading ? "Verifying..." : "Authorize Override & Log"}
            </button>
          </form>
        )}
      </div>
    </div>
  );
}