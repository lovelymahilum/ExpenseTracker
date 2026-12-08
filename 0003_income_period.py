import django.core.validators
from decimal import Decimal
from django.db import migrations, models


class Migration(migrations.Migration):
    """Students may get money every school day or every week, not only every month.

    monthly_income becomes income_amount (the amount per period). Existing plans keep their value and
    stay "monthly", so nothing changes for accounts that already exist.
    """

    dependencies = [
        ("tracker", "0002_monthlyplan"),
    ]

    operations = [
        migrations.RenameField(model_name="budgetplan", old_name="monthly_income", new_name="income_amount"),
        migrations.RenameField(model_name="monthlyplan", old_name="monthly_income", new_name="income_amount"),
        migrations.AlterField(
            model_name="budgetplan", name="income_amount",
            field=models.DecimalField(decimal_places=2, default=Decimal("0.00"), help_text="How much you receive each period.", max_digits=12, validators=[django.core.validators.MinValueValidator(Decimal("0"))]),
        ),
        migrations.AlterField(
            model_name="monthlyplan", name="income_amount",
            field=models.DecimalField(decimal_places=2, default=Decimal("0.00"), help_text="How much you receive each period.", max_digits=12, validators=[django.core.validators.MinValueValidator(Decimal("0"))]),
        ),
        migrations.AddField(
            model_name="budgetplan", name="income_period",
            field=models.CharField(choices=[("monthly", "Every month"), ("weekly", "Every week"), ("daily", "Every school day")], default="monthly", max_length=7),
        ),
        migrations.AddField(
            model_name="monthlyplan", name="income_period",
            field=models.CharField(choices=[("monthly", "Every month"), ("weekly", "Every week"), ("daily", "Every school day")], default="monthly", max_length=7),
        ),
        migrations.AddField(
            model_name="budgetplan", name="school_days_per_week",
            field=models.PositiveSmallIntegerField(default=5, help_text="Only used when you receive money every school day.", validators=[django.core.validators.MinValueValidator(1), django.core.validators.MaxValueValidator(7)]),
        ),
        migrations.AddField(
            model_name="monthlyplan", name="school_days_per_week",
            field=models.PositiveSmallIntegerField(default=5, help_text="Only used when you receive money every school day.", validators=[django.core.validators.MinValueValidator(1), django.core.validators.MaxValueValidator(7)]),
        ),
    ]
