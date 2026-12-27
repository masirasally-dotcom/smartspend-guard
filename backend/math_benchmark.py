"""Model comparison benchmark for SmartSpend Guard Math Workbench.

Compares OLS Linear Regression, Exponential Smoothing (EWMA), and a Blended
Predictor on simulated spending trajectories using MAE, RMSE, Precision, Recall,
and F1 score for Day-30 budget breach prediction.
"""

from typing import Dict, List
import numpy as np


def _linear_forecast(cumulative: np.ndarray, horizon: int = 30) -> float:
    n = len(cumulative)
    x = np.arange(1, n + 1, dtype=float)
    slope, intercept = np.polyfit(x, cumulative, 1)
    return float(max(0.0, slope * horizon + intercept))


def _ewma_forecast(daily_spend: np.ndarray, alpha: float = 0.35, horizon: int = 30) -> float:
    n = len(daily_spend)
    level = float(daily_spend[0])
    for val in daily_spend[1:]:
        level = alpha * float(val) + (1.0 - alpha) * level
    remaining = max(0, horizon - n)
    return float(max(0.0, np.sum(daily_spend) + level * remaining))


def _classification_metrics(y_true: np.ndarray, y_pred: np.ndarray) -> Dict[str, float]:
    tp = int(np.sum((y_true == 1) & (y_pred == 1)))
    fp = int(np.sum((y_true == 0) & (y_pred == 1)))
    fn = int(np.sum((y_true == 1) & (y_pred == 0)))
    precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    f1 = (
        2.0 * precision * recall / (precision + recall)
        if (precision + recall) > 0
        else 0.0
    )
    return {
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
        "tp": tp,
        "fp": fp,
        "fn": fn,
    }


def run_model_comparison(
    num_accounts: int = 500,
    observed_days: int = 10,
    monthly_limit: float = 1200.0,
    seed: int = 42,
    alpha: float = 0.35,
    blend_weight_ols: float = 0.5,
) -> Dict:
    rng = np.random.default_rng(seed)
    horizon = 30

    actual_totals = np.zeros(num_accounts)
    ols_preds = np.zeros(num_accounts)
    ewma_preds = np.zeros(num_accounts)
    blend_preds = np.zeros(num_accounts)

    for i in range(num_accounts):
        base_daily = rng.uniform(25.0, 55.0)
        volatility = rng.uniform(5.0, 18.0)
        drift = rng.uniform(-0.3, 0.8)
        days = np.arange(horizon, dtype=float)
        daily = np.clip(base_daily + drift * days + rng.normal(0.0, volatility, size=horizon), 0.0, None)
        cumulative = np.cumsum(daily)

        obs_daily = daily[:observed_days]
        obs_cum = cumulative[:observed_days]

        actual_totals[i] = cumulative[-1]
        ols_preds[i] = _linear_forecast(obs_cum, horizon=horizon)
        ewma_preds[i] = _ewma_forecast(obs_daily, alpha=alpha, horizon=horizon)
        blend_preds[i] = (
            blend_weight_ols * ols_preds[i] + (1.0 - blend_weight_ols) * ewma_preds[i]
        )

    actual_breach = (actual_totals > monthly_limit).astype(int)

    def _summarize(name: str, preds: np.ndarray) -> Dict:
        errors = preds - actual_totals
        mae = float(np.mean(np.abs(errors)))
        rmse = float(np.sqrt(np.mean(errors ** 2)))
        pred_breach = (preds > monthly_limit).astype(int)
        clf = _classification_metrics(actual_breach, pred_breach)
        return {
            "model": name,
            "mae": round(mae, 2),
            "rmse": round(rmse, 2),
            **clf,
        }

    models: List[Dict] = [
        _summarize("Linear Regression (OLS)", ols_preds),
        _summarize(f"Exponential Smoothing (α={alpha})", ewma_preds),
        _summarize(f"Blended Predictor ({int(blend_weight_ols*100)}% OLS)", blend_preds),
    ]
    best = min(models, key=lambda m: m["rmse"])

    return {
        "config": {
            "num_accounts": num_accounts,
            "observed_days": observed_days,
            "monthly_limit": monthly_limit,
            "seed": seed,
            "alpha": alpha,
            "blend_weight_ols": blend_weight_ols,
        },
        "breach_rate": round(float(np.mean(actual_breach)), 4),
        "best_model_by_rmse": best["model"],
        "models": models,
    }
