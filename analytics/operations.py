"""Event planning and menu economics for the offline portfolio edition."""
from __future__ import annotations

import json
from datetime import date
from math import ceil
from pathlib import Path
from statistics import median, mean, pstdev
from types import SimpleNamespace

from .model_selection import compare_and_predict, _weighted_history_rate

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "season.json"


def load_season():
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def event_plan(history, plan):
    day = date.fromisoformat(plan["date"])
    event = SimpleNamespace(event_date=day, event_type=plan["type"],
                            estimated_guests=plan["guests"], bar_start_time="16:00",
                            bar_end_time="22:00", indoor_outdoor="indoor", open_bar_type="cash_bar")
    rows = []
    for record in sorted(history, key=lambda row: row["date"]):
        when = date.fromisoformat(record["date"])
        if when >= day:
            continue
        rows.append(dict(event_date=when, event_type=record["type"], guests=record["guests"],
                         estimated_guests=record["guests"], gross=record["gross"], month=when.month,
                         day_of_week=when.weekday(), bar_duration_hours=6.0))
    if not rows or event.estimated_guests <= 0 or any(r["guests"] <= 0 for r in rows):
        raise ValueError("A positive guest count and earlier events with positive attendance are required.")
    result = compare_and_predict(rows, event, "gross")
    baseline = event.estimated_guests * _weighted_history_rate(rows, event.event_type, "gross")
    expected = baseline if result.prediction is None else result.prediction
    comparable = [r for r in rows if r["event_type"] == event.event_type] or rows
    rates = [r["gross"] / r["guests"] for r in comparable]
    spread = 0.25
    if len(rates) >= 3 and mean(rates) > 0:
        spread = max(0.12, min(0.35, pstdev(rates) / mean(rates)))
    return dict(expected=expected, low=expected*(1-spread), high=expected*(1+spread),
                model=result.model_name, holdouts=result.holdout_count, events=len(rows))


def purchasing(inventory, guests):
    rows = []
    for item in inventory:
        use = item["units_per_guest"] * guests
        target = use * 1.15
        cases = None
        if item["on_hand"] is not None:
            cases = ceil(round(max(0, target-item["on_hand"]) / item["pack"], 10))
        rows.append(dict(**item, use=use, target=target, cases=cases))
    return rows


def margin_review(menu):
    rows = []
    for item in menu:
        gross = item["units"] * item["price"]
        net = gross - item["discount"]
        cost = None if item["unit_cost"] is None else item["units"] * item["unit_cost"]
        rows.append(dict(**item, gross=gross, net=net, cost=cost,
                         adjusted=(gross-cost)/gross if cost is not None and gross else None,
                         realized=(net-cost)/net if cost is not None and net else None))
    categories = {}
    for category in dict.fromkeys(r["category"] for r in rows):
        group = [r for r in rows if r["category"] == category]
        known = [r for r in group if r["cost"] is not None]
        gross = sum(r["gross"] for r in known)
        net = sum(r["net"] for r in known)
        cost = sum(r["cost"] for r in known)
        ref = (gross-cost)/gross if gross else None
        demand = median(r["units"] for r in group)
        categories[category] = dict(adjusted=ref, realized=(net-cost)/net if net else None,
                                    demand=demand, net=net, cost=cost)
        for r in group:
            r["action"] = "Verify cost"
            if r["adjusted"] is not None and ref is not None:
                high_volume = r["units"] >= demand
                if r["adjusted"] >= ref:
                    r["action"] = "Keep / feature" if high_volume else "Test promotion"
                else:
                    r["action"] = "Review price" if high_volume else "Review listing"
    return rows, categories
