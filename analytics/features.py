from __future__ import annotations

from datetime import datetime

from typing import Any


def bar_duration_hours(event: Any) -> float:
    start = datetime.strptime(event.bar_start_time, "%H:%M")
    end = datetime.strptime(event.bar_end_time, "%H:%M")
    if end <= start:
        end = end.replace(day=2)
    return (end - start).total_seconds() / 3600


def weather_features(weather: Any) -> dict:
    fields = {
        "event_start_temperature": None,
        "event_avg_temperature": None,
        "event_max_temperature": None,
        "event_min_temperature": None,
        "event_apparent_temperature": None,
        "event_precipitation_total": None,
        "event_precipitation_probability_max": None,
        "event_avg_humidity": None,
        "event_avg_cloud_cover": None,
        "event_avg_wind_speed": None,
        "event_max_wind_gust": None,
        "nice_day_score": None,
        "hot_day_flag": 0,
        "cold_day_flag": 0,
        "rainy_event_flag": 0,
        "snowy_event_flag": 0,
        "outdoor_weather_risk_flag": 0,
    }
    if weather is None:
        return fields
    for field in fields:
        value = getattr(weather, field)
        fields[field] = int(value) if isinstance(value, bool) else value
    return fields


def single_event_features(event: Any, weather: Any = None) -> dict:
    return {
        "estimated_guests": event.estimated_guests,
        "day_of_week": event.event_date.weekday(),
        "month": event.event_date.month,
        "bar_duration_hours": bar_duration_hours(event),
        "event_type": event.event_type,
        "indoor_outdoor": event.indoor_outdoor,
        "open_bar_type": event.open_bar_type,
        **weather_features(weather),
    }
