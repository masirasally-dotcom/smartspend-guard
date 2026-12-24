import math
from typing import Dict, List, Tuple
import numpy as np

MCC_TO_CATEGORY: Dict[str, str] = {
    "5411": "Groceries",
    "5422": "Groceries",
    "5499": "Groceries",
    "5812": "Dining Out",
    "5813": "Dining Out",
    "5814": "Dining Out",
    "7832": "Entertainment",
    "7922": "Entertainment",
    "7991": "Entertainment",
    "4900": "Utilities",
    "4814": "Utilities",
    "4899": "Utilities",
}

STATE_COLORS = {
    "NORMAL": "green",
    "WARNING": "yellow",
    "RESTRICTED": "red",
}

VALID_CATEGORIES = ["Groceries", "Dining Out", "Entertainment", "Utilities", "Other"]


def categorize_transaction(
    merchant: str, mcc: str, merchant_overrides: Dict[str, str]
) -> Tuple[str, str]:
    """Returns (category, categorization_source)."""
    key = merchant.strip().lower()
    if key in merchant_overrides:
        return merchant_overrides[key], "user_override_model"
    if mcc in MCC_TO_CATEGORY:
        return MCC_TO_CATEGORY[mcc], "mcc_lookup"

    if any(w in key for w in ("mart", "grocery", "supermarket", "produce", "fresh")):
        return "Groceries", "keyword_heuristic"
    if any(w in key for w in ("cafe", "bistro", "burger", "pizza", "grill", "restaurant", "coffee")):
        return "Dining Out", "keyword_heuristic"
    if any(w in key for w in ("cinema", "movie", "game", "stream", "music", "ticket")):
        return "Entertainment", "keyword_heuristic"
    if any(w in key for w in ("power", "water", "electric", "internet", "fiber", "utility")):
        return "Utilities", "keyword_heuristic"
    return "Other", "default_bucket"


def exponential_smooth(daily_values: List[float], alpha: float = 0.4) -> List[float]:
    if not daily_values:
        return []
    smoothed = [daily_values[0]]
    for val in daily_values[1:]:
        smoothed.append(alpha * val + (1.0 - alpha) * smoothed[-1])
    return smoothed


def build_daily_array(txs: List[dict], current_day: int) -> List[float]:
    days = [0.0] * current_day
    for tx in txs:
        d = int(tx["day_of_month"])
        if 1 <= d <= current_day:
            days[d - 1] += float(tx["amount"])
    return days


def forecast_spend_series(
    txs: List[dict], monthly_limit: float, current_day: int = 10
) -> dict:
    """Linear Regression + Exponential Smoothing forecast across days 1..30."""
    current_day = max(1, min(30, int(current_day)))
    daily = build_daily_array(txs, current_day)
    cumulative = np.cumsum(daily)
    total_spent = float(cumulative[-1]) if len(cumulative) else 0.0

    smoothed_daily = exponential_smooth(daily, alpha=0.4)
    smoothed_avg = float(np.mean(smoothed_daily)) if smoothed_daily else 0.0

    if current_day >= 2:
        x = np.arange(1, current_day + 1, dtype=float)
        reg_slope, intercept = np.polyfit(x, cumulative, 1)
        reg_slope = max(0.0, float(reg_slope))
        slope = round(0.65 * reg_slope + 0.35 * smoothed_avg, 2)
    else:
        slope = total_spent
        intercept = 0.0

    projected_day_30 = round(total_spent + slope * (30 - current_day), 2)

    breach_day = None
    if total_spent >= monthly_limit:
        breach_day = current_day
        warning_msg = f"Limit reached on day {current_day}."
    elif slope > 0:
        days_to_breach = (monthly_limit - total_spent) / slope
        est_day = current_day + math.ceil(days_to_breach)
        if est_day <= 30:
            breach_day = est_day
            warning_msg = (
                f"At your current pace (${slope:.2f}/day), you will exhaust this budget by day {breach_day}."
            )
        else:
            warning_msg = f"On track to finish month with ${max(0.0, monthly_limit - projected_day_30):.2f} remaining."
    else:
        warning_msg = "No spending trend detected yet."

    series = []
    for day in range(1, 31):
        actual = round(float(cumulative[day - 1]), 2) if day <= current_day else None
        if day <= current_day:
            proj = round(max(0.0, slope * day + float(intercept) * 0.35), 2)
        else:
            proj = round(total_spent + slope * (day - current_day), 2)
        series.append(
            {
                "day": f"D{day}",
                "dayNum": day,
                "actual": actual,
                "projected": proj,
                "limit": round(float(monthly_limit), 2),
            }
        )

    return {
        "current_day": current_day,
        "daily_slope": slope,
        "smoothed_daily_avg": round(smoothed_avg, 2),
        "projected_day_30": projected_day_30,
        "breach_day": breach_day,
        "warning_message": warning_msg,
        "series": series,
    }


