from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import User

from .models import BUCKET_KEYS, Category, Expense, MonthlyPlan


class RegisterForm(UserCreationForm):
    email = forms.EmailField(help_text="Used only to reset your password if you forget it.")

    class Meta:
        model = User
        fields = ("username", "email")

    def clean_email(self):
        email = self.cleaned_data["email"].strip()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("An account with this email already exists.")
        return email


class ProfileForm(forms.ModelForm):
    """The only thing a user can change about their profile is the email used for password reset."""

    email = forms.EmailField(help_text="Used only to reset your password if you forget it.")

    class Meta:
        model = User
        fields = ("email",)

    def clean_email(self):
        email = self.cleaned_data["email"].strip()
        if User.objects.filter(email__iexact=email).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("An account with this email already exists.")
        return email


class BudgetPlanForm(forms.ModelForm):
    class Meta:
        model = MonthlyPlan
        fields = ["income_period", "income_amount", "school_days_per_week",
                  "needs_pct", "savings_pct", "personal_pct", "daily_pct"]
        labels = {
            "income_period": "How do you get your money?",
            "income_amount": "Amount you get each time (₱)",
            "school_days_per_week": "School days per week",
            "needs_pct": "Needs %",
            "savings_pct": "Savings %",
            "personal_pct": "Personal %",
            "daily_pct": "Daily expenses %",
        }

    def clean(self):
        data = super().clean()
        pcts = [data.get(f"{b}_pct") for b in BUCKET_KEYS]
        if None not in pcts and sum(pcts) != 100:
            raise forms.ValidationError(
                f"The four percentages must total exactly 100 (they total {sum(pcts)})."
            )
        return data


class CategoryForm(forms.ModelForm):
    class Meta:
        model = Category
        fields = ["bucket", "name"]

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user

    def clean_name(self):
        return self.cleaned_data["name"].strip()

    def clean(self):
        data = super().clean()
        bucket, name = data.get("bucket"), data.get("name")
        if bucket and name:
            dupes = Category.objects.filter(user=self.user, bucket=bucket, name__iexact=name)
            if self.instance.pk:
                dupes = dupes.exclude(pk=self.instance.pk)
            if dupes.exists():
                raise forms.ValidationError("You already have that category under this bucket.")
        return data

    def save(self, commit=True):
        obj = super().save(commit=False)
        obj.user = self.user
        if commit:
            obj.save()
        return obj


class ExpenseForm(forms.ModelForm):
    class Meta:
        model = Expense
        fields = ["date", "category", "description", "amount"]
        widgets = {"date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")}

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        # Only the owner's own categories can be chosen.
        self.fields["category"].queryset = Category.objects.filter(user=user)
        self.fields["category"].empty_label = "Choose a category"

    def save(self, commit=True):
        obj = super().save(commit=False)
        obj.user = self.user
        if commit:
            obj.save()
        return obj
