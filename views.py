from datetime import date, timedelta

from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_required
from django.contrib.messages.views import SuccessMessageMixin
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import ProtectedError, Sum
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy
from django.utils import timezone

from . import services
from .forms import BudgetPlanForm, CategoryForm, ExpenseForm, ProfileForm, RegisterForm
from .models import BUCKETS, Category, Expense


EXPENSES_PER_PAGE = 20


def register(request):
    # Anyone can create an account. Each account only ever sees its own records.
    if request.user.is_authenticated:
        return redirect("dashboard")
    form = RegisterForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        login(request, user)
        messages.success(request, "Account created. Set your monthly income and budget percentages.")
        return redirect("budget")
    return render(request, "tracker/register.html", {"form": form})


@login_required
def dashboard(request):
    """Month view (default) or Week view. Students who get a daily or weekly allowance use the week view."""
    today = timezone.localdate()
    if request.GET.get("view") == "week":
        try:
            day = date.fromisoformat(request.GET.get("week", ""))
        except ValueError:
            day = today
        summary = services.week_summary(request.user, day)
        start, end = summary["start"], summary["end"]
        last = end - timedelta(days=1)
        label = f"{start:%b} {start.day} – {last:%b} {last.day}, {last.year}"
        prev_q = f"?view=week&week={(start - timedelta(days=7)).isoformat()}"
        next_q = f"?view=week&week={end.isoformat()}"
        switch_q = f"?view=month&month={start:%Y-%m}"
        word = "week"
    else:
        try:
            first = services.parse_month(request.GET.get("month"))
        except ValueError:
            first = services.parse_month(None)
        summary = services.month_summary(request.user, first)
        start, end = summary["start"], summary["end"]
        label = f"{start:%B %Y}"
        prev_q = f"?view=month&month={(start - timedelta(days=1)):%Y-%m}"
        next_q = f"?view=month&month={end:%Y-%m}"
        switch_q = f"?view=week&week={(today if start <= today < end else start).isoformat()}"
        word = "month"
    plan = services.plan_for(request.user, date(start.year, start.month, 1))
    recent = Expense.objects.filter(user=request.user).select_related("category")[:5]
    return render(request, "tracker/dashboard.html", {
        "summary": summary, "recent": recent, "chart": services.chart_rows(summary),
        "cats": services.category_breakdown(request.user, start, end=end),
        "daily": services.daily_totals(request.user, start, end=end),
        "word": word, "period_label": label, "prev_q": prev_q, "next_q": next_q, "switch_q": switch_q,
        "income_note": services.describe_income(plan),
    })


@login_required
def profile(request):
    form = ProfileForm(request.POST or None, instance=request.user)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Profile saved.")
        return redirect("profile")
    return render(request, "tracker/profile.html", {
        "form": form,
        "expense_count": Expense.objects.filter(user=request.user).count(),
        "category_count": Category.objects.filter(user=request.user).count(),
    })


class PasswordChangeFlow(SuccessMessageMixin, auth_views.PasswordChangeView):
    """Change password while logged in. Django checks the old password and the password rules, and keeps you logged in."""
    template_name = "tracker/password_change.html"
    success_url = reverse_lazy("profile")
    success_message = "Password changed."


@login_required
def account_delete(request):
    """Delete the logged-in account and everything it owns. Needs the password, and removes only this user's rows."""
    if request.method == "POST":
        if not request.user.check_password(request.POST.get("password", "")):
            messages.error(request, "Wrong password. Your account was not deleted.")
            return render(request, "tracker/account_delete.html")
        user = request.user
        with transaction.atomic():
            Expense.objects.filter(user=user).delete()  # expenses first: Category -> Expense is PROTECT
            logout(request)
            user.delete()
        messages.success(request, "Your account and all of its data were deleted.")
        return redirect("login")
    return render(request, "tracker/account_delete.html")


@login_required
def budget(request):
    """Edit the plan that starts in the chosen month. Expenses and earlier months are never touched."""
    raw = request.POST.get("month") or request.GET.get("month") or ""
    try:
        month = services.parse_month(raw)
    except ValueError:
        messages.error(request, "Month must look like YYYY-MM.")
        month = services.parse_month(None)
    plan = services.plan_to_edit(request.user, month)
    form = BudgetPlanForm(request.POST or None, instance=plan)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(
            request,
            f"Budget plan saved from {month:%Y-%m} onward. Recorded expenses and earlier months were not changed.",
        )
        return redirect(f"/?month={month:%Y-%m}")
    return render(request, "tracker/budget.html", {"form": form, "month": month.strftime("%Y-%m")})


