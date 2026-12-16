"""Generate the two portfolio PDFs entirely from the included public inputs."""
import json
from pathlib import Path

from reportlab.lib.colors import HexColor, white
from reportlab.pdfgen import canvas

from analytics.operations import event_plan, load_season, margin_review, purchasing

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "reports"
INK, MUTED, TEAL, PALE, RULE, GOLD = map(HexColor, (
    "#182f36", "#496168", "#116b61", "#eaf3f0", "#c3d4ce", "#925b23"))


def label(c, x, y, value, size=10, color=INK, face="Helvetica"):
    c.setFillColor(color)
    c.setFont(face, size)
    c.drawString(x, y, str(value))


def page(c, series, title, deck, number, pages=2):
    c.setFillColor(TEAL)
    c.rect(0, 782, 612, 10, fill=1, stroke=0)
    label(c, 44, 745, "FIELDNOTES   /   BAR OPERATIONS", 10, TEAL, "Helvetica-Bold")
    label(c, 44, 695, title, 31, INK, "Times-Bold")
    label(c, 44, 670, deck, 11, MUTED)
    c.setStrokeColor(RULE)
    c.line(44, 52, 568, 52)
    label(c, 44, 34, series, 9, MUTED)
    label(c, 525, 34, f"{number}  /  {pages}", 9, MUTED)


def section(c, y, title):
    label(c, 44, y, title, 17, INK, "Times-Bold")


def cards(c, items):
    for i, (name, value) in enumerate(items):
        x = 44 + i*178
        c.setFillColor(PALE)
        c.roundRect(x, 562, 168, 75, 6, fill=1, stroke=0)
        label(c, x+12, 613, name, 10, TEAL, "Helvetica-Bold")
        label(c, x+12, 580, value, 22, INK, "Times-Bold")


def table(c, y, columns, rows, spacing=29):
    for x, head in columns:
        label(c, x, y, head, 9, TEAL, "Helvetica-Bold")
    for i, row in enumerate(rows, 1):
        top = y-(i-1)*spacing-9
        c.setStrokeColor(RULE)
        c.line(44, top, 568, top)
        for (x, _), value in zip(columns, row, strict=True):
            label(c, x, top-17, value, 10)


def note(c, y, title, lines):
    label(c, 44, y, title, 11, TEAL, "Helvetica-Bold")
    for i, line in enumerate(lines, 1):
        label(c, 44, y-16*i, line, 10.5, MUTED)


def document(name, title):
    c = canvas.Canvas(str(OUT / name), pagesize=(612, 792), invariant=1)
    c.setTitle(title)
    c.setAuthor("Bar Operations Analytics")
    return c


def owner(season):
    c = document("owner-brief.pdf", "Event planning brief and forecast review")
    plan = season["plan"]
    p = event_plan(season["history"], plan)
    orders = purchasing(season["inventory"], plan["guests"])
    page(c, "Owner brief   /   Synthetic event plan", "Before the doors open",
         "Reception service plan  /  Fictional event and inventory", 1)
    cards(c, [("Guests expected", str(plan["guests"])), ("Expected gross", f"${p['expected']:,.0f}"),
              ("Cases to order", str(sum(r["cases"] or 0 for r in orders)))])
    section(c, 518, "Plan purchases for one reception")
    label(c, 44, 496, "Add a 15% stock buffer to expected use, then round the shortfall up to full cases.")
    table(c, 461, [(44,"Product"),(190,"On hand"),(252,"Expected use"),(342,"Buffered units"),(438,"Units/case"),(510,"Cases")],
          [(r["item"], r["on_hand"] if r["on_hand"] is not None else "Unknown", f"{r['use']:.0f}",
            f"{r['target']:.1f}", r["pack"], "Count first" if r["cases"] is None else r["cases"]) for r in orders])
    section(c, 292, "What the owner can act on")
    note(c, 263, "Confirm the guest estimate before placing the order.", [
        f"The gross-sales planning range is ${p['low']:,.0f} to ${p['high']:,.0f}. It reflects historical variation",
        "in spend per guest. Treat the endpoints as scenarios when attendance changes."])
    note(c, 193, "Count ginger soda before committing inventory funds.", [
        "Its case requirement stays open until the manager records stock on hand.",
        "The order total covers the three products with counts."])
    note(c, 123, "Forecast basis", [
        f"Weighted sales per guest from {p['events']} earlier fictional events. Only {p['holdouts']} chronological",
        "holdouts were available for model selection. The promotion rule requires at least five."])
    c.showPage()
    page(c, "Owner brief   /   Selected historical case", "After the event",
         "Archived pre-event forecast compared with the finalized business-date sales ledger", 2)
    check = json.loads((ROOT/"fixtures/forecast_check.json").read_text())
    net, gross = check["net_sales"], check["gross_sales"]
    def delta(row):
        return 100*(row["forecast"]/row["actual"]-1)
    cards(c, [("Net sales variance", f"{delta(net):+.2f}%"), ("Gross sales variance", f"{delta(gross):+.2f}%"),
              ("Events reviewed here", "1")])
    section(c, 514, "How close was the forecast?")
    label(c, 44, 492, "Each measure uses its own actual sales as an index of 100. Positive values indicate overforecasting.")
    table(c, 450, [(44,"Sales measure"),(238,"Forecast index"),(375,"Actual index"),(484,"Difference")],
          [(name, f"{r['forecast']:.2f}", f"{r['actual']:.2f}", f"{delta(r):+.2f}%")
           for name, r in [("Net sales",net),("Gross sales",gross)]], 36)
    note(c, 327, "The within-2% result applies to net sales.", [
        "For every 100 units of realized net sales, the archived forecast called for 101.95.",
        "On the gross basis, it called for 103.95 for every 100 realized."])
    note(c, 236, "How the comparison was verified", [
        "An archived forecast timestamp precedes opening. Its event and business date match the",
        "closed entry in the season-end ledger. The comparison uses that saved forecast version.",
        "Each variance equals (forecast minus actual) divided by actual."])
    note(c, 132, "Reading the result", [
        "This is a selected historical example. Assess repeatability across successive events using",
        "a fixed forecast lead time. The event plan on page 1 is a separate fictional demonstration."])
    c.showPage()
    c.save()


