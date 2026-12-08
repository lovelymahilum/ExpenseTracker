"""The single place where budget math lives, so web and Tkinter always agree."""
import csv
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.db.models import Q, Sum
from django.utils import timezone

from .models import BUCKET_KEYS, BUCKET_LABELS, BudgetPlan, Expense, MonthlyPlan

CENT = Decimal("0.01")


def money(value):
    return Decimal(value).quantize(CENT, rounding=ROUND_HALF_UP)


def get_plan(user):
    plan, _ = BudgetPlan.objects.get_or_create(user=user)
    return plan


def plan_for(user, first_day):
    """The plan that applies to a month: the latest plan that starts on or before it, else the default."""
    own = MonthlyPlan.objects.filter(user=user, month__lte=first_day).first()  # newest first (Meta.ordering)
    return own or get_plan(user)


def plan_to_edit(user, first_day):
    """The plan for exactly this month. If none exists yet, an unsaved copy of the plan that applies now."""
    existing = MonthlyPlan.objects.filter(user=user, month=first_day).first()
    if existing:
        return existing
    base = plan_for(user, first_day)
    return MonthlyPlan(
        user=user, month=first_day, income_period=base.income_period, income_amount=base.income_amount,
        school_days_per_week=base.school_days_per_week, needs_pct=base.needs_pct,
        savings_pct=base.savings_pct, personal_pct=base.personal_pct, daily_pct=base.daily_pct,
    )


def parse_month(value):
    """'YYYY-MM' -> first day of that month. Empty -> the current month (Asia/Manila)."""
    if not value:
        today = timezone.localdate()
        return date(today.year, today.month, 1)
    try:
        year, month = value.split("-")
        return date(int(year), int(month), 1)
    except (ValueError, TypeError):
        raise ValueError("Month must look like YYYY-MM.")


def month_bounds(first_day):
    if first_day.month == 12:
        return first_day, date(first_day.year + 1, 1, 1)
    return first_day, date(first_day.year, first_day.month + 1, 1)


def filter_expenses(user, month="", bucket="", category="", q=""):
    """The user's expenses, narrowed by optional filters. Used by both the web list and the API.

    Raises ValueError when `month` is not YYYY-MM.
    """
    qs = Expense.objects.filter(user=user).select_related("category")
    if month:
        start, end = month_bounds(parse_month(month))
        qs = qs.filter(date__gte=start, date__lt=end)
    if bucket:
        qs = qs.filter(category__bucket=bucket)
    if str(category).isdigit():
        qs = qs.filter(category_id=int(category))
    q = (q or "").strip()
    if q:
        qs = qs.filter(Q(description__icontains=q) | Q(category__name__icontains=q))
    return qs


def describe_income(plan):
    """One line that says how the user gets money, e.g. '₱100.00 every school day, 5 days a week'."""
    amount = f"₱{plan.income_amount:,.2f}"
    if plan.income_period == "weekly":
        return f"{amount} every week"
    if plan.income_period == "daily":
        return f"{amount} every school day, {plan.school_days_per_week} days a week"
    return f"{amount} every month"


def range_summary(user, start, end):
    """Allocated / spent / remaining per bucket for any run of days (start inclusive, end exclusive).

    Income is added up day by day from the plan that applies to each day (see income_per_day), so a week,
    a month, or a week that crosses two months all work, and so do monthly, weekly and daily allowances.
    Recorded expenses are only read, never changed.
    """
    plans = {}
    allocated = {key: Decimal("0") for key in BUCKET_KEYS}
    income = Decimal("0")
    day = start
    while day < end:
        first = date(day.year, day.month, 1)
        plan = plans.setdefault(first, plan_for(user, first))
        rate = plan.income_per_day(day)
        income += rate
        for key in BUCKET_KEYS:
            allocated[key] += rate * plan.pct_for(key) / 100
        day += timedelta(days=1)
    first_plan = plans[date(start.year, start.month, 1)]

    totals = {
        row["category__bucket"]: row["total"]
        for row in Expense.objects.filter(user=user, date__gte=start, date__lt=end)
        .order_by().values("category__bucket").annotate(total=Sum("amount"))
    }
    buckets = []
    total_spent = Decimal("0.00")
    for key in BUCKET_KEYS:
        alloc = money(allocated[key])
        spent = money(totals.get(key) or 0)
        total_spent += spent
        if alloc > 0:
            used_pct = int(min(spent / alloc * 100, 100))
        else:
            used_pct = 100 if spent > 0 else 0
        buckets.append({
            "key": key, "label": BUCKET_LABELS[key], "pct": first_plan.pct_for(key), "allocated": alloc,
            "spent": spent, "remaining": alloc - spent, "over_budget": spent > alloc, "used_pct": used_pct,
        })
    return {
        "start": start, "end": end, "month": start.strftime("%Y-%m"),
        "plan_from": first_plan.month.strftime("%Y-%m") if isinstance(first_plan, MonthlyPlan) else None,
        "income_period": first_plan.income_period,
        "income": money(income), "total_spent": total_spent, "remaining": money(income) - total_spent,
        "buckets": buckets,
    }


