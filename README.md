# Bar Operations Analytics

An event venue has two decisions on different clocks. Before a reception, the owner needs a sales estimate and the bar manager needs a case order. At season close, they need to know which drinks earned their place on the menu. This public edition of a working bar-management project demonstrates both workflows in Python and Streamlit.

## Read the owner reports

| Report | What to look for |
| --- | --- |
| [Event planning and forecast review (PDF)](reports/owner-brief.pdf) | Page 1 turns attendance into a sales range and a whole-case order. Page 2 compares an archived pre-event forecast with the finalized ledger for one selected event. |
| [Year-end drink margin analysis (PDF)](reports/year-end-margin-review.pdf) | Follow discounts and beverage costs into contribution, then compare each drink's margin and volume with its category. Missing recipe costs stay visible. |

![Event planning brief and year-end margin report, first pages](reports/report-preview.png)

### One historical forecast

For one selected event, an archived forecast came in **1.95% above actual net sales** and **3.95% above actual gross sales**. The saved forecast predates opening and was matched to the closed business-date ledger. These percentages describe that forecast version for one event. The public comparison sets each actual to 100, which preserves the relative errors while withholding revenue, dates and event identities.

## Run the portfolio edition

Use Python 3.11 or newer in a virtual environment. From the repository root, run

```sh
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

Change the attendance or event type to recalculate the sales plan. Switch to **Year-end margins** to inspect menu decisions by category. To regenerate both PDFs and run the calculation checks, use

```sh
python build_reports.py
python -m unittest discover -s tests -v
```

## Inside the analysis

**Forecasting.** The weighted baseline blends sales per guest from similar events (55%), the five most recent events (25%) and all prior events (20%). When the event type is new, recent and overall history receive 65% and 35%. The model-selection code adapts the operational project's expanding-window comparison. Each holdout trains on strictly earlier dates, and imputation and scaling fit within that fold. Candidate models enter as history grows. Promotion requires five holdouts and a 5% reduction in mean absolute error against the baseline. The eight-event fictional history produces four holdouts, so the demo retains weighted history.

**Purchasing.** Packaged-drink demand uses explicit units per guest. The manager adds a 15% buffer, subtracts counted stock and rounds the shortfall up to supplier cases. A missing count produces a count request. This edition demonstrates the calculation for one event.

**Year-end review.** Contribution equals net sales less known beverage cost. The before-discount rate uses gross sales and the realized rate uses net sales. Both use the same costed items. Cost coverage is the share of total net sales those items represent. Menu decisions use category median demand and sales-weighted pre-discount margin. Labor and overhead are outside this analysis.

| Entry point | Purpose |
| --- | --- |
| [Model selection](analytics/model_selection.py) | Regularized regression and tree challengers, fold-local feature selection, and baseline comparison |
| [Operations calculations](analytics/operations.py) | Forecast scenarios, purchasing and menu economics shared by the app and reports |
| [Fictional season](fixtures/season.json) | Editable event history, inventory counts and menu costs |
| [Indexed comparison](fixtures/forecast_check.json) | Rounded historical indices used on page 2 of the owner brief |

The operational application reconciles private point-of-sale data, event plans and inventory records. This standalone edition uses handwritten fictional operating inputs and the single indexed comparison. It runs offline after dependency installation and requires no accounts or credentials.
