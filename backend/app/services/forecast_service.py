import time
import uuid
import warnings
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.json_utils import sanitize_json_value
from app.core.time_utils import RESAMPLE_FREQ_MAP, format_period_label
from app.models.dataset import Dataset
from app.models.forecast import Forecast
from app.models.user import User
from app.services.dataset_service import load_dataset_dataframe, resolve_dataset_version

SEASONAL_PERIOD_MAP = {"D": 7, "W": 52, "M": 12, "Q": 4, "Y": 1}
MIN_OBSERVATIONS = 12


def _detect_frequency(dt_index: pd.DatetimeIndex) -> str:
    unique_dates = pd.Series(dt_index).drop_duplicates().sort_values()
    if len(unique_dates) < 2:
        return "M"
    median_days = float(unique_dates.diff().dropna().dt.total_seconds().median() / 86400.0)
    if median_days <= 2.0:
        return "D"
    if median_days <= 10.0:
        return "W"
    if median_days <= 45.0:
        return "M"
    if median_days <= 120.0:
        return "Q"
    return "Y"


def _compute_forecast_metrics(y_true: np.ndarray, y_pred: np.ndarray) -> Dict[str, Optional[float]]:
    mae = float(np.mean(np.abs(y_true - y_pred)))
    rmse = float(np.sqrt(np.mean((y_true - y_pred) ** 2)))

    denom = np.abs(y_true) + np.abs(y_pred)
    with np.errstate(divide="ignore", invalid="ignore"):
        smape_terms = np.where(denom == 0, 0.0, (2.0 * np.abs(y_true - y_pred)) / denom)
    smape = float(np.mean(smape_terms) * 100.0)

    if np.all(y_true != 0):
        mape = round(float(np.mean(np.abs((y_true - y_pred) / y_true)) * 100.0), 2)
    else:
        mape = None

    return {
        "mae": round(mae, 4),
        "rmse": round(rmse, 4),
        "smape_pct": round(smape, 2),
        "mape_pct": mape,
    }


def _compute_seasonality_strength(series: pd.Series, period: int) -> Optional[float]:
    if period <= 1 or len(series) < 2 * period:
        return None
    vals = series.to_numpy(dtype=float)
    trend = pd.Series(vals).rolling(window=period, center=True, min_periods=1).mean().to_numpy()
    detrended = vals - trend
    seasonal_means = np.array([np.mean(detrended[i::period]) for i in range(period)])
    seasonal = np.resize(seasonal_means, len(vals))
    resid = detrended - seasonal
    var_detrended = float(np.var(detrended))
    if var_detrended <= 0:
        return 0.0
    return round(max(0.0, min(1.0, 1.0 - float(np.var(resid)) / var_detrended)), 3)


def _fit_and_predict_naive(
    train: pd.Series, steps: int, seasonal_period: int
) -> Tuple[np.ndarray, Optional[np.ndarray], Optional[np.ndarray]]:
    if seasonal_period > 1 and len(train) >= seasonal_period:
        cycle = train.iloc[-seasonal_period:].to_numpy(dtype=float)
        preds = np.resize(cycle, steps)
    else:
        preds = np.full(steps, float(train.iloc[-1]), dtype=float)
    return preds, None, None


def _fit_and_predict_exp_smoothing(
    train: pd.Series, steps: int, seasonal_period: int
) -> Tuple[np.ndarray, Optional[np.ndarray], Optional[np.ndarray]]:
    from statsmodels.tsa.holtwinters import ExponentialSmoothing, Holt

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        arr = train.to_numpy(dtype=float)
        if seasonal_period > 1 and len(train) >= 2 * seasonal_period:
            model = ExponentialSmoothing(
                arr,
                trend="add",
                seasonal="add",
                seasonal_periods=seasonal_period,
                initialization_method="estimated",
            ).fit(optimized=True)
        else:
            model = Holt(arr, initialization_method="estimated").fit(optimized=True)
        preds = np.asarray(model.forecast(steps), dtype=float)
    return preds, None, None


