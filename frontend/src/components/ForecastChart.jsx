import {
  ResponsiveContainer,
  LineChart,
  Line,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Legend,
  ReferenceLine,
} from "recharts";

export default function ForecastChart({ forecast }) {
  return (
    <div className="rounded-xl border border-slate-800 bg-slate-900/80 p-5">
      <div className="flex flex-wrap items-center justify-between gap-2 mb-4">
        <div>
          <h2 className="text-base font-semibold text-white">
            Predictive Spending Trajectory (Day 1–30)
          </h2>
          <p className="text-xs text-slate-400">
            Smoothed Linear Regression slope: ${forecast.daily_slope}/day · Projected Day 30:{" "}
            <span className="text-indigo-300 font-medium">${forecast.projected_day_30}</span>
          </p>
        </div>
        <span className="text-xs rounded-full bg-indigo-500/15 text-indigo-300 border border-indigo-500/30 px-3 py-1">
          {forecast.warning_message}
        </span>
      </div>

      <div className="h-72 w-full">
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={forecast.series} margin={{ top: 10, right: 16, left: 0, bottom: 0 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
            <XAxis dataKey="day" stroke="#64748b" tick={{ fontSize: 11 }} interval={2} />
            <YAxis stroke="#64748b" tick={{ fontSize: 11 }} tickFormatter={(v) => `$${v}`} />
            <Tooltip
              contentStyle={{
                backgroundColor: "#0f172a",
                border: "1px solid #334155",
                borderRadius: "0.5rem",
                fontSize: "12px",
              }}
            />
            <Legend wrapperStyle={{ fontSize: "12px" }} />
            <ReferenceLine
              x={`D${forecast.current_day}`}
              stroke="#64748b"
              strokeDasharray="4 4"
              label={{ value: "Today", fill: "#94a3b8", fontSize: 11 }}
            />
            <Line
              type="monotone"
              dataKey="actual"
              name="Actual Spend"
              stroke="#10b981"
              strokeWidth={2.5}
              dot={false}
              connectNulls={false}
            />
            <Line
              type="monotone"
              dataKey="projected"
              name="Regression Trend"
              stroke="#6366f1"
              strokeWidth={2}
              strokeDasharray="6 4"
              dot={false}
            />
            <Line
              type="monotone"
              dataKey="limit"
              name="Total Budget Limit"
              stroke="#f43f5e"
              strokeWidth={1.8}
              dot={false}
            />
          </LineChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}