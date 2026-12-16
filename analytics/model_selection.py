from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import HistGradientBoostingRegressor, RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.linear_model import ElasticNet, Lasso, Ridge
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler
import warnings

from .features import single_event_features

BASE_NUMERIC_FEATURES = [
    "estimated_guests",
    "day_of_week",
    "month",
    "bar_duration_hours",
]
WEATHER_NUMERIC_FEATURES = [
    "event_start_temperature",
    "event_avg_temperature",
    "event_max_temperature",
    "event_min_temperature",
    "event_apparent_temperature",
    "event_precipitation_total",
    "event_precipitation_probability_max",
    "event_avg_humidity",
    "event_avg_cloud_cover",
    "event_avg_wind_speed",
    "event_max_wind_gust",
    "nice_day_score",
    "hot_day_flag",
    "cold_day_flag",
    "rainy_event_flag",
    "snowy_event_flag",
    "outdoor_weather_risk_flag",
]
NUMERIC_FEATURES = BASE_NUMERIC_FEATURES + WEATHER_NUMERIC_FEATURES
CATEGORICAL_FEATURES = ["event_type", "indoor_outdoor", "open_bar_type"]
WEIGHTED_BASELINE_MODEL_NAME = "weighted_history_per_guest"
MIN_MODEL_SELECTION_HOLDOUTS = 5


@dataclass
class ModelResult:
    model_name: str
    prediction: float | None
    baseline_mae: float | None
    selected_mae: float | None
    materially_better: bool
    typical_weather_prediction: float | None = None
    weather_impact_pct: float | None = None
    holdout_count: int = 0
    numeric_features: tuple[str, ...] = ()
    weather_features_used: bool = False
    challenger_model_name: str | None = None
    challenger_mae: float | None = None
    selection_eligible: bool = False
    minimum_selection_holdouts: int = MIN_MODEL_SELECTION_HOLDOUTS
    selection_reason: str = ""


def _metrics(actual: np.ndarray, predicted: np.ndarray) -> dict[str, float]:
    nonzero = np.abs(actual) > 1e-9
    mape = float(np.mean(np.abs((actual[nonzero] - predicted[nonzero]) / actual[nonzero])) * 100) if nonzero.any() else 0
    denominator = np.abs(actual) + np.abs(predicted)
    smape_mask = denominator > 1e-9
    smape = (
        float(np.mean(2 * np.abs(actual[smape_mask] - predicted[smape_mask]) / denominator[smape_mask]) * 100)
        if smape_mask.any()
        else 0
    )
    return {
        "mae": float(mean_absolute_error(actual, predicted)),
        "rmse": float(math.sqrt(mean_squared_error(actual, predicted))),
        "mape": mape,
        "smape": smape,
        "r2": float(r2_score(actual, predicted)) if len(actual) >= 2 else 0,
    }


def _pipeline(model: Any, numeric_features: list[str] | None = None) -> Pipeline:
    numeric_features = numeric_features or NUMERIC_FEATURES
    numeric = Pipeline(
        [
            ("impute", SimpleImputer(strategy="median", keep_empty_features=True)),
            ("scale", StandardScaler()),
        ]
    )
    categorical = Pipeline(
        [
            ("impute", SimpleImputer(strategy="most_frequent")),
            ("onehot", OneHotEncoder(handle_unknown="ignore", sparse_output=False)),
        ]
    )
    preprocess = ColumnTransformer(
        [("numeric", numeric, numeric_features), ("categorical", categorical, CATEGORICAL_FEATURES)]
    )
    return Pipeline([("preprocess", preprocess), ("model", model)])


def _weighted_history_rate(rows: list[dict[str, Any]], event_type: str, target: str) -> float:
    """Mirror the production baseline used by ``generate_forecast``."""

    same_type = [row for row in rows if row["event_type"] == event_type]
    recent = rows[-5:]

    def rate(selected: list[dict[str, Any]]) -> float:
        guests = sum(float(row["guests"]) for row in selected)
        return sum(float(row[target]) for row in selected) / guests if guests else 0.0

    overall_rate = rate(rows)
    recent_rate = rate(recent)
    if same_type:
        return 0.55 * rate(same_type) + 0.25 * recent_rate + 0.20 * overall_rate
    return 0.65 * recent_rate + 0.35 * overall_rate


