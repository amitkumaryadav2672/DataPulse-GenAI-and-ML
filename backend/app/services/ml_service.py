from __future__ import annotations

import io
import logging
import time
import uuid
from typing import TYPE_CHECKING, Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
from fastapi import HTTPException, status
from sqlalchemy.orm import Session

if TYPE_CHECKING:
    from sklearn.compose import ColumnTransformer
    from sklearn.pipeline import Pipeline

from app.core.config import get_settings
from app.core.database import get_session_factory
from app.core.json_utils import sanitize_json_value
from app.models.dataset import Dataset
from app.models.ml import ModelArtifact, ModelMetric, ModelRun
from app.models.user import User
from app.services.dataset_service import (
    infer_column_type,
    load_dataset_dataframe,
    resolve_dataset_version,
)
from app.services.storage_service import StorageService

logger = logging.getLogger("datapulse.ml")

CAUSATION_NOTE = (
    "Feature importance reflects predictive contribution within this trained model "
    "on your dataset; it does NOT prove causation."
)

MODEL_LIMITATIONS = {
    "Baseline (Mean Predictor)": "Always predicts the training-set average; ignores all input features.",
    "Linear Regression": "Assumes linear feature-target relationships and is sensitive to outliers and multicollinearity.",
    "Random Forest Regressor": "Cannot extrapolate predictions outside the range of targets seen in training data.",
    "Gradient Boosting Regressor": "Can overfit small or noisy datasets if trees are too deep or unregularized.",
    "Baseline (Majority Class)": "Always predicts the most frequent training class; fails on minority classes.",
    "Logistic Regression": "Assumes linear decision boundaries in transformed feature space.",
    "Random Forest Classifier": "Higher memory footprint and slower inference than linear models; less calibrated probabilities.",
    "Gradient Boosting Classifier": "Sensitive to noisy labels and requires careful tuning on small datasets.",
    "K-Means": "Assumes roughly spherical, similarly sized clusters and is sensitive to outliers and chosen k.",
}


def _suggest_ml_from_df(
    df: pd.DataFrame, dataset_id: uuid.UUID, version_id: uuid.UUID
) -> Dict[str, Any]:
    """Recommend valid ML tasks, targets, and features from an already-loaded DataFrame."""
    row_count = int(len(df))

    usable_features: List[str] = []
    excluded: List[Dict[str, str]] = []
    regression_targets: List[str] = []
    classification_targets: List[str] = []

    for col in df.columns:
        col_str = str(col)
        series = df[col]
        missing_pct = float(series.isna().mean() * 100.0)
        unique_count = int(series.nunique(dropna=True))
        inferred = infer_column_type(series)

        if unique_count <= 1:
            excluded.append({"column": col_str, "reason": "Constant (zero variance)"})
            continue
        if missing_pct > 60.0:
            excluded.append({"column": col_str, "reason": f"High missingness ({missing_pct:.1f}%)"})
            continue
        if inferred == "datetime":
            excluded.append({"column": col_str, "reason": "Datetime column (use Forecasting or extract features)"})
            continue
        if inferred == "text":
            excluded.append({"column": col_str, "reason": "Free-text column"})
            continue

        is_id = (
            unique_count == row_count
            and missing_pct == 0.0
            and row_count > 10
            and ("id" in col_str.lower() or inferred != "numeric")
        )
        if is_id:
            excluded.append({"column": col_str, "reason": "Potential unique identifier"})
            continue

        usable_features.append(col_str)
        if inferred == "numeric" and unique_count > 10:
            regression_targets.append(col_str)
        elif (inferred in {"categorical", "boolean"} and 2 <= unique_count <= 20) or (
            inferred == "numeric" and 2 <= unique_count <= 10
        ):
            classification_targets.append(col_str)

    tasks: List[Dict[str, Any]] = []
    if regression_targets and row_count >= 15:
        tasks.append(
            {
                "task_type": "regression",
                "suitable": True,
                "candidate_targets": regression_targets,
                "default_target": regression_targets[-1],
                "reason": "Continuous numeric targets available.",
            }
        )
    if classification_targets and row_count >= 15:
        tasks.append(
            {
                "task_type": "classification",
                "suitable": True,
                "candidate_targets": classification_targets,
                "default_target": classification_targets[-1],
                "reason": "Discrete class targets with 2–20 categories available.",
            }
        )
    if len(usable_features) >= 2 and row_count >= 10:
        tasks.append(
            {
                "task_type": "clustering",
                "suitable": True,
                "candidate_targets": [],
                "default_target": None,
                "reason": "At least 2 usable features available for K-Means segmentation.",
            }
        )

    if not tasks:
        recommended = "clustering"
    else:
        recommended = tasks[0]["task_type"]

    return {
        "dataset_id": dataset_id,
        "version_id": version_id,
        "recommended_task": recommended,
        "tasks": tasks,
        "usable_features": usable_features,
        "excluded_columns": excluded,
        "row_count": row_count,
    }


