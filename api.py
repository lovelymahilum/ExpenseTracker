"""JSON API used by the Tkinter dashboard. Auth is a signed token valid for 8 hours."""
import json
from functools import wraps

from django.conf import settings
from django.contrib.auth import authenticate
from django.contrib.auth.models import User, update_last_login
from django.core import signing
from django.core.signing import TimestampSigner
from django.db.models import ProtectedError
from django.http import HttpResponse, JsonResponse
from django.views.decorators.csrf import csrf_exempt

from . import services
from .forms import BudgetPlanForm, CategoryForm, ExpenseForm, ProfileForm
from .models import Category, Expense

signer = TimestampSigner(salt="tracker-api-token")


def _errors(form):
    return JsonResponse({"errors": {k: [str(e) for e in v] for k, v in form.errors.items()}}, status=400)


def _body(request):
    try:
        data = json.loads(request.body or b"{}")
        return data if isinstance(data, dict) else {}
    except ValueError:
        return {}


def token_required(view):
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        header = request.headers.get("Authorization", "")
        if not header.startswith("Token "):
            return JsonResponse({"detail": "Missing token."}, status=401)
        try:
            user_id = signer.unsign(header[6:].strip(), max_age=settings.API_TOKEN_MAX_AGE)
            request.user = User.objects.get(pk=int(user_id), is_active=True)
        except (signing.BadSignature, User.DoesNotExist, ValueError):
            return JsonResponse({"detail": "Bad or expired token."}, status=401)
        return view(request, *args, **kwargs)
    return csrf_exempt(wrapper)


def _expense_json(e):
    return {
        "id": e.id, "date": e.date.isoformat(), "category": e.category_id,
        "category_name": e.category.name, "bucket": e.category.bucket,
        "description": e.description, "amount": str(e.amount),
    }


def _category_json(c):
    return {"id": c.id, "bucket": c.bucket, "name": c.name}


def _budget_json(plan, month):
    return {
        "month": f"{month:%Y-%m}",
        "income_period": plan.income_period, "income_amount": str(plan.income_amount),
        "school_days_per_week": plan.school_days_per_week, "needs_pct": plan.needs_pct,
        "savings_pct": plan.savings_pct, "personal_pct": plan.personal_pct,
        "daily_pct": plan.daily_pct,
    }


@csrf_exempt
def login_view(request):
    if request.method != "POST":
        return JsonResponse({"detail": "POST only."}, status=405)
    data = _body(request)
    user = authenticate(request, username=data.get("username"), password=data.get("password"))
    if user is None:
        return JsonResponse({"detail": "Wrong username or password."}, status=401)
    update_last_login(None, user)
    return JsonResponse({"token": signer.sign(str(user.pk)), "username": user.username, "email": user.email, "is_staff": user.is_staff})


@token_required
def summary(request):
    try:
        data = services.month_summary(request.user, request.GET.get("month"))
    except ValueError as exc:
        return JsonResponse({"detail": str(exc)}, status=400)
    return JsonResponse(services.summary_to_json(data))


@token_required
def expenses(request):
    if request.method == "GET":
        try:
            qs = services.filter_expenses(
                request.user,
                request.GET.get("month", ""), request.GET.get("bucket", ""),
                request.GET.get("category", ""), request.GET.get("q", ""),
            )
        except ValueError as exc:
            return JsonResponse({"detail": str(exc)}, status=400)
        return JsonResponse({"expenses": [_expense_json(e) for e in qs]})
    if request.method == "POST":
        form = ExpenseForm(_body(request), user=request.user)
        if form.is_valid():
            return JsonResponse(_expense_json(form.save()), status=201)
        return _errors(form)
    return JsonResponse({"detail": "Method not allowed."}, status=405)


@token_required
def expenses_export(request):
    """CSV of the user's expenses, with the same filters as the list. Used by the Download CSV button."""
    try:
        qs = services.filter_expenses(
            request.user, request.GET.get("month", ""), request.GET.get("bucket", ""),
            request.GET.get("category", ""), request.GET.get("q", ""),
        )
    except ValueError as exc:
        return JsonResponse({"detail": str(exc)}, status=400)
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    services.write_expenses_csv(response, qs)
    return response


@token_required
def expense_detail(request, pk):
    """PUT edits one of the user's expenses, DELETE removes it."""
    try:
        expense = Expense.objects.select_related("category").get(pk=pk, user=request.user)
    except Expense.DoesNotExist:
        return JsonResponse({"detail": "Not found."}, status=404)
    if request.method == "PUT":
        form = ExpenseForm(_body(request), instance=expense, user=request.user)
        if form.is_valid():
            return JsonResponse(_expense_json(form.save()))
        return _errors(form)
    if request.method == "DELETE":
        expense.delete()
        return JsonResponse({}, status=204)
    return JsonResponse({"detail": "Method not allowed."}, status=405)


@token_required
def budget(request):
    """GET or POST the plan for one month (?month=YYYY-MM, default: this month)."""
    raw = request.GET.get("month") or (_body(request).get("month") if request.method == "POST" else "")
    try:
        month = services.parse_month(raw)
    except ValueError as exc:
        return JsonResponse({"detail": str(exc)}, status=400)
    plan = services.plan_to_edit(request.user, month)
    if request.method == "GET":
        return JsonResponse(_budget_json(plan, month))
    if request.method == "POST":
        form = BudgetPlanForm(_body(request), instance=plan)
        if form.is_valid():
            return JsonResponse(_budget_json(form.save(), month))
        return _errors(form)
    return JsonResponse({"detail": "Method not allowed."}, status=405)


@token_required
def categories(request):
    if request.method == "GET":
        qs = Category.objects.filter(user=request.user)
        if request.GET.get("bucket"):
            qs = qs.filter(bucket=request.GET["bucket"])
        return JsonResponse({"categories": [_category_json(c) for c in qs]})
    if request.method == "POST":
        form = CategoryForm(_body(request), user=request.user)
        if form.is_valid():
            return JsonResponse(_category_json(form.save()), status=201)
        return _errors(form)
    return JsonResponse({"detail": "Method not allowed."}, status=405)


@token_required
def category_detail(request, pk):
    """PUT renames or moves one of the user's categories, DELETE removes it (blocked while it has expenses)."""
    try:
        category = Category.objects.get(pk=pk, user=request.user)
    except Category.DoesNotExist:
        return JsonResponse({"detail": "Not found."}, status=404)
    if request.method == "PUT":
        form = CategoryForm(_body(request), instance=category, user=request.user)
        if form.is_valid():
            return JsonResponse(_category_json(form.save()))
        return _errors(form)
    if request.method == "DELETE":
        try:
            category.delete()
        except ProtectedError:
            return JsonResponse({"detail": "This category still has expenses, so it cannot be deleted."}, status=409)
        return JsonResponse({}, status=204)
    return JsonResponse({"detail": "Method not allowed."}, status=405)


@token_required
def profile(request):
    """GET the user's profile. PUT changes the email (used for Forgot password)."""
    if request.method == "PUT":
        form = ProfileForm(_body(request), instance=request.user)
        if not form.is_valid():
            return _errors(form)
        form.save()
    elif request.method != "GET":
        return JsonResponse({"detail": "Method not allowed."}, status=405)
    u = request.user
    return JsonResponse({"username": u.username, "email": u.email, "date_joined": u.date_joined.date().isoformat()})
