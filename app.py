from pathlib import Path

import pandas as pd
import streamlit as st

from analytics.operations import event_plan, load_season, margin_review, purchasing

st.set_page_config(page_title="Bar operations | Owner desk", layout="wide")
st.title("Bar operations")
st.caption("Portfolio edition · Fictional operating data")
season = load_season()
report_dir = Path(__file__).resolve().parent / "reports"
plan_tab, menu_tab = st.tabs(["Event planning", "Year-end margins"])

with plan_tab:
    col1, col2 = st.columns(2)
    guests = col1.slider("Expected guests", 40, 300, season["plan"]["guests"], 5)
    kind = col2.selectbox("Event type", ["Reception", "Dinner", "Fundraiser"])
    plan = dict(season["plan"], guests=guests, type=kind)
    forecast = event_plan(season["history"], plan)
    low, expected, high = st.columns(3)
    for col, key, title in [(low,"low","Low scenario"),(expected,"expected","Expected gross sales"),
                            (high,"high","High scenario")]:
        col.metric(title, f"${forecast[key]:,.0f}")
    st.caption(f"{forecast['events']} earlier events · {forecast['holdouts']} chronological validation events · "
               f"Model: {forecast['model'].replace('_', ' ')} · Range is a planning scenario.")
    st.subheader("Purchase plan")
    st.write("Expected units include a per-guest demand assumption for each packaged drink. "
             "The order covers a 15% buffer and rounds up to full cases.")
    orders = purchasing(season["inventory"], guests)
    st.table(pd.DataFrame([{"Product":r["item"], "On hand":str(r["on_hand"]) if r["on_hand"] is not None else "Count first",
                            "Expected units":round(r["use"],1), "Units/case":r["pack"],
                            "Cases to order":str(r["cases"]) if r["cases"] is not None else "Pending"}
                           for r in orders]).set_index("Product"))
    st.download_button("Download sample owner brief", (report_dir/"owner-brief.pdf").read_bytes(),
                       "owner-brief.pdf", "application/pdf")
    st.caption("The PDF pairs the default reception plan with a separate, indexed historical forecast review.")

with menu_tab:
    rows, groups = margin_review(season["menu"])
    cat = st.selectbox("Beverage category", list(groups))
    group = groups[cat]
    before, after = st.columns(2)
    before.metric("Before discounts", f"{group['adjusted']:.1%}")
    after.metric("After discounts", f"{group['realized']:.1%}")
    st.caption("Rates use total sales and beverage costs for costed items. Labor and overhead are outside scope.")
    st.table(pd.DataFrame([{"Product":r["item"], "Units":r["units"],
                            "Realized margin":f"{r['realized']:.1%}" if r["realized"] is not None else "Pending",
                            "Decision":r["action"]} for r in rows if r["category"]==cat]).set_index("Product"))
    st.download_button("Download year-end margin review", (report_dir/"year-end-margin-review.pdf").read_bytes(),
                       "year-end-margin-review.pdf", "application/pdf")