def _active_numeric_features(frame: pd.DataFrame, min_events: int, weather: Any) -> list[str]:
    """Use weather only when enough genuinely pre-event snapshots support it."""

    if weather is None:
        return list(BASE_NUMERIC_FEATURES)
    if "pre_event_weather_available" in frame:
        available = frame["pre_event_weather_available"].fillna(False).astype(bool)
    else:
        available = frame.get("event_avg_temperature", pd.Series(index=frame.index, dtype=float)).notna()
    weather_frame = frame.loc[available]
    if len(weather_frame) < min_events:
        return list(BASE_NUMERIC_FEATURES)
    usable_weather = [
        feature
        for feature in WEATHER_NUMERIC_FEATURES
        if feature in weather_frame
        and weather_frame[feature].notna().sum() >= min_events
        and weather_frame[feature].nunique(dropna=True) >= 2
    ]
    return list(BASE_NUMERIC_FEATURES) + usable_weather


def compare_and_predict(
    history: list[dict[str, Any]],
    event: Any,
    target: str,
    min_events: int = 5,
    weather: Any = None,
    *,
    min_selection_holdouts: int = MIN_MODEL_SELECTION_HOLDOUTS,
) -> ModelResult:
    minimum_selection_holdouts = max(1, int(min_selection_holdouts))
    if len(history) < min_events:
        return ModelResult(
            model_name=WEIGHTED_BASELINE_MODEL_NAME,
            prediction=None,
            baseline_mae=None,
            selected_mae=None,
            materially_better=False,
            minimum_selection_holdouts=minimum_selection_holdouts,
            selection_reason=(
                f"Weighted history retained: {len(history)} completed event(s) are available; "
                f"at least {min_events} are required to begin time-aware ML validation."
            ),
        )

    rows = []
    for row in history:
        rows.append(
            {
                **row,
                "bar_duration_hours": row.get("bar_duration_hours", 7.0),
                "indoor_outdoor": row.get("indoor_outdoor", "indoor"),
                "open_bar_type": row.get("open_bar_type", "cash_bar"),
            }
        )
    frame = pd.DataFrame(rows).sort_values("event_date", kind="stable")
    numeric_features = _active_numeric_features(frame, min_events, weather)
    model_features = numeric_features + CATEGORICAL_FEATURES
    weather_features_used = any(feature in WEATHER_NUMERIC_FEATURES for feature in numeric_features)
    minimum_training_events = max(3, min_events - 1)
    # Events on a holdout's date cannot be treated as already completed history.
    holdout_positions = [
        position
        for position in range(minimum_training_events, len(frame))
        if (frame["event_date"] < frame.iloc[position]["event_date"]).sum() >= minimum_training_events
    ]
    if not holdout_positions:
        return ModelResult(
            model_name=WEIGHTED_BASELINE_MODEL_NAME,
            prediction=None,
            baseline_mae=None,
            selected_mae=None,
            materially_better=False,
            numeric_features=tuple(numeric_features),
            weather_features_used=weather_features_used,
            minimum_selection_holdouts=minimum_selection_holdouts,
            selection_reason="Weighted history retained: no future-event holdout is available for ML validation.",
        )

    actual_values = []
    baseline_predictions = []
    for holdout_position in holdout_positions:
        test = frame.iloc[holdout_position]
        train_rows = frame.loc[frame["event_date"] < test["event_date"]].to_dict(orient="records")
        baseline_rate = _weighted_history_rate(train_rows, str(test["event_type"]), target)
        actual_values.append(float(test[target]))
        baseline_predictions.append(float(test["estimated_guests"]) * baseline_rate)
    actual = np.asarray(actual_values)
    baseline_values = _metrics(actual, np.asarray(baseline_predictions))
    candidate_factories = {
        "ridge": lambda: Ridge(alpha=1.0),
    }
    if len(frame) >= 7:
        candidate_factories.update(
            {
                "lasso": lambda: Lasso(alpha=0.1, max_iter=100000),
                "elastic_net": lambda: ElasticNet(alpha=0.05, l1_ratio=0.3, max_iter=100000),
            }
        )
    if len(frame) >= 9:
        candidate_factories["random_forest"] = lambda: RandomForestRegressor(
            n_estimators=250,
            min_samples_leaf=2,
            random_state=42,
        )
    if len(frame) >= 10:
        candidate_factories["hist_gradient_boosting"] = lambda: HistGradientBoostingRegressor(
            max_iter=200,
            l2_regularization=1.0,
            random_state=42,
        )

    best_candidate_name: str | None = None
    best_candidate_mae = math.inf

    for name, factory in candidate_factories.items():
        try:
            predictions = []
            for holdout_position in holdout_positions:
                test = frame.iloc[[holdout_position]]
                train = frame.loc[frame["event_date"] < test.iloc[0]["event_date"]]
                # Feature eligibility must be learned within the training fold,
                # never from the availability or variation of future holdouts.
                test_has_weather = bool(test.iloc[0].get("pre_event_weather_available", False))
                fold_numeric_features = _active_numeric_features(
                    train, min_events, weather if test_has_weather else None
                )
                fold_model_features = fold_numeric_features + CATEGORICAL_FEATURES
                pipeline = _pipeline(factory(), fold_numeric_features)
                pipeline.fit(
                    train[fold_model_features],
                    train[target].astype(float).to_numpy(),
                )
                predictions.append(
                    max(
                        0.0,
                        float(pipeline.predict(test[fold_model_features])[0]),
                    )
                )
            values = _metrics(actual, np.asarray(predictions))
            if values["mae"] < best_candidate_mae:
                best_candidate_name = name
                best_candidate_mae = values["mae"]
        except (TypeError, ValueError, FloatingPointError) as exc:
            warnings.warn(f"{name} could not be scored: {exc}", RuntimeWarning)

    selection_eligible = len(holdout_positions) >= minimum_selection_holdouts
    challenger_materially_better = (
        best_candidate_name is not None
        and best_candidate_mae <= baseline_values["mae"] * 0.95
    )
    materially_better = selection_eligible and challenger_materially_better
    if not selection_eligible:
        challenger_summary = (
            f"{best_candidate_name} (MAE {best_candidate_mae:.2f})"
            if best_candidate_name is not None
            else "ML challengers"
        )
        selection_reason = (
            f"Weighted history retained: {challenger_summary} was evaluated but is provisional and not eligible "
            f"with {len(holdout_positions)} expanding-window holdout(s); at least "
            f"{minimum_selection_holdouts} are required for ML replacement."
        )
    elif not challenger_materially_better:
        challenger_summary = (
            f"{best_candidate_name} (MAE {best_candidate_mae:.2f})"
            if best_candidate_name is not None
            else "No ML challenger"
        )
        selection_reason = (
            f"Weighted history retained: {challenger_summary} did not improve on the weighted baseline "
            f"MAE of {baseline_values['mae']:.2f} by the required 5%."
        )
    else:
        selection_reason = (
            f"{best_candidate_name} selected after {len(holdout_positions)} expanding-window holdouts: "
            f"MAE {best_candidate_mae:.2f} versus weighted baseline MAE {baseline_values['mae']:.2f}."
        )

    if not materially_better:
        return ModelResult(
            model_name=WEIGHTED_BASELINE_MODEL_NAME,
            prediction=None,
            baseline_mae=baseline_values["mae"],
            selected_mae=baseline_values["mae"],
            materially_better=False,
            holdout_count=len(holdout_positions),
            numeric_features=tuple(numeric_features),
            weather_features_used=weather_features_used,
            challenger_model_name=best_candidate_name,
            challenger_mae=best_candidate_mae if best_candidate_name is not None else None,
            selection_eligible=selection_eligible,
            minimum_selection_holdouts=minimum_selection_holdouts,
            selection_reason=selection_reason,
        )

    full_x = frame[model_features]
    full_y = frame[target].astype(float).to_numpy()
    best_pipeline = _pipeline(candidate_factories[best_candidate_name](), numeric_features)
    best_pipeline.fit(full_x, full_y)
    event_frame = pd.DataFrame([single_event_features(event, weather)])
    prediction = max(0.0, float(best_pipeline.predict(event_frame[model_features])[0]))
    typical_weather_prediction = None
    weather_impact_pct = None
    if weather_features_used:
        typical_weather_frame = pd.DataFrame([single_event_features(event, None)])
        typical_weather_prediction = max(
            0.0,
            float(best_pipeline.predict(typical_weather_frame[model_features])[0]),
        )
        weather_impact_pct = (
            (prediction - typical_weather_prediction) / typical_weather_prediction * 100
            if typical_weather_prediction > 0
            else None
        )
    return ModelResult(
        model_name=best_candidate_name,
        prediction=prediction,
        baseline_mae=baseline_values["mae"],
        selected_mae=best_candidate_mae,
        materially_better=True,
        typical_weather_prediction=typical_weather_prediction,
        weather_impact_pct=weather_impact_pct,
        holdout_count=len(holdout_positions),
        numeric_features=tuple(numeric_features),
        weather_features_used=weather_features_used,
        challenger_model_name=best_candidate_name,
        challenger_mae=best_candidate_mae,
        selection_eligible=True,
        minimum_selection_holdouts=minimum_selection_holdouts,
        selection_reason=selection_reason,
    )