def margin(season):
    c = document("year-end-margin-review.pdf", "Year-end drink margin review")
    rows, groups = margin_review(season["menu"])
    known = [r for r in rows if r["cost"] is not None]
    net = sum(r["net"] for r in known)
    cost = sum(r["cost"] for r in known)
    all_net = sum(r["net"] for r in rows)
    page(c, "Year-end review   /   Synthetic season", "Where the menu earns its margin",
         "Season close  /  Fictional sales, discounts and ingredient costs", 1, 3)
    cards(c, [("Costed contribution", f"${net-cost:,.0f}"), ("Realized margin", f"{(net-cost)/net:.1%}"),
              ("Net sales costed", f"{net/all_net:.1%}")])
    section(c, 516, "Margin before and after discounts")
    label(c, 44, 493, "Each rate uses total contribution divided by sales for costed drinks in that category.")
    table(c, 454, [(44,"Category"),(190,"Before discounts"),(318,"After discounts"),(447,"Contribution")],
          [(k,f"{v['adjusted']:.1%}",f"{v['realized']:.1%}",f"${v['net']-v['cost']:,.0f}") for k,v in groups.items()], 35)
    section(c, 301, "Decisions for the next menu")
    note(c, 272, "Keep house lager in the core assortment.", [
        "Its volume and pre-discount margin both clear the beer category benchmarks.",
        "Pale ale also clears the demand benchmark. Check its price and unit cost before reordering."])
    note(c, 198, "Close two recipe-cost gaps.", [
        f"Sparkling rose and spiced punch account for ${all_net-net:,.0f} in net sales. Their costs are",
        "unknown, so both products remain outside the contribution and margin calculations."])
    note(c, 124, "Contribution scope", [
        "Net sales less modeled beverage cost, before labor, overhead, taxes and payment fees.",
        "Discounts reduce the realized sales denominator and the contribution numerator."])
    c.showPage()
    page(c, "Year-end review   /   Synthetic season", "Menu decisions by item",
         "Compare demand and pre-discount margin within each beverage category", 2, 3)
    table(c, 621, [(44,"Menu item"),(174,"Category"),(267,"Units"),(323,"Before"),(386,"After"),(451,"Action")],
          [(r["item"],r["category"],r["units"],
            f"{r['adjusted']:.1%}" if r["adjusted"] is not None else "Pending",
            f"{r['realized']:.1%}" if r["realized"] is not None else "Pending",r["action"]) for r in rows], 29)
    section(c, 249, "How to read the actions")
    note(c, 218, "Demand and margin have separate reference points.", [
        "High demand means units sold meet or exceed the category median across all sold items.",
        "High margin means the item's pre-discount rate meets or exceeds the category's",
        "sales-weighted, costed pre-discount rate. Pending costs require a recipe or invoice check."])
    note(c, 125, "Why compare both margin rates?", [
        "The before-discount rate isolates menu price and recipe cost. The after-discount rate shows",
        "what remained from actual receipts in this fictional season."])
    c.showPage()
    page(c, "Year-end review   /   Synthetic season", "Beer assortment review",
         "Which beers earn a place on the next menu, and which need a closer look?", 3, 3)
    beers = [r for r in rows if r["category"] == "Beer" and r["adjusted"] is not None]
    ref = groups["Beer"]
    section(c, 600, "Demand versus pre-discount contribution margin")
    label(c, 44, 574, "Dotted lines mark median unit sales and the category's weighted margin.")
    x0, x1, y0, y1 = 86, 550, 322, 536
    def x(units):
        return x0+(x1-x0)*units/1000
    def y(rate):
        return y0+(y1-y0)*(rate-0.55)/0.30
    for rate in [0.55, 0.65, 0.75, 0.85]:
        label(c, 50, y(rate)-3, f"{rate:.0%}", 9, MUTED)
        c.setStrokeColor(RULE)
        c.line(x0, y(rate), x1, y(rate))
    for units in [0,250,500,750,1000]:
        label(c, x(units)-6, y0-16, str(units), 9, MUTED)
    label(c, 245, y0-37, "Units sold during the season", 10, MUTED)
    c.setStrokeColor(TEAL)
    c.setDash([3,3])
    c.line(x(ref["demand"]), y0, x(ref["demand"]), y1)
    c.line(x0, y(ref["adjusted"]), x1, y(ref["adjusted"]))
    c.setDash([])
    for row in beers:
        xx, yy = x(row["units"]), y(row["adjusted"])
        c.setFillColor(INK)
        c.circle(xx, yy, 4, fill=1, stroke=0)
        left = xx-58 if row["units"] > 800 else xx+8
        label(c, left, yy+7, row["item"], 10, INK, "Helvetica-Bold")
    note(c, 237, "Pale ale sells well enough to keep its slot under review.", [
        "Its volume clears the median, but its margin trails the category. Check the case price",
        "and serving price before changing the assortment."])
    note(c, 158, "Amber ale presents a different decision.", [
        "Its margin clears the benchmark and its volume trails the median. Test a menu feature",
        "and compare unit sales at the next comparable events before increasing stock."])
    c.showPage()
    c.save()


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    season = load_season()
    owner(season)
    margin(season)
