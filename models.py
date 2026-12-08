from datetime import date
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone

BUCKETS = [
    ("needs", "Needs"),
    ("savings", "Savings"),
    ("personal", "Personal"),
    ("daily", "Daily expenses"),
]
BUCKET_KEYS = [key for key, _ in BUCKETS]
BUCKET_LABELS = dict(BUCKETS)

_pct_validators = [MinValueValidator(0), MaxValueValidator(100)]

# How the user actually receives money. A student may get an allowance every school day or every week,
# not a monthly paycheck. The plan stores the amount per period and works out the rest.
INCOME_PERIODS = [
    ("monthly", "Every month"),
    ("weekly", "Every week"),
    ("daily", "Every school day"),
]


class BudgetPlan(models.Model):
    """One plan per user. Editing it never touches recorded expenses."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="budget_plan"
    )
    income_period = models.CharField(max_length=7, choices=INCOME_PERIODS, default="monthly")
    income_amount = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal("0.00"),
        validators=[MinValueValidator(Decimal("0"))],
        help_text="How much you receive each period.",
    )
    school_days_per_week = models.PositiveSmallIntegerField(
        default=5, validators=[MinValueValidator(1), MaxValueValidator(7)],
        help_text="Only used when you receive money every school day.",
    )
    needs_pct = models.PositiveSmallIntegerField(default=60, validators=_pct_validators)
    savings_pct = models.PositiveSmallIntegerField(default=20, validators=_pct_validators)
    personal_pct = models.PositiveSmallIntegerField(default=10, validators=_pct_validators)
    daily_pct = models.PositiveSmallIntegerField(default=10, validators=_pct_validators)

    def pct_for(self, bucket):
        return getattr(self, f"{bucket}_pct")

    def income_per_day(self, day):
        """Income that belongs to one calendar day, so any week or month can be added up from it.

        monthly: the amount spread over the days of that month.  weekly: amount / 7.
        daily (school days): amount x school days per week / 7.
        """
        if self.income_period == "weekly":
            return self.income_amount / 7
        if self.income_period == "daily":
            return self.income_amount * self.school_days_per_week / 7
        next_month = date(day.year + (day.month == 12), day.month % 12 + 1, 1)
        return self.income_amount / (next_month - date(day.year, day.month, 1)).days

    @property
    def total_pct(self):
        return sum(self.pct_for(b) for b in BUCKET_KEYS)

    def clean(self):
        if self.total_pct != 100:
            raise ValidationError(
                f"The four percentages must total exactly 100 (they total {self.total_pct})."
            )

    def __str__(self):
        return f"Budget plan of {self.user}"


class MonthlyPlan(models.Model):
    """A budget plan that starts at one month and carries forward until a later plan starts.

    Months before the first MonthlyPlan keep using the user's default BudgetPlan, so old
    months are never re-sliced by a plan made for a later month.
    """

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="monthly_plans")
    month = models.DateField(help_text="First day of the month this plan starts.")
    income_period = models.CharField(max_length=7, choices=INCOME_PERIODS, default="monthly")
    income_amount = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal("0.00"),
        validators=[MinValueValidator(Decimal("0"))],
        help_text="How much you receive each period.",
    )
    school_days_per_week = models.PositiveSmallIntegerField(
        default=5, validators=[MinValueValidator(1), MaxValueValidator(7)],
        help_text="Only used when you receive money every school day.",
    )
    needs_pct = models.PositiveSmallIntegerField(default=60, validators=_pct_validators)
    savings_pct = models.PositiveSmallIntegerField(default=20, validators=_pct_validators)
    personal_pct = models.PositiveSmallIntegerField(default=10, validators=_pct_validators)
    daily_pct = models.PositiveSmallIntegerField(default=10, validators=_pct_validators)

    # Same rules as BudgetPlan, so they are shared instead of copied.
    pct_for = BudgetPlan.pct_for
    income_per_day = BudgetPlan.income_per_day
    total_pct = BudgetPlan.total_pct
    clean = BudgetPlan.clean

    class Meta:
        ordering = ["-month"]
        constraints = [
            models.UniqueConstraint(fields=["user", "month"], name="unique_plan_per_month"),
        ]

    def __str__(self):
        return f"Plan of {self.user} from {self.month:%Y-%m}"


class Category(models.Model):
    """Owner-defined category that sits under one of the four fixed buckets."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="categories")
    bucket = models.CharField(max_length=10, choices=BUCKETS)
    name = models.CharField(max_length=60)

    class Meta:
        ordering = ["bucket", "name"]
        verbose_name_plural = "categories"
        constraints = [
            models.UniqueConstraint(fields=["user", "bucket", "name"], name="unique_category_per_bucket"),
        ]

    def __str__(self):
        return f"{self.name} ({BUCKET_LABELS[self.bucket]})"


class Expense(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="expenses")
    # PROTECT: a category that still has expenses cannot be deleted, so no record is lost.
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name="expenses")
    description = models.CharField(max_length=120)
    amount = models.DecimalField(
        max_digits=12, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))]
    )
    date = models.DateField(default=timezone.localdate)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-date", "-id"]

    @property
    def bucket(self):
        return self.category.bucket

    def __str__(self):
        return f"{self.date} {self.description} ₱{self.amount}"