def _fit_and_predict_autoreg(
    train: pd.Series, steps: int
) -> Tuple[np.ndarray, Optional[np.ndarray], Optional[np.ndarray]]:
    from statsmodels.tsa.ar_model import AutoReg

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        arr = train.to_numpy(dtype=float)
        lags = min(3, max(1, len(arr) // 4))
        model = AutoReg(arr, lags=lags, trend="ct").fit()
        pred_res = model.get_prediction(start=len(arr), end=len(arr) + steps - 1)
        preds = np.asarray(pred_res.predicted_mean, dtype=float)
        ci = np.asarray(pred_res.conf_int(alpha=0.05), dtype=float)
        return preds, ci[:, 0], ci[:, 1]


def _fit_and_predict_sarimax(
    train: pd.Series, steps: int
) -> Tuple[np.ndarray, Optional[np.ndarray], Optional[np.ndarray]]:
    from statsmodels.tsa.statespace.sarimax import SARIMAX

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        model = SARIMAX(
            train.to_numpy(dtype=float),
            order=(1, 1, 1),
            enforce_stationarity=False,
            enforce_invertibility=False,
        ).fit(disp=False)
        forecast_res = model.get_forecast(steps=steps)
        preds = np.asarray(forecast_res.predicted_mean, dtype=float)
        ci = np.asarray(forecast_res.conf_int(alpha=0.05), dtype=float)
        return preds, ci[:, 0], ci[:, 1]


def train_and_save_forecast(
    db: Session,
    user: User,
    dataset: Dataset,
    date_column: str,
    target_column: str,
    horizon: int = 6,
    frequency: str = "auto",
    aggregation: str = "sum",
    version_id: Optional[uuid.UUID] = None,
) -> Forecast:
    t0 = time.perf_counter()
    version = resolve_dataset_version(db, dataset, version_id=version_id)
    df = load_dataset_dataframe(dataset, version=version)

    if date_column not in df.columns:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Date column '{date_column}' does not exist in dataset.",
        )
    if target_column not in df.columns:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Target column '{target_column}' does not exist in dataset.",
        )
    if date_column == target_column:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Date column and target column must be different.",
        )

    working = df[[date_column, target_column]].copy()
    raw_rows = len(working)

    working["_dt"] = pd.to_datetime(working[date_column], errors="coerce", format="mixed")
    invalid_dates = int(working["_dt"].isna().sum())
    working["_y"] = pd.to_numeric(working[target_column], errors="coerce")
    invalid_targets = int(working["_y"].isna().sum())

    working = working.dropna(subset=["_dt", "_y"]).sort_values("_dt")
    if len(working) < MIN_OBSERVATIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Insufficient valid time-series observations ({len(working)} valid rows). "
                f"At least {MIN_OBSERVATIONS} chronological observations are required for reliable forecasting."
            ),
        )

    duplicate_dates = int(working["_dt"].duplicated().sum())
    detected_freq = _detect_frequency(pd.DatetimeIndex(working["_dt"])) if frequency == "auto" else frequency
    resample_code = RESAMPLE_FREQ_MAP[detected_freq]
    seasonal_period = SEASONAL_PERIOD_MAP[detected_freq]

    resampler = working.set_index("_dt")["_y"].resample(resample_code)
    grouped = resampler.sum(min_count=1) if aggregation == "sum" else resampler.mean()
    missing_gaps = int(grouped.isna().sum())
    if missing_gaps > 0:
        grouped = grouped.interpolate(method="linear").ffill().bfill()

    if len(grouped) < MIN_OBSERVATIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"After aggregating at '{detected_freq}' frequency, only {len(grouped)} periods exist. "
                f"At least {MIN_OBSERVATIONS} periods are required."
            ),
        )

    if float(grouped.std(ddof=0)) == 0.0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Target series is constant (zero variance) and cannot be meaningfully forecast.",
        )

    x_idx = np.arange(len(grouped), dtype=float)
    slope = float(np.polyfit(x_idx, grouped.to_numpy(dtype=float), 1)[0])
    mean_level = float(np.mean(np.abs(grouped.to_numpy(dtype=float)))) or 1.0
    rel_slope = slope / mean_level
    trend_direction = (
        "increasing" if rel_slope > 0.01 else "decreasing" if rel_slope < -0.01 else "flat"
    )
    seasonality_strength = _compute_seasonality_strength(grouped, seasonal_period)

    # Strict chronological train/test split + expanding-window backtest when >= 24 periods exist
    test_len = min(max(3, int(len(grouped) * 0.2)), len(grouped) // 3)
    train_series = grouped.iloc[:-test_len]
    test_series = grouped.iloc[-test_len:]
    y_test = test_series.to_numpy(dtype=float)

    use_expanding = len(grouped) >= 24 and test_len >= 3
    earlier_train = grouped.iloc[: -(2 * test_len)] if use_expanding else None
    earlier_test = grouped.iloc[-(2 * test_len) : -test_len] if use_expanding else None

    def _evaluate_candidate(name: str, fit_fn, supports_ci: bool) -> Optional[Dict[str, Any]]:
        try:
            preds, _, _ = fit_fn(train_series, test_len)
            if not np.all(np.isfinite(preds)):
                return None
            latest_metrics = _compute_forecast_metrics(y_test, preds)
            eval_metrics = dict(latest_metrics)

            if use_expanding and earlier_train is not None and len(earlier_train) >= 8:
                try:
                    e_preds, _, _ = fit_fn(earlier_train, test_len)
                    if np.all(np.isfinite(e_preds)):
                        e_metrics = _compute_forecast_metrics(
                            earlier_test.to_numpy(dtype=float), e_preds
                        )
                        eval_metrics["mae"] = round((latest_metrics["mae"] + e_metrics["mae"]) / 2.0, 4)
                        eval_metrics["rmse"] = round((latest_metrics["rmse"] + e_metrics["rmse"]) / 2.0, 4)
                        eval_metrics["smape_pct"] = round(
                            (latest_metrics["smape_pct"] + e_metrics["smape_pct"]) / 2.0, 2
                        )
                        if (
                            latest_metrics["mape_pct"] is not None
                            and e_metrics["mape_pct"] is not None
                        ):
                            eval_metrics["mape_pct"] = round(
                                (latest_metrics["mape_pct"] + e_metrics["mape_pct"]) / 2.0, 2
                            )
                except Exception:
                    pass

            return {
                "model_name": name,
                "backtest_preds": preds,
                "metrics": eval_metrics,
                "supports_ci": supports_ci,
            }
        except Exception:
            return None

    candidate_specs = (
        (
            "Seasonal/Naive Baseline",
            lambda tr, st: _fit_and_predict_naive(tr, st, seasonal_period),
            False,
        ),
        (
            "Holt-Winters Exponential Smoothing",
            lambda tr, st: _fit_and_predict_exp_smoothing(tr, st, seasonal_period),
            False,
        ),
        ("AutoReg (Statsmodels AR)", _fit_and_predict_autoreg, True),
        ("SARIMAX (1,1,1)", _fit_and_predict_sarimax, True),
    )
    fit_by_name = {name: fn for name, fn, _ in candidate_specs}

    candidates: List[Dict[str, Any]] = []
    for model_label, fit_callable, has_ci in candidate_specs:
        cand = _evaluate_candidate(model_label, fit_callable, has_ci)
        if cand is not None:
            candidates.append(cand)

    best = min(candidates, key=lambda c: c["metrics"]["rmse"])
    best_name = best["model_name"]
    supports_ci = bool(best["supports_ci"])

    fut_preds = None
    fut_low = None
    fut_high = None
    try:
        fut_preds, fut_low, fut_high = fit_by_name[best_name](grouped, horizon)
    except Exception:
        fut_preds = None

    if fut_preds is None or not np.all(np.isfinite(fut_preds)):
        fut_preds, fut_low, fut_high = _fit_and_predict_naive(grouped, horizon, seasonal_period)
        best_name = "Seasonal/Naive Baseline (Fallback)"
        supports_ci = False

    if fut_low is not None and fut_high is not None:
        if not (np.all(np.isfinite(fut_low)) and np.all(np.isfinite(fut_high))):
            fut_low = None
            fut_high = None
            supports_ci = False

    series_rows: List[Dict[str, Any]] = []
    backtest_map = {
        ts: float(pred) for ts, pred in zip(test_series.index, best["backtest_preds"])
    }
    for ts, actual_val in grouped.items():
        series_rows.append(
            {
                "period": format_period_label(ts, detected_freq),
                "kind": "backtest" if ts in backtest_map else "historical",
                "actual": round(float(actual_val), 4),
                "predicted": round(backtest_map[ts], 4) if ts in backtest_map else None,
                "lower_ci": None,
                "upper_ci": None,
            }
        )

    last_ts = grouped.index[-1]
    future_index = pd.date_range(start=last_ts, periods=horizon + 1, freq=resample_code)[1:]
    for idx, ts in enumerate(future_index):
        series_rows.append(
            {
                "period": format_period_label(ts, detected_freq),
                "kind": "forecast",
                "actual": None,
                "predicted": round(float(fut_preds[idx]), 4),
                "lower_ci": round(float(fut_low[idx]), 4) if fut_low is not None else None,
                "upper_ci": round(float(fut_high[idx]), 4) if fut_high is not None else None,
            }
        )

    warnings_list: List[str] = []
    if invalid_dates > 0:
        warnings_list.append(f"{invalid_dates} row(s) with unparseable dates were dropped.")
    if invalid_targets > 0:
        warnings_list.append(f"{invalid_targets} row(s) with non-numeric or missing targets were dropped.")
    if duplicate_dates > 0:
        warnings_list.append(f"{duplicate_dates} duplicate timestamps were aggregated via {aggregation}.")
    if missing_gaps > 0:
        warnings_list.append(f"{missing_gaps} missing period gap(s) were linearly interpolated.")
    if np.any(y_test == 0):
        warnings_list.append("Zero target values exist in the held-out period; sMAPE is reported instead of MAPE.")
    if horizon > len(grouped) // 2:
        warnings_list.append(
            f"Forecast horizon ({horizon}) exceeds half of available history ({len(grouped)} periods); long-horizon uncertainty is elevated."
        )

    diagnostics = {
        "raw_rows": raw_rows,
        "periods_count": int(len(grouped)),
        "train_periods": int(len(train_series)),
        "backtest_periods": int(len(test_series)),
        "backtest_method": "expanding_window_2_splits" if use_expanding else "single_chronological_split",
        "trend_direction": trend_direction,
        "trend_slope_per_period": round(slope, 4),
        "seasonality_strength": seasonality_strength,
        "confidence_intervals_supported": supports_ci,
        "warnings": warnings_list,
    }

    backtest_summary = {
        "winner": best_name,
        "winner_metrics": best["metrics"],
        "models": [
            {"model_name": c["model_name"], "metrics": c["metrics"], "supports_ci": c["supports_ci"]}
            for c in candidates
        ],
    }

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    forecast = Forecast(
        user_id=user.id,
        dataset_id=dataset.id,
        version_id=version.id,
        date_column=date_column,
        target_column=target_column,
        detected_frequency=detected_freq,
        horizon=horizon,
        model_used=best_name,
        backtest_metrics_json=sanitize_json_value(backtest_summary),
        series_json=sanitize_json_value(series_rows),
        diagnostics_json=sanitize_json_value(diagnostics),
        training_time_ms=elapsed_ms,
    )
    db.add(forecast)
    db.commit()
    db.refresh(forecast)
    return forecast