def markov_month_end_probabilities(
    daily: List[float], monthly_limit: float, current_day: int = 10
) -> dict:
    """
    3-state discrete Markov Chain over cumulative pace ratios:
      0 = NORMAL (<80% of expected pace/limit)
      1 = WARNING (80%..100%)
      2 = RESTRICTED (>=100%)
    """
    if monthly_limit <= 0:
        return {"normal_pct": 0.0, "warning_pct": 0.0, "restricted_pct": 100.0}

    cumulative = np.cumsum(daily)
    states = []
    for d, cum_val in enumerate(cumulative, start=1):
        expected_by_day = (monthly_limit / 30.0) * d
        pace_ratio = cum_val / max(expected_by_day, 1e-6)
        if pace_ratio >= 1.2 or cum_val >= monthly_limit:
            states.append(2)
        elif pace_ratio >= 0.9 or cum_val >= 0.8 * monthly_limit:
            states.append(1)
        else:
            states.append(0)

    counts = np.array(
        [
            [2.0, 1.0, 0.2],
            [0.8, 2.0, 1.2],
            [0.2, 0.6, 2.5],
        ],
        dtype=float,
    )
    for s_prev, s_next in zip(states[:-1], states[1:]):
        counts[s_prev, s_next] += 1.0

    P = counts / counts.sum(axis=1, keepdims=True)
    v0 = np.zeros(3)
    v0[states[-1] if states else 0] = 1.0

    remaining = max(1, 30 - current_day)
    vn = v0 @ np.linalg.matrix_power(P, remaining)
    return {
        "normal_pct": round(float(vn[0] * 100), 1),
        "warning_pct": round(float(vn[1] * 100), 1),
        "restricted_pct": round(float(vn[2] * 100), 1),
    }


def calculate_health_score(budgets: List[dict], transactions: List[dict], vault_balance: float) -> dict:
    score = 100
    restricted_count = sum(1 for b in budgets if b["state"] == "RESTRICTED")
    warning_count = sum(1 for b in budgets if b["state"] == "WARNING")
    blocked_count = sum(1 for t in transactions if t["status"] == "BLOCKED")
    override_count = sum(1 for t in transactions if t["status"] == "OVERRIDE_APPROVED")

    penalties = (
        restricted_count * 18
        + warning_count * 7
        + blocked_count * 4
        + override_count * 3
    )
    vault_bonus = min(15, int(vault_balance // 10))
    final_score = max(0, min(100, score - penalties + vault_bonus))

    return {
        "score": final_score,
        "penalties": penalties,
        "vault_bonus": vault_bonus,
        "label": "Excellent" if final_score >= 80 else "Fair" if final_score >= 55 else "Needs Discipline",
    }


def run_monte_carlo_simulation(num_accounts: int = 1000, seed: int = 42) -> dict:
    """Simulates N user accounts over 30 days and validates Day-10 forecast accuracy."""
    num_accounts = max(100, min(5000, int(num_accounts)))
    rng = np.random.default_rng(seed)

    budgets = rng.uniform(600.0, 2800.0, size=num_accounts)
    pace_multipliers = rng.choice([0.82, 1.00, 1.22], size=num_accounts, p=[0.42, 0.30, 0.28])
    daily_means = (budgets / 30.0) * pace_multipliers

    tp = tn = fp = fn = 0
    overspend_prevented = 0.0
    final_utilizations = []
    sample_accounts = []

    days_x = np.arange(1, 11, dtype=float)
    for i in range(num_accounts):
        budget = float(budgets[i])
        mu = float(daily_means[i])
        daily_spend = np.maximum(0.0, rng.normal(loc=mu, scale=mu * 0.45, size=30))
        if rng.random() < 0.25:
            spike_day = int(rng.integers(2, 29))
            daily_spend[spike_day] += budget * rng.uniform(0.08, 0.18)

        cum = np.cumsum(daily_spend)
        slope, _ = np.polyfit(days_x, cum[:10], 1)
        smoothed = exponential_smooth(daily_spend[:10].tolist(), alpha=0.4)
        blended_rate = 0.65 * max(0.0, float(slope)) + 0.35 * float(np.mean(smoothed))
        predicted_day_30 = float(cum[9]) + blended_rate * 20.0
        actual_day_30 = float(cum[29])

        pred_breach = predicted_day_30 > budget
        actual_breach = actual_day_30 > budget

        if pred_breach and actual_breach:
            tp += 1
            overspend_prevented += actual_day_30 - budget
        elif not pred_breach and not actual_breach:
            tn += 1
        elif pred_breach and not actual_breach:
            fp += 1
        else:
            fn += 1

        util_pct = (actual_day_30 / budget) * 100.0
        final_utilizations.append(util_pct)

        if i < 8:
            sample_accounts.append(
                {
                    "account_id": f"SS-{1001 + i}",
                    "budget": round(budget, 2),
                    "day_10_spent": round(float(cum[9]), 2),
                    "predicted_30": round(predicted_day_30, 2),
                    "actual_30": round(actual_day_30, 2),
                    "pred_breach": bool(pred_breach),
                    "actual_breach": bool(actual_breach),
                    "accurate": bool(pred_breach == actual_breach),
                }
            )

    accuracy = ((tp + tn) / num_accounts) * 100.0
    precision = (tp / (tp + fp) * 100.0) if (tp + fp) else 0.0
    recall = (tp / (tp + fn) * 100.0) if (tp + fn) else 0.0

    bins = [0, 60, 80, 100, 120, 140, 300]
    labels = ["<60%", "60-80%", "80-100%", "100-120%", "120-140%", ">140%"]
    counts, _ = np.histogram(final_utilizations, bins=bins)
    histogram = [{"range": lbl, "accounts": int(cnt)} for lbl, cnt in zip(labels, counts)]

    return {
        "accounts_simulated": num_accounts,
        "true_positives": tp,
        "true_negatives": tn,
        "false_positives": fp,
        "false_negatives": fn,
        "accuracy_pct": round(accuracy, 1),
        "precision_pct": round(precision, 1),
        "recall_pct": round(recall, 1),
        "avg_overspend_prevented": round(overspend_prevented / tp, 2) if tp else 0.0,
        "histogram": histogram,
        "sample_accounts": sample_accounts,
    }