def suggest_ml_setup(
    db: Session, dataset: Dataset, version_id: Optional[uuid.UUID] = None
) -> Dict[str, Any]:
    """Inspect active dataset version and recommend valid ML tasks, targets, and features."""
    version = resolve_dataset_version(db, dataset, version_id=version_id)
    df = load_dataset_dataframe(dataset, version=version)
    return _suggest_ml_from_df(df, dataset.id, version.id)


def _split_feature_types(X: pd.DataFrame) -> Tuple[List[str], List[str]]:
    num_cols: List[str] = []
    cat_cols: List[str] = []
    for col in X.columns:
        inferred = infer_column_type(X[col])
        if inferred in {"numeric", "boolean"} and pd.api.types.is_numeric_dtype(X[col]):
            num_cols.append(str(col))
        else:
            cat_cols.append(str(col))
    return num_cols, cat_cols


def _build_preprocessor_from_types(
    num_cols: List[str], cat_cols: List[str]
) -> ColumnTransformer:
    from sklearn.compose import ColumnTransformer
    from sklearn.impute import SimpleImputer
    from sklearn.pipeline import Pipeline
    from sklearn.preprocessing import OneHotEncoder, StandardScaler

    transformers = []
    if num_cols:
        transformers.append(
            (
                "num",
                Pipeline(
                    steps=[
                        ("imputer", SimpleImputer(strategy="median")),
                        ("scaler", StandardScaler()),
                    ]
                ),
                num_cols,
            )
        )
    if cat_cols:
        transformers.append(
            (
                "cat",
                Pipeline(
                    steps=[
                        ("imputer", SimpleImputer(strategy="most_frequent")),
                        (
                            "encoder",
                            OneHotEncoder(
                                handle_unknown="ignore",
                                max_categories=25,
                                sparse_output=False,
                            ),
                        ),
                    ]
                ),
                cat_cols,
            )
        )

    if not transformers:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No usable numeric or categorical features remain for training.",
        )

    return ColumnTransformer(transformers=transformers)


def _build_preprocessor(X: pd.DataFrame) -> Tuple[ColumnTransformer, List[str], List[str]]:
    num_cols, cat_cols = _split_feature_types(X)
    return _build_preprocessor_from_types(num_cols, cat_cols), num_cols, cat_cols


def _extract_feature_importance(
    pipeline: Pipeline,
    feature_columns: List[str],
) -> List[Dict[str, Any]]:
    prep: ColumnTransformer = pipeline.named_steps["prep"]
    estimator = pipeline.named_steps["model"]

    raw_importances: Optional[np.ndarray] = None
    if hasattr(estimator, "feature_importances_"):
        raw_importances = np.asarray(estimator.feature_importances_, dtype=float)
    elif hasattr(estimator, "coef_"):
        coefs = np.asarray(estimator.coef_, dtype=float)
        raw_importances = np.mean(np.abs(coefs), axis=0) if coefs.ndim > 1 else np.abs(coefs)

    if raw_importances is None or raw_importances.size == 0:
        return []

    try:
        out_names = list(prep.get_feature_names_out())
    except Exception:
        return []

    if len(out_names) != len(raw_importances):
        return []

    # Aggregate one-hot encoded column importances back to original column name
    aggregated: Dict[str, float] = {col: 0.0 for col in feature_columns}
    sorted_features = sorted(feature_columns, key=len, reverse=True)

    for out_name, val in zip(out_names, raw_importances):
        stripped = out_name.split("__", 1)[-1]
        matched_col = None
        for feat in sorted_features:
            if stripped == feat or stripped.startswith(f"{feat}_"):
                matched_col = feat
                break
        if matched_col is not None:
            aggregated[matched_col] += float(val)

    total = sum(aggregated.values())
    if total <= 0:
        return []

    items = [
        {
            "feature": col,
            "importance": round(val / total, 4),
            "importance_pct": round((val / total) * 100.0, 2),
        }
        for col, val in aggregated.items()
        if val > 0
    ]
    items.sort(key=lambda x: x["importance"], reverse=True)
    return items[:15]


def _finite_float(val: Any, default: Optional[float] = 0.0) -> Optional[float]:
    sanitized = sanitize_json_value(val)
    if sanitized is None:
        return default
    return round(float(sanitized), 4)


def _regression_metrics(y_true: np.ndarray, y_pred: np.ndarray) -> Dict[str, Optional[float]]:
    from sklearn.metrics import mean_absolute_error, r2_score, root_mean_squared_error

    return {
        "mae": _finite_float(mean_absolute_error(y_true, y_pred), default=None),
        "rmse": _finite_float(root_mean_squared_error(y_true, y_pred), default=None),
        "r2": _finite_float(r2_score(y_true, y_pred), default=None),
    }


def _classification_metrics(y_true: np.ndarray, y_pred: np.ndarray) -> Dict[str, float]:
    from sklearn.metrics import accuracy_score, f1_score, precision_score, recall_score

    return {
        "accuracy": round(float(accuracy_score(y_true, y_pred)), 4),
        "precision": round(float(precision_score(y_true, y_pred, average="weighted", zero_division=0)), 4),
        "recall": round(float(recall_score(y_true, y_pred, average="weighted", zero_division=0)), 4),
        "f1": round(float(f1_score(y_true, y_pred, average="weighted", zero_division=0)), 4),
    }


def _serialize_artifact(
    db: Session,
    user_id: uuid.UUID,
    model_run_id: uuid.UUID,
    model_name: str,
    pipeline: Pipeline,
    storage: StorageService,
) -> str:
    import joblib

    buf = io.BytesIO()
    joblib.dump(pipeline, buf)
    raw = buf.getvalue()
    key = storage.save_bytes(user_id, "joblib", raw, category="models")
    db.add(
        ModelArtifact(
            model_run_id=model_run_id,
            model_name=model_name,
            storage_key=key,
            serializer="joblib",
            size_bytes=len(raw),
        )
    )
    return key


def _execute_training(
    db: Session,
    run: ModelRun,
    dataset: Dataset,
    df: pd.DataFrame,
    config: Dict[str, Any],
    storage: StorageService,
) -> None:
    from sklearn.cluster import KMeans
    from sklearn.dummy import DummyClassifier, DummyRegressor
    from sklearn.ensemble import (
        GradientBoostingClassifier,
        GradientBoostingRegressor,
        RandomForestClassifier,
        RandomForestRegressor,
    )
    from sklearn.linear_model import LinearRegression, LogisticRegression
    from sklearn.metrics import confusion_matrix, silhouette_score
    from sklearn.model_selection import KFold, StratifiedKFold, cross_validate, train_test_split
    from sklearn.pipeline import Pipeline
    from sklearn.utils.class_weight import compute_sample_weight

    task_type = run.task_type
    target_col = run.target_column
    feature_cols = run.feature_columns_json
    test_size = float(config["test_size"])
    cv_folds = int(config["cv_folds"])
    seed = int(config["random_seed"])
    selection_metric = run.selection_metric

    max_ml_rows = get_settings().MAX_ML_ROWS
    if len(df) > max_ml_rows:
        df = df.sample(n=max_ml_rows, random_state=seed).reset_index(drop=True)

    # Convert categorical/boolean feature columns cleanly so OneHotEncoder sees strings
    X_full = df[feature_cols].copy()
    for col in X_full.columns:
        if not pd.api.types.is_numeric_dtype(X_full[col]):
            X_full[col] = X_full[col].where(X_full[col].isna(), X_full[col].astype(str))

    if task_type == "clustering":
        preprocessor, num_cols_c, cat_cols_c = _build_preprocessor(X_full)
        feature_types_map = {
            c: ("numeric" if c in num_cols_c else "categorical") for c in feature_cols
        }
        run.split_config_json = {**run.split_config_json, "feature_types": feature_types_map}
        requested_k = config.get("n_clusters")
        candidate_ks = [requested_k] if requested_k else [k for k in (2, 3, 4, 5) if k < len(X_full)]
        if not candidate_ks:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Insufficient rows for clustering.",
            )

        best_k = candidate_ks[0]
        best_sil = -1.0
        best_pipe: Optional[Pipeline] = None

        X_transformed = preprocessor.fit_transform(X_full)
        num_features = [c for c in feature_cols if pd.api.types.is_numeric_dtype(X_full[c])][:5]
        numeric_slice = X_full[num_features] if num_features else None
        n_samples = len(X_full)
        results_rows: List[Dict[str, Any]] = []

        for k in candidate_ks:
            t0 = time.perf_counter()
            km = KMeans(n_clusters=k, n_init=10, random_state=seed)
            labels = km.fit_predict(X_transformed)
            train_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            sil = round(float(silhouette_score(X_transformed, labels)), 4) if len(set(labels)) > 1 else 0.0

            counts = np.bincount(labels, minlength=k)
            mean_df = (
                numeric_slice.groupby(labels).mean(numeric_only=True)
                if numeric_slice is not None
                else None
            )
            segments = []
            for cid in range(k):
                cnt = int(counts[cid])
                if cnt == 0:
                    continue
                means = {}
                if mean_df is not None and cid in mean_df.index:
                    row_means = mean_df.loc[cid]
                    means = {
                        nf: round(float(row_means[nf]), 3)
                        for nf in num_features
                        if pd.notna(row_means[nf])
                    }
                segments.append(
                    {
                        "cluster_id": cid,
                        "size": cnt,
                        "share_pct": round((cnt / n_samples) * 100.0, 2),
                        "feature_means": means,
                        "summary": f"Cluster {cid}: {cnt} records ({(cnt / n_samples) * 100:.1f}%)"
                        + (
                            " — avg " + ", ".join(f"{k_name}={v}" for k_name, v in list(means.items())[:3])
                            if means
                            else ""
                        ),
                    }
                )

            pipe = Pipeline([("prep", preprocessor), ("model", km)])
            if sil > best_sil:
                best_sil = sil
                best_k = k
                best_pipe = pipe

            results_rows.append(
                {
                    "model_name": f"K-Means (k={k})",
                    "k": k,
                    "sil": sil,
                    "inertia": round(float(km.inertia_), 2),
                    "segments": segments,
                    "train_ms": train_ms,
                }
            )

        best_model_label = f"K-Means (k={best_k})"
        for row in results_rows:
            is_best = row["model_name"] == best_model_label
            db.add(
                ModelMetric(
                    model_run_id=run.id,
                    model_name=row["model_name"],
                    is_baseline=False,
                    parameters_json={"n_clusters": row["k"], "random_state": seed},
                    train_metrics_json={"silhouette": row["sil"], "inertia": row["inertia"]},
                    test_metrics_json={"silhouette": row["sil"], "inertia": row["inertia"]},
                    cv_metrics_json=None,
                    cluster_summary_json={"segments": row["segments"]},
                    training_time_ms=row["train_ms"],
                    prediction_time_ms=0.0,
                    limitations_text=MODEL_LIMITATIONS["K-Means"],
                    is_best=is_best,
                )
            )
        artifact_keys: List[str] = []
        if best_pipe is not None:
            artifact_keys.append(
                _serialize_artifact(db, run.user_id, run.id, best_model_label, best_pipe, storage)
            )
        run.best_model_name = best_model_label
        run.status = "completed"
        try:
            db.commit()
        except Exception:
            db.rollback()
            for key in artifact_keys:
                storage.delete_file(key)
            raise
        return

    # Supervised tasks (Regression / Classification)
    assert target_col is not None
    valid_mask = df[target_col].notna()
    X_full = X_full.loc[valid_mask].reset_index(drop=True)
    y_raw = df.loc[valid_mask, target_col].reset_index(drop=True)

    if len(X_full) < 15:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="At least 15 non-null target observations are required to train and evaluate models.",
        )

    if task_type == "regression":
        y_num = pd.to_numeric(y_raw, errors="coerce")
        keep = y_num.notna()
        X_full = X_full.loc[keep].reset_index(drop=True)
        y = y_num.loc[keep].to_numpy(dtype=float)
        if len(y) < 15 or np.std(y) == 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Regression target must be numeric with non-zero variance and at least 15 valid rows.",
            )

        X_train, X_test, y_train, y_test = train_test_split(
            X_full, y, test_size=test_size, random_state=seed
        )

        candidates = [
            ("Baseline (Mean Predictor)", True, DummyRegressor(strategy="mean"), {"strategy": "mean"}),
            ("Linear Regression", False, LinearRegression(), {}),
            (
                "Random Forest Regressor",
                False,
                RandomForestRegressor(n_estimators=100, max_depth=12, random_state=seed, n_jobs=1),
                {"n_estimators": 100, "max_depth": 12, "random_state": seed},
            ),
            (
                "Gradient Boosting Regressor",
                False,
                GradientBoostingRegressor(n_estimators=100, random_state=seed),
                {"n_estimators": 100, "random_state": seed},
            ),
        ]
        higher_is_better = selection_metric == "r2"
        cv_splitter = KFold(n_splits=min(cv_folds, max(2, len(X_train) // 3)), shuffle=True, random_state=seed)
        cv_scoring = {"r2": "r2", "mae": "neg_mean_absolute_error", "rmse": "neg_root_mean_squared_error"}

    else:
        y_str = y_raw.astype(str)
        vc = y_str.value_counts()
        if len(vc) < 2:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Classification target must contain at least 2 distinct classes.",
            )
        if len(vc) > 25:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Classification target has {len(vc)} classes (>25). Consider regression or grouping rare labels.",
            )

        can_stratify = int(vc.min()) >= 2 and int(len(X_full) * test_size) >= len(vc)
        X_train, X_test, y_train, y_test = train_test_split(
            X_full,
            y_str.to_numpy(),
            test_size=test_size,
            random_state=seed,
            stratify=y_str.to_numpy() if can_stratify else None,
        )

        candidates = [
            ("Baseline (Majority Class)", True, DummyClassifier(strategy="most_frequent"), {"strategy": "most_frequent"}),
            (
                "Logistic Regression",
                False,
                LogisticRegression(max_iter=1000, class_weight="balanced", random_state=seed),
                {"max_iter": 1000, "class_weight": "balanced", "random_state": seed},
            ),
            (
                "Random Forest Classifier",
                False,
                RandomForestClassifier(
                    n_estimators=100, max_depth=12, class_weight="balanced_subsample", random_state=seed, n_jobs=1
                ),
                {"n_estimators": 100, "max_depth": 12, "class_weight": "balanced_subsample", "random_state": seed},
            ),
            (
                "Gradient Boosting Classifier",
                False,
                GradientBoostingClassifier(n_estimators=100, random_state=seed),
                {"n_estimators": 100, "random_state": seed},
            ),
        ]
        higher_is_better = True
        min_train_class = int(pd.Series(y_train).value_counts().min())
        n_splits = min(cv_folds, min_train_class) if min_train_class >= 2 else 0
        cv_splitter = StratifiedKFold(n_splits=n_splits, shuffle=True, random_state=seed) if n_splits >= 2 else None
        cv_scoring = {
            "accuracy": "accuracy",
            "f1": "f1_weighted",
            "precision": "precision_weighted",
            "recall": "recall_weighted",
        }

    num_cols, cat_cols = _split_feature_types(X_train)
    feature_types_map = {
        c: ("numeric" if c in num_cols else "categorical") for c in feature_cols
    }
    trained_records: List[Dict[str, Any]] = []
    for name, is_baseline, estimator, params in candidates:
        prep = _build_preprocessor_from_types(num_cols, cat_cols)
        pipe = Pipeline(steps=[("prep", prep), ("model", estimator)])

        t0 = time.perf_counter()
        if task_type == "classification" and name == "Gradient Boosting Classifier":
            cls_counts = pd.Series(y_train).value_counts()
            imbalance_ratio = float(cls_counts.max() / max(int(cls_counts.min()), 1))
            if imbalance_ratio >= 1.5:
                sw = compute_sample_weight("balanced", y_train)
                pipe.fit(X_train, y_train, model__sample_weight=sw)
            else:
                pipe.fit(X_train, y_train)
        else:
            pipe.fit(X_train, y_train)
        train_ms = round((time.perf_counter() - t0) * 1000.0, 2)

        t1 = time.perf_counter()
        y_test_pred = pipe.predict(X_test)
        pred_ms = round((time.perf_counter() - t1) * 1000.0, 2)
        y_train_pred = pipe.predict(X_train)

        if task_type == "regression":
            train_m = _regression_metrics(y_train, y_train_pred)
            test_m = _regression_metrics(y_test, y_test_pred)
            cm_json = None
            gap = train_m["r2"] - test_m["r2"]
        else:
            train_m = _classification_metrics(y_train, y_train_pred)
            test_m = _classification_metrics(y_test, y_test_pred)
            labels = sorted(list({str(v) for v in np.concatenate([y_train, y_test])}))
            cm = confusion_matrix(y_test, y_test_pred, labels=labels)
            cm_json = {"labels": labels, "matrix": cm.tolist()}
            gap = train_m["f1"] - test_m["f1"]

        cv_m = None
        if cv_splitter is not None:
            try:
                cv_out = cross_validate(pipe, X_train, y_train, cv=cv_splitter, scoring=cv_scoring, n_jobs=1)
                if task_type == "regression":
                    cv_m = {
                        "r2": _finite_float(np.mean(cv_out["test_r2"]), default=None),
                        "mae": _finite_float(-np.mean(cv_out["test_mae"]), default=None),
                        "rmse": _finite_float(-np.mean(cv_out["test_rmse"]), default=None),
                    }
                else:
                    cv_m = {
                        "accuracy": _finite_float(np.mean(cv_out["test_accuracy"]), default=None),
                        "f1": _finite_float(np.mean(cv_out["test_f1"]), default=None),
                        "precision": _finite_float(np.mean(cv_out["test_precision"]), default=None),
                        "recall": _finite_float(np.mean(cv_out["test_recall"]), default=None),
                    }
            except Exception as exc:
                logger.warning("Cross-validation skipped for %s (%s)", name, type(exc).__name__)
                cv_m = None

        overfit_warn = None
        if not is_baseline and gap > 0.15:
            overfit_warn = (
                f"Potential overfitting detected: training score exceeds held-out test score by {gap:.2f}."
            )

        feat_imp = [] if is_baseline else _extract_feature_importance(pipe, feature_cols)

        trained_records.append(
            {
                "model_name": name,
                "is_baseline": is_baseline,
                "parameters": params,
                "train_metrics": train_m,
                "test_metrics": test_m,
                "cv_metrics": cv_m,
                "confusion_matrix": cm_json,
                "feature_importance": feat_imp,
                "training_time_ms": train_ms,
                "prediction_time_ms": pred_ms,
                "limitations": MODEL_LIMITATIONS.get(name, ""),
                "overfitting_warning": overfit_warn,
                "pipeline": pipe,
            }
        )

    # Select best model using CV mean score when available (keeping test split as final unbiased holdout)
    def _selection_score(rec: Dict[str, Any]) -> float:
        cv_m = rec.get("cv_metrics") or {}
        if selection_metric in cv_m and cv_m[selection_metric] is not None:
            val = float(cv_m[selection_metric])
        else:
            val = float(rec["test_metrics"][selection_metric])
        return val if higher_is_better else -val

    best_record = max(trained_records, key=_selection_score)

    warnings_list = list(run.split_config_json.get("warnings") or [])
    if len(X_full) < 50:
        warnings_list.append(
            f"Small dataset ({len(X_full)} rows): cross-validation and held-out scores may have high variance."
        )
    updated_split_cfg = {**run.split_config_json, "feature_types": feature_types_map}
    if warnings_list:
        updated_split_cfg["warnings"] = warnings_list
    run.split_config_json = updated_split_cfg

    for rec in trained_records:
        is_best = rec["model_name"] == best_record["model_name"]
        db.add(
            ModelMetric(
                model_run_id=run.id,
                model_name=rec["model_name"],
                is_baseline=rec["is_baseline"],
                parameters_json=sanitize_json_value(rec["parameters"]),
                train_metrics_json=sanitize_json_value(rec["train_metrics"]),
                test_metrics_json=sanitize_json_value(rec["test_metrics"]),
                cv_metrics_json=sanitize_json_value(rec["cv_metrics"]),
                confusion_matrix_json=sanitize_json_value(rec["confusion_matrix"]),
                feature_importance_json=sanitize_json_value(rec["feature_importance"]),
                training_time_ms=rec["training_time_ms"],
                prediction_time_ms=rec["prediction_time_ms"],
                limitations_text=rec["limitations"],
                overfitting_warning=rec["overfitting_warning"],
                is_best=is_best,
            )
        )

    artifact_key = _serialize_artifact(
        db, run.user_id, run.id, best_record["model_name"], best_record["pipeline"], storage
    )
    run.best_model_name = best_record["model_name"]
    run.status = "completed"
    try:
        db.commit()
    except Exception:
        db.rollback()
        storage.delete_file(artifact_key)
        raise


def create_and_prepare_model_run(
    db: Session,
    user: User,
    dataset: Dataset,
    task_type: str,
    target_column: Optional[str],
    feature_columns: Optional[List[str]],
    selection_metric: Optional[str],
    test_size: float,
    cv_folds: int,
    random_seed: int,
    n_clusters: Optional[int],
    version_id: Optional[uuid.UUID] = None,
) -> Tuple[ModelRun, pd.DataFrame, Dict[str, Any]]:
    version = resolve_dataset_version(db, dataset, version_id=version_id)
    df = load_dataset_dataframe(dataset, version=version)

    if task_type in {"regression", "classification"}:
        if not target_column or target_column not in df.columns:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="A valid target_column is required for supervised learning.",
            )

    if feature_columns:
        missing = [c for c in feature_columns if c not in df.columns]
        if missing:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Unknown feature column(s): {', '.join(missing)}",
            )
        chosen_features = [c for c in feature_columns if c != target_column]
    else:
        suggestion = _suggest_ml_from_df(df, dataset.id, version.id)
        chosen_features = [c for c in suggestion["usable_features"] if c != target_column]

    if not chosen_features or (task_type == "clustering" and len(chosen_features) < 2):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Insufficient usable feature columns for the selected ML task.",
        )

    if selection_metric is None:
        if task_type == "regression":
            chosen_metric = "r2"
        elif task_type == "classification":
            chosen_metric = "f1"
        else:
            chosen_metric = "silhouette"
    else:
        valid_by_task = {
            "regression": {"r2", "rmse", "mae"},
            "classification": {"f1", "accuracy", "precision", "recall"},
            "clustering": {"silhouette"},
        }
        if selection_metric not in valid_by_task[task_type]:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Metric '{selection_metric}' is invalid for '{task_type}'.",
            )
        chosen_metric = selection_metric

    split_config = {
        "test_size": test_size,
        "cv_folds": cv_folds,
        "random_seed": random_seed,
        "n_clusters": n_clusters,
    }

    run = ModelRun(
        user_id=user.id,
        dataset_id=dataset.id,
        version_id=version.id,
        task_type=task_type,
        target_column=target_column if task_type != "clustering" else None,
        feature_columns_json=chosen_features,
        split_config_json=split_config,
        selection_metric=chosen_metric,
        status="running",
    )
    db.add(run)
    db.commit()
    db.refresh(run)
    return run, df, split_config