@login_required
def categories(request):
    items = Category.objects.filter(user=request.user)
    grouped = [(key, label, items.filter(bucket=key)) for key, label in BUCKETS]
    return render(request, "tracker/categories.html", {"grouped": grouped})


@login_required
def category_add(request):
    form = CategoryForm(request.POST or None, user=request.user)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Category added.")
        return redirect("categories")
    return render(request, "tracker/form.html", {"form": form, "title": "Add category"})


@login_required
def category_edit(request, pk):
    category = get_object_or_404(Category, pk=pk, user=request.user)
    form = CategoryForm(request.POST or None, instance=category, user=request.user)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Category updated.")
        return redirect("categories")
    return render(request, "tracker/form.html", {"form": form, "title": "Edit category"})


@login_required
def category_delete(request, pk):
    category = get_object_or_404(Category, pk=pk, user=request.user)
    if request.method == "POST":
        try:
            category.delete()
            messages.success(request, "Category deleted.")
        except ProtectedError:
            messages.error(request, "This category still has expenses, so it cannot be deleted.")
        return redirect("categories")
    return render(request, "tracker/confirm_delete.html", {"what": f"category “{category}”", "cancel": "categories"})


@login_required
def expense_list(request):
    month_raw = request.GET.get("month", "")
    bucket = request.GET.get("bucket", "")
    category = request.GET.get("category", "")
    q = request.GET.get("q", "").strip()

    try:
        qs = services.filter_expenses(request.user, month_raw, bucket, category, q)
    except ValueError:
        messages.error(request, "Month must look like YYYY-MM.")
        qs = services.filter_expenses(request.user, "", bucket, category, q)

    page = Paginator(qs, EXPENSES_PER_PAGE).get_page(request.GET.get("page"))  # bad or missing page -> a valid one
    params = request.GET.copy()
    params.pop("page", None)  # the page links and the CSV link keep the filters but not the page number
    return render(request, "tracker/expenses.html", {
        "expenses": page,
        "page": page,
        "total": qs.aggregate(total=Sum("amount"))["total"] or 0,  # total of ALL matches, not just this page
        "buckets": BUCKETS,
        "categories": Category.objects.filter(user=request.user),
        "f": {"month": month_raw, "bucket": bucket, "category": category, "q": q},
        "query": params.urlencode(),
    })


@login_required
def expense_export(request):
    """Download the (filtered) expenses as a CSV file that opens in Excel."""
    try:
        qs = services.filter_expenses(
            request.user, request.GET.get("month", ""), request.GET.get("bucket", ""),
            request.GET.get("category", ""), request.GET.get("q", ""),
        )
    except ValueError:
        qs = services.filter_expenses(request.user)
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = 'attachment; filename="expenses.csv"'
    services.write_expenses_csv(response, qs)
    return response


@login_required
def expense_add(request):
    if not Category.objects.filter(user=request.user).exists():
        messages.error(request, "Add a category first, then record expenses against it.")
        return redirect("category_add")
    form = ExpenseForm(request.POST or None, user=request.user)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Expense added.")
        return redirect("expenses")
    return render(request, "tracker/form.html", {"form": form, "title": "Add expense"})


@login_required
def expense_edit(request, pk):
    expense = get_object_or_404(Expense, pk=pk, user=request.user)
    form = ExpenseForm(request.POST or None, instance=expense, user=request.user)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Expense updated.")
        return redirect("expenses")
    return render(request, "tracker/form.html", {"form": form, "title": "Edit expense"})


@login_required
def expense_delete(request, pk):
    expense = get_object_or_404(Expense, pk=pk, user=request.user)
    if request.method == "POST":
        expense.delete()
        messages.success(request, "Expense deleted.")
        return redirect("expenses")
    return render(request, "tracker/confirm_delete.html", {"what": f"expense “{expense.description}”", "cancel": "expenses"})
