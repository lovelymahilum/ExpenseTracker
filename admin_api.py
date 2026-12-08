"""JSON API for the Tkinter ADMINISTRATIVE dashboard (admin_dashboard.py).

Who is an administrator: a user with is_staff=True. Create one with `python manage.py createsuperuser`.

Privacy by design: an administrator manages ACCOUNTS only (who exists, active or not, when they joined and last
logged in). No endpoint here returns, counts or sums anyone's income, expenses, categories or budget, not even
system-wide totals, because that is private financial data. The administrator also never sees or sets a password.
"""
import json
from datetime import timedelta
from functools import wraps

from django.contrib.auth.forms import PasswordResetForm
from django.contrib.auth.models import User
from django.db.models import Q
from django.http import JsonResponse
from django.utils import timezone

from . import services
from .api import token_required


def admin_required(view):
    """token_required, plus the user must be staff (403 otherwise)."""
    @token_required
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_staff:
            return JsonResponse({"detail": "Administrator access only."}, status=403)
        return view(request, *args, **kwargs)
    return wrapper


def _user_json(u):
    """Account facts only. Deliberately no expense, category, income or budget information."""
    return {
        "id": u.id, "username": u.username, "email": u.email, "is_active": u.is_active, "is_staff": u.is_staff,
        "date_joined": u.date_joined.date().isoformat(),
        "last_login": u.last_login.date().isoformat() if u.last_login else None,
    }


@admin_required
def overview(request):
    today = timezone.localdate()
    since = timezone.now() - timedelta(days=30)
    series = []
    for back in range(5, -1, -1):
        year, mon = today.year, today.month - back
        while mon <= 0:
            mon, year = mon + 12, year - 1
        start, end = services.month_bounds(today.replace(year=year, month=mon, day=1))
        series.append({"month": f"{year}-{mon:02d}",
                       "new_accounts": User.objects.filter(date_joined__date__gte=start, date_joined__date__lt=end).count()})
    return JsonResponse({
        "users": User.objects.count(),
        "active_users": User.objects.filter(is_active=True).count(),
        "inactive_users": User.objects.filter(is_active=False).count(),
        "admins": User.objects.filter(is_staff=True).count(),
        "new_users_30d": User.objects.filter(date_joined__gte=since).count(),
        "logged_in_30d": User.objects.filter(last_login__gte=since).count(),
        "series": series,
    })


@admin_required
def users(request):
    qs = User.objects.order_by("-date_joined")
    q = request.GET.get("q", "").strip()
    if q:
        qs = qs.filter(Q(username__icontains=q) | Q(email__icontains=q))
    return JsonResponse({"users": [_user_json(u) for u in qs]})


@admin_required
def user_detail(request, pk):
    """PUT {"is_active": true|false} activates or deactivates an account. Nothing else can be changed or deleted."""
    try:
        target = User.objects.get(pk=pk)
    except User.DoesNotExist:
        return JsonResponse({"detail": "Not found."}, status=404)
    if request.method != "PUT":
        return JsonResponse({"detail": "Method not allowed."}, status=405)
    if target.pk == request.user.pk:
        return JsonResponse({"detail": "You cannot change your own account here."}, status=400)
    try:
        body = json.loads(request.body or b"{}")
    except ValueError:
        body = {}
    if not isinstance(body, dict) or not isinstance(body.get("is_active"), bool):
        return JsonResponse({"detail": "Send is_active as true or false."}, status=400)
    target.is_active = body["is_active"]
    target.save(update_fields=["is_active"])
    return JsonResponse(_user_json(target))


@admin_required
def user_reset_link(request, pk):
    """Email the user a password-reset link, so the administrator never sees or sets a password."""
    if request.method != "POST":
        return JsonResponse({"detail": "Method not allowed."}, status=405)
    try:
        target = User.objects.get(pk=pk)
    except User.DoesNotExist:
        return JsonResponse({"detail": "Not found."}, status=404)
    if not target.email:
        return JsonResponse({"detail": "This user has no email address."}, status=400)
    if not target.is_active:
        return JsonResponse({"detail": "This account is deactivated. Activate it first."}, status=400)
    form = PasswordResetForm({"email": target.email})
    form.is_valid()
    form.save(request=request, use_https=request.is_secure(),
              email_template_name="tracker/password_reset_email.txt",
              subject_template_name="tracker/password_reset_subject.txt")
    return JsonResponse({"sent_to": target.email})