def run_training_sync(
    db: Session,
    run: ModelRun,
    dataset: Dataset,
    df: pd.DataFrame,
    split_config: Dict[str, Any],
    storage: Optional[StorageService] = None,
) -> ModelRun:
    storage_svc = storage or StorageService()
    try:
        _execute_training(db, run, dataset, df, split_config, storage_svc)
    except HTTPException as exc:
        db.rollback()
        run.status = "failed"
        run.error_message = str(exc.detail)
        db.commit()
        raise
    except Exception as exc:
        db.rollback()
        run.status = "failed"
        run.error_message = str(exc)
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Model training failed: {exc}",
        ) from exc
    db.refresh(run)
    return run


def run_training_background(run_id: uuid.UUID, dataset_id: uuid.UUID, split_config: Dict[str, Any]) -> None:
    """Execute model training in a background task with its own DB session."""
    session_factory = get_session_factory()
    db = session_factory()
    try:
        run = db.get(ModelRun, run_id)
        dataset = db.get(Dataset, dataset_id)
        if run is None or dataset is None:
            return
        version = resolve_dataset_version(db, dataset, version_id=run.version_id)
        df = load_dataset_dataframe(dataset, version=version)
        _execute_training(db, run, dataset, df, split_config, StorageService())
    except Exception as exc:
        db.rollback()
        run = db.get(ModelRun, run_id)
        if run is not None:
            run.status = "failed"
            run.error_message = str(exc)
            db.commit()
    finally:
        db.close()