def month_summary(user, month=None):
    """The summary for one calendar month."""
    first_day = month if isinstance(month, date) else parse_month(month)
    start, end = month_bounds(first_day)
    return {**range_summary(user, start, end), "view": "month"}


def week_of(day):
    """Monday of the week that contains `day`."""
    return day - timedelta(days=day.weekday())


def week_summary(user, day=None):
    """The summary for one Monday-to-Sunday week (the week that contains `day`, default today)."""
    start = week_of(day or timezone.localdate())
    return {**range_summary(user, start, start + timedelta(days=7)), "view": "week"}


def chart_rows(summary):
    """Bar heights (0-100) for the allocated-vs-spent chart. Scaled to the biggest value shown."""
    biggest = max([b["allocated"] for b in summary["buckets"]] + [b["spent"] for b in summary["buckets"]] + [Decimal("0.01")])
    return [
        {
            "key": b["key"],
            "label": b["label"],
            "allocated": b["allocated"],
            "spent": b["spent"],
            "over_budget": b["over_budget"],
            "allocated_h": int(b["allocated"] / biggest * 100),
            "spent_h": int(b["spent"] / biggest * 100),
        }
        for b in summary["buckets"]
    ]


TONE_SHADES = ["#6f88c6", "#8aa0d3", "#a4b6de", "#bdcae8", "#d3ddf0", "#e4eaf6"]  # one blue, from deep to pale


def _span(month, end=None):
    """(start, end) for a month, or pass start and end days directly (end exclusive)."""
    if end is not None:
        return month, end
    first = month if isinstance(month, date) else parse_month(month)
    return month_bounds(first)


def category_breakdown(user, month=None, top=5, end=None):
    """Spending per category for one month (or start..end days), as donut-chart segments (top N plus 'Other')."""
    start, end = _span(month, end)
    rows = (Expense.objects.filter(user=user, date__gte=start, date__lt=end)
            .values("category__name").annotate(total=Sum("amount")).order_by("-total"))
    rows = [(r["category__name"], r["total"]) for r in rows]
    shown, rest = rows[:top], rows[top:]
    if rest:
        shown.append(("Other", sum(t for _, t in rest)))
    grand = sum((t for _, t in shown), Decimal("0"))
    items, offset = [], 25.0  # a circle starts at 3 o'clock; 25 moves the start to 12 o'clock
    for i, (name, total) in enumerate(shown):
        pct = float(total / grand * 100) if grand else 0.0
        items.append({"name": name, "total": total, "pct": round(pct, 1), "dash": f"{pct:.2f} {100 - pct:.2f}",
                      "offset": f"{offset:.2f}", "color": TONE_SHADES[min(i, len(TONE_SHADES) - 1)]})
        offset -= pct
    return {"items": items, "total": grand}


def daily_totals(user, month=None, end=None):
    """Spending for every day of one month (or start..end days), with bar heights (0-100) for the daily chart."""
    start, end = _span(month, end)
    sums = {d: t for d, t in (Expense.objects.filter(user=user, date__gte=start, date__lt=end)
                              .order_by("date").values_list("date").annotate(total=Sum("amount")))}
    n_days = (end - start).days
    biggest = max(sums.values(), default=Decimal("0"))
    days = []
    for i in range(n_days):
        d = start + timedelta(days=i)
        total = sums.get(d, Decimal("0"))
        days.append({"day": d.day, "label": f"{d:%a %b} {d.day}", "total": total,
                     "h": int(total / biggest * 100) if biggest else 0})
    spent_days = sum(1 for d in days if d["total"] > 0)
    total = sum(sums.values(), Decimal("0"))
    if n_days <= 7:  # a week: label every bar with its weekday
        axis = [(start + timedelta(days=i)).strftime("%a") for i in range(n_days)]
    else:
        axis = ["1", str((n_days + 1) // 2), str(n_days)]
    return {"days": days, "last": n_days, "axis": axis, "biggest": biggest,
            "average": money(total / n_days) if n_days else Decimal("0.00"), "spent_days": spent_days}


def csv_safe(text):
    """Stop spreadsheet programs from running a cell that starts like a formula."""
    text = str(text)
    return "'" + text if text[:1] in ("=", "+", "-", "@") else text


def write_expenses_csv(out, expenses):
    """Write expenses as CSV into `out` (a file or an HttpResponse). Same file for the website and the API."""
    out.write("\ufeff")  # lets Excel read the file as UTF-8
    writer = csv.writer(out)
    writer.writerow(["Date", "Description", "Category", "Bucket", "Amount (PHP)"])
    for e in expenses:
        writer.writerow([e.date.isoformat(), csv_safe(e.description), csv_safe(e.category.name),
                         e.category.get_bucket_display(), e.amount])


def summary_to_json(summary):
    """Decimals -> strings so JSON keeps exact peso amounts."""
    out = dict(summary)
    for k in ("income", "total_spent", "remaining"):
        out[k] = str(summary[k])
    out["buckets"] = [
        {**b, "allocated": str(b["allocated"]), "spent": str(b["spent"]), "remaining": str(b["remaining"])}
        for b in summary["buckets"]
    ]
    return out