def predict_from_model_run(
    db: Session,
    run: ModelRun,
    records: List[Dict[str, Any]],
    storage: Optional[StorageService] = None,
) -> Dict[str, Any]:
    """Load the persisted pipeline artifact for an owned ModelRun and predict on new records."""
    if run.status != "completed":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Model run is not ready for predictions (status: {run.status}).",
        )

    artifact = (
        db.query(ModelArtifact)
        .filter(ModelArtifact.model_run_id == run.id)
        .order_by(ModelArtifact.created_at.desc())
        .first()
    )
    if artifact is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Saved model artifact not found for this run.",
        )

    feature_cols = list(run.feature_columns_json or [])
    if not feature_cols:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Model run has no recorded feature schema.",
        )

    # Validate each record contains recognized features and no unexpected/unknown columns
    feature_set = set(feature_cols)
    for idx, rec in enumerate(records):
        unknown_keys = [str(k) for k in rec.keys() if k not in feature_set]
        if unknown_keys:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"Record {idx} contains unexpected column(s): {', '.join(unknown_keys)}. "
                    f"Expected features: {', '.join(feature_cols)}."
                ),
            )
        if not any(k in feature_set for k in rec.keys()):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"Record {idx} contains no recognized feature columns. "
                    f"Expected features: {', '.join(feature_cols)}."
                ),
            )

    storage_svc = storage or StorageService()
    try:
        import joblib

        raw_bytes = storage_svc.read_bytes(artifact.storage_key)
        pipeline: Pipeline = joblib.load(io.BytesIO(raw_bytes))
    except Exception as exc:
        logger.exception("Failed loading model artifact %s", artifact.id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Saved model artifact could not be loaded.",
        ) from exc

    # Align input DataFrame to exact training feature columns and validate numeric feature values
    prep: ColumnTransformer = pipeline.named_steps["prep"]
    num_transformer_cols: set[str] = set()
    cat_transformer_cols: set[str] = set()
    for t_name, _, t_cols in prep.transformers_:
        if t_name == "num":
            num_transformer_cols.update(t_cols)
        elif t_name == "cat":
            cat_transformer_cols.update(t_cols)

    for idx, rec in enumerate(records):
        for col in num_transformer_cols:
            if col in rec and rec[col] is not None and rec[col] != "":
                if isinstance(rec[col], bool):
                    continue
                try:
                    num_val = float(rec[col])
                    if not np.isfinite(num_val):
                        raise ValueError("non-finite")
                except (TypeError, ValueError) as exc:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=f"Record {idx} field '{col}' requires a finite numeric value, got '{rec[col]}'.",
                    ) from exc

    input_df = pd.DataFrame([{col: rec.get(col, np.nan) for col in feature_cols} for rec in records])
    for col in num_transformer_cols:
        if col in input_df.columns:
            input_df[col] = pd.to_numeric(input_df[col], errors="coerce")
    for col in cat_transformer_cols:
        if col in input_df.columns:
            input_df[col] = input_df[col].where(input_df[col].isna(), input_df[col].astype(str))

    raw_preds = pipeline.predict(input_df)
    predictions: List[Any] = []
    for val in raw_preds:
        if isinstance(val, (np.floating, float)):
            predictions.append(_finite_float(val))
        elif isinstance(val, (np.integer, int)):
            predictions.append(int(val))
        else:
            predictions.append(str(val))

    probabilities: Optional[List[Dict[str, float]]] = None
    if run.task_type == "classification" and hasattr(pipeline, "predict_proba"):
        try:
            probs = pipeline.predict_proba(input_df)
            classes = [str(c) for c in pipeline.classes_]
            probabilities = [
                {cls: round(float(p), 4) for cls, p in zip(classes, row)}
                for row in probs
            ]
        except Exception:
            probabilities = None

    return {
        "model_run_id": run.id,
        "model_name": artifact.model_name,
        "task_type": run.task_type,
        "feature_columns": feature_cols,
        "predictions": predictions,
        "probabilities": probabilities,
    }
