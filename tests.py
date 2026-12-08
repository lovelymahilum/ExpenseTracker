import json
import re
from datetime import date
from decimal import Decimal

from django.contrib.auth.models import User
from django.core import mail
from django.test import TestCase
from django.urls import reverse

from . import services
from .forms import BudgetPlanForm, CategoryForm
from .models import Category, Expense, MonthlyPlan


class BudgetRulesTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("owner", password="pass12345!")

    def test_percentages_must_total_100(self):
        form = BudgetPlanForm({"income_amount": "25000", "needs_pct": 60, "savings_pct": 20,
                               "personal_pct": 10, "daily_pct": 9},
                               instance=services.plan_to_edit(self.user, date(2026, 11, 1)))
        self.assertFalse(form.is_valid())

    def test_summary_splits_income_and_flags_over_budget(self):
        plan = services.get_plan(self.user)
        plan.income_amount = Decimal("25000")
        plan.save()
        rent = Category.objects.create(user=self.user, bucket="needs", name="Rent")
        Expense.objects.create(user=self.user, category=rent, description="Rent", amount=Decimal("16000"))
        needs = services.month_summary(self.user)["buckets"][0]
        self.assertEqual(needs["allocated"], Decimal("15000.00"))
        self.assertEqual(needs["remaining"], Decimal("-1000.00"))
        self.assertTrue(needs["over_budget"])

    def test_bad_month_is_rejected(self):
        with self.assertRaises(ValueError):
            services.parse_month("2026-13x")


class CategoryRulesTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("owner", password="pass12345!")

    def test_duplicate_category_in_same_bucket_is_rejected(self):
        Category.objects.create(user=self.user, bucket="needs", name="Food")
        form = CategoryForm({"bucket": "needs", "name": " food "}, user=self.user)
        self.assertFalse(form.is_valid())

    def test_category_with_expenses_cannot_be_deleted(self):
        cat = Category.objects.create(user=self.user, bucket="daily", name="Snacks")
        Expense.objects.create(user=self.user, category=cat, description="Chips", amount=Decimal("20"))
        self.client.force_login(self.user)
        self.client.post(reverse("category_delete", args=[cat.pk]))
        self.assertTrue(Category.objects.filter(pk=cat.pk).exists())


class PrivacyAndAccessTests(TestCase):
    def test_registration_stays_open_for_more_accounts(self):
        User.objects.create_user("first", password="pass12345!")
        self.assertEqual(self.client.get(reverse("register")).status_code, 200)

    def test_each_account_only_sees_its_own_records(self):
        a = User.objects.create_user("a", password="pass12345!")
        b = User.objects.create_user("b", password="pass12345!")
        cat = Category.objects.create(user=a, bucket="needs", name="Rent")
        Expense.objects.create(user=a, category=cat, description="Rent", amount=Decimal("100"))
        self.assertEqual(services.filter_expenses(a).count(), 1)
        self.assertEqual(services.filter_expenses(b).count(), 0)
        self.client.force_login(b)
        self.assertEqual(self.client.get(reverse("expense_edit", args=[a.expenses.first().pk])).status_code, 404)

    def test_pages_require_login(self):
        response = self.client.get(reverse("dashboard"))
        self.assertEqual(response.status_code, 302)

    def test_api_requires_token(self):
        self.assertEqual(self.client.get("/api/summary/").status_code, 401)

    def test_api_login_then_summary(self):
        User.objects.create_user("owner", password="pass12345!")
        token = self.client.post("/api/login/", {"username": "owner", "password": "pass12345!"},
                                 content_type="application/json").json()["token"]
        res = self.client.get("/api/summary/", HTTP_AUTHORIZATION=f"Token {token}")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(len(res.json()["buckets"]), 4)


class ChartAndExportTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("owner", password="pass12345!")
        plan = services.get_plan(self.user)
        plan.income_amount = Decimal("25000")
        plan.save()
        self.cat = Category.objects.create(user=self.user, bucket="needs", name="Rent")
        Expense.objects.create(user=self.user, category=self.cat, description="=SUM(1+1)", amount=Decimal("500"))

    def test_chart_rows_scale_to_biggest_bar(self):
        rows = services.chart_rows(services.month_summary(self.user))
        self.assertEqual(rows[0]["allocated_h"], 100)
        self.assertEqual(len(rows), 4)

    def test_csv_export_is_private_and_safe(self):
        other = User.objects.create_user("other", password="pass12345!")
        self.assertEqual(self.client.get(reverse("expense_export")).status_code, 302)
        self.client.force_login(other)
        self.assertNotIn("Rent", self.client.get(reverse("expense_export")).content.decode("utf-8"))
        self.client.force_login(self.user)
        body = self.client.get(reverse("expense_export")).content.decode("utf-8")
        self.assertIn("'=SUM(1+1)", body)
        self.assertIn("Date,Description", body)


class EditExpenseApiTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("owner", password="pass12345!")
        self.cat = Category.objects.create(user=self.user, bucket="daily", name="Snacks")
        self.exp = Expense.objects.create(user=self.user, category=self.cat, description="Chips", amount=Decimal("20"))
        token = self.client.post("/api/login/", {"username": "owner", "password": "pass12345!"},
                                 content_type="application/json").json()["token"]
        self.auth = {"HTTP_AUTHORIZATION": f"Token {token}"}

    def test_api_can_edit_an_expense(self):
        body = {"date": "2026-11-20", "category": self.cat.pk, "description": "Biscuits", "amount": "35.50"}
        res = self.client.put(f"/api/expenses/{self.exp.pk}/", body, content_type="application/json", **self.auth)
        self.assertEqual(res.status_code, 200)
        self.exp.refresh_from_db()
        self.assertEqual(self.exp.amount, Decimal("35.50"))

    def test_api_cannot_edit_someone_elses_expense(self):
        other = User.objects.create_user("other", password="pass12345!")
        token = self.client.post("/api/login/", {"username": "other", "password": "pass12345!"},
                                 content_type="application/json").json()["token"]
        res = self.client.put(f"/api/expenses/{self.exp.pk}/", {}, content_type="application/json",
                              HTTP_AUTHORIZATION=f"Token {token}")
        self.assertEqual(res.status_code, 404)



class MonthlyPlanTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("owner", password="pass12345!")
        base = services.get_plan(self.user)
        base.income_amount = Decimal("20000")
        base.save()
        self.cat = Category.objects.create(user=self.user, bucket="needs", name="Rent")

    def test_new_plan_does_not_change_earlier_months(self):
        MonthlyPlan.objects.create(user=self.user, month=date(2026, 11, 1), income_amount=Decimal("30000"))
        october = services.month_summary(self.user, "2026-10")
        november = services.month_summary(self.user, "2026-11")
        self.assertEqual(october["income"], Decimal("20000.00"))
        self.assertEqual(november["income"], Decimal("30000.00"))

    def test_plan_carries_forward_to_later_months(self):
        MonthlyPlan.objects.create(user=self.user, month=date(2026, 11, 1), income_amount=Decimal("30000"))
        self.assertEqual(services.month_summary(self.user, "2027-02")["income"], Decimal("30000.00"))
        self.assertEqual(services.month_summary(self.user, "2027-02")["plan_from"], "2026-11")

    def test_budget_page_saves_a_plan_for_the_chosen_month(self):
        self.client.force_login(self.user)
        res = self.client.post(reverse("budget"), {
            "month": "2026-11", "income_amount": "25000", "needs_pct": 50, "savings_pct": 30,
            "personal_pct": 10, "daily_pct": 10})
        self.assertEqual(res.status_code, 302)
        plan = MonthlyPlan.objects.get(user=self.user, month=date(2026, 11, 1))
        self.assertEqual(plan.needs_pct, 50)

    def test_api_budget_month_round_trip(self):
        token = self.client.post("/api/login/", {"username": "owner", "password": "pass12345!"},
                                 content_type="application/json").json()["token"]
        auth = {"HTTP_AUTHORIZATION": f"Token {token}"}
        body = {"month": "2026-12", "income_amount": "40000", "needs_pct": 60, "savings_pct": 20,
                "personal_pct": 10, "daily_pct": 10}
        self.assertEqual(self.client.post("/api/budget/", body, content_type="application/json", **auth).status_code, 200)
        got = self.client.get("/api/budget/?month=2026-12", **auth).json()
        self.assertEqual(got["income_amount"], "40000.00")
        self.assertEqual(self.client.get("/api/budget/?month=2026-10", **auth).json()["income_amount"], "20000.00")


class ForgotPasswordTests(TestCase):
    def test_reset_link_is_emailed_and_sets_a_new_password(self):
        user = User.objects.create_user("owner", email="me@example.com", password="pass12345!")
        self.client.post(reverse("password_reset"), {"email": "me@example.com"})
        self.assertEqual(len(mail.outbox), 1)
        link = re.search(r"http://testserver(\S+)", mail.outbox[0].body).group(1)
        set_url = self.client.get(link, follow=True).redirect_chain[-1][0]
        res = self.client.post(set_url, {"new_password1": "BrandNew#4567", "new_password2": "BrandNew#4567"})
        self.assertRedirects(res, reverse("password_reset_complete"))
        user.refresh_from_db()
        self.assertTrue(user.check_password("BrandNew#4567"))

    def test_unknown_email_sends_nothing_but_looks_the_same(self):
        res = self.client.post(reverse("password_reset"), {"email": "nobody@example.com"})
        self.assertRedirects(res, reverse("password_reset_done"))
        self.assertEqual(len(mail.outbox), 0)

    def test_registration_needs_a_unique_email(self):
        data = {"username": "a", "password1": "Str0ng#Pass123", "password2": "Str0ng#Pass123"}
        self.assertEqual(self.client.post(reverse("register"), data).status_code, 200)  # no email -> form error
        User.objects.create_user("first", email="dup@example.com", password="pass12345!")
        data["email"] = "DUP@example.com"
        self.assertEqual(self.client.post(reverse("register"), data).status_code, 200)  # duplicate -> form error


class ProfileTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("owner", email="me@example.com", password="pass12345!")

    def test_profile_needs_login(self):
        self.assertEqual(self.client.get(reverse("profile")).status_code, 302)

    def test_menu_shows_username_profile_and_logout(self):
        self.client.force_login(self.user)
        page = self.client.get(reverse("dashboard")).content.decode("utf-8")
        self.assertIn("owner", page)
        self.assertIn(reverse("profile"), page)
        self.assertIn(reverse("logout"), page)
        self.assertGreaterEqual(page.count(reverse("expenses")), 2)  # navbar link and the phone menu copy

    def test_user_can_update_email_but_not_take_someone_elses(self):
        User.objects.create_user("other", email="taken@example.com", password="pass12345!")
        self.client.force_login(self.user)
        self.assertEqual(self.client.post(reverse("profile"), {"email": "TAKEN@example.com"}).status_code, 200)
        self.assertEqual(self.client.post(reverse("profile"), {"email": "new@example.com"}).status_code, 302)
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, "new@example.com")


class LoginPayloadTests(TestCase):
    def test_api_login_returns_username_and_email_for_the_desktop_menu(self):
        User.objects.create_user("owner", email="me@example.com", password="pass12345!")
        data = self.client.post("/api/login/", {"username": "owner", "password": "pass12345!"},
                                content_type="application/json").json()
        self.assertEqual((data["username"], data["email"]), ("owner", "me@example.com"))


class ApiCsvExportTests(TestCase):
    def test_api_csv_export_needs_token_and_returns_only_own_rows(self):
        owner = User.objects.create_user("owner", password="pass12345!")
        other = User.objects.create_user("other", password="pass12345!")
        for user, name in ((owner, "Rent"), (other, "Secret")):
            cat = Category.objects.create(user=user, bucket="needs", name=name)
            Expense.objects.create(user=user, category=cat, description=name, amount=Decimal("10"))
        self.assertEqual(self.client.get("/api/expenses/export/").status_code, 401)
        token = self.client.post("/api/login/", {"username": "owner", "password": "pass12345!"},
                                 content_type="application/json").json()["token"]
        res = self.client.get("/api/expenses/export/", HTTP_AUTHORIZATION=f"Token {token}")
        body = res.content.decode("utf-8")
        self.assertEqual(res["Content-Type"], "text/csv; charset=utf-8")
        self.assertIn("Rent", body)
        self.assertNotIn("Secret", body)


class DesktopCategoryAndProfileApiTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("owner", email="me@example.com", password="pass12345!")
        token = self.client.post("/api/login/", {"username": "owner", "password": "pass12345!"},
                                 content_type="application/json").json()["token"]
        self.auth = {"HTTP_AUTHORIZATION": f"Token {token}"}
        self.cat = Category.objects.create(user=self.user, bucket="needs", name="Food")

    def test_rename_category(self):
        res = self.client.put(f"/api/categories/{self.cat.pk}/", {"bucket": "needs", "name": "Groceries"},
                              content_type="application/json", **self.auth)
        self.assertEqual(res.status_code, 200)
        self.cat.refresh_from_db()
        self.assertEqual(self.cat.name, "Groceries")

    def test_delete_blocked_while_category_has_expenses(self):
        Expense.objects.create(user=self.user, category=self.cat, description="Rice", amount=Decimal("50"))
        res = self.client.delete(f"/api/categories/{self.cat.pk}/", **self.auth)
        self.assertEqual(res.status_code, 409)
        self.assertTrue(Category.objects.filter(pk=self.cat.pk).exists())

    def test_delete_empty_category_and_others_cannot_touch_it(self):
        other = User.objects.create_user("other", password="pass12345!")
        token = self.client.post("/api/login/", {"username": "other", "password": "pass12345!"},
                                 content_type="application/json").json()["token"]
        res = self.client.delete(f"/api/categories/{self.cat.pk}/", HTTP_AUTHORIZATION=f"Token {token}")
        self.assertEqual(res.status_code, 404)
        self.assertEqual(self.client.delete(f"/api/categories/{self.cat.pk}/", **self.auth).status_code, 204)

    def test_profile_get_and_email_update(self):
        self.assertEqual(self.client.get("/api/profile/", **self.auth).json()["email"], "me@example.com")
        res = self.client.put("/api/profile/", {"email": "new@example.com"}, content_type="application/json", **self.auth)
        self.assertEqual(res.status_code, 200)
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, "new@example.com")


class AdminApiTests(TestCase):
    """The Tkinter administrative dashboard manages ACCOUNTS only and never sees financial data."""

    def setUp(self):
        self.admin = User.objects.create_user("boss", email="boss@example.com", password="pass12345!", is_staff=True)
        self.user = User.objects.create_user("juan", email="juan@example.com", password="pass12345!")
        cat = Category.objects.create(user=self.user, bucket="needs", name="Secret rent")
        Expense.objects.create(user=self.user, category=cat, description="Private note", amount=Decimal("1234.50"))
        self.boss, self.juan = self.auth("boss"), self.auth("juan")

    def auth(self, name):
        token = self.client.post("/api/login/", {"username": name, "password": "pass12345!"},
                                 content_type="application/json").json()["token"]
        return {"HTTP_AUTHORIZATION": f"Token {token}"}

    def test_login_reports_if_user_is_staff(self):
        for name, expected in (("boss", True), ("juan", False)):
            data = self.client.post("/api/login/", {"username": name, "password": "pass12345!"},
                                    content_type="application/json").json()
            self.assertEqual(data["is_staff"], expected)

    def test_admin_api_refuses_normal_users_and_missing_tokens(self):
        for path in ("/api/admin/overview/", "/api/admin/users/"):
            self.assertEqual(self.client.get(path, **self.juan).status_code, 403)
            self.assertEqual(self.client.get(path).status_code, 401)

    def test_overview_has_account_counts_only(self):
        data = self.client.get("/api/admin/overview/", **self.boss).json()
        self.assertEqual((data["users"], data["active_users"], data["inactive_users"], data["admins"]), (2, 2, 0, 1))
        self.assertEqual(len(data["series"]), 6)
        self.assertEqual(data["series"][-1]["new_accounts"], 2)
        body = json.dumps(data)
        for word in ("amount", "expense", "income", "total", "categor", "1234.50"):
            self.assertNotIn(word, body)

    def test_admin_responses_never_leak_private_data(self):
        for path in ("/api/admin/overview/", "/api/admin/users/", f"/api/admin/users/{self.user.pk}/"):
            body = self.client.get(path, **self.boss).content.decode("utf-8")
            for secret in ("Private note", "Secret rent", "1234.50", "pbkdf2", "password"):
                self.assertNotIn(secret, body)
        juan = next(u for u in self.client.get("/api/admin/users/", **self.boss).json()["users"] if u["username"] == "juan")
        self.assertEqual(set(juan), {"id", "username", "email", "is_active", "is_staff", "date_joined", "last_login"})

    def test_user_search(self):
        users = self.client.get("/api/admin/users/?q=jua", **self.boss).json()["users"]
        self.assertEqual([u["username"] for u in users], ["juan"])

    def test_deactivated_user_cannot_log_in_or_use_old_token(self):
        res = self.client.put(f"/api/admin/users/{self.user.pk}/", {"is_active": False},
                              content_type="application/json", **self.boss)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(self.client.get("/api/summary/", **self.juan).status_code, 401)
        login = self.client.post("/api/login/", {"username": "juan", "password": "pass12345!"},
                                 content_type="application/json")
        self.assertNotEqual(login.status_code, 200)
        self.client.put(f"/api/admin/users/{self.user.pk}/", {"is_active": True}, content_type="application/json", **self.boss)
        self.assertEqual(self.client.get("/api/summary/", **self.juan).status_code, 200)

    def test_admin_cannot_change_own_account_and_cannot_delete_anyone(self):
        own = f"/api/admin/users/{self.admin.pk}/"
        self.assertEqual(self.client.put(own, {"is_active": False}, content_type="application/json", **self.boss).status_code, 400)
        res = self.client.delete(f"/api/admin/users/{self.user.pk}/", **self.boss)
        self.assertEqual(res.status_code, 405)
        self.assertTrue(User.objects.filter(pk=self.user.pk).exists())
        self.assertEqual(Expense.objects.count(), 1)

    def test_reset_link_is_emailed_to_the_user(self):
        res = self.client.post(f"/api/admin/users/{self.user.pk}/reset-link/", **self.boss)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["juan@example.com"])


class AdminCannotReadUserDataTests(TestCase):
    """Being staff gives no access to another account's expenses, categories or budget through the user API."""

    def setUp(self):
        self.admin = User.objects.create_user("boss", password="pass12345!", is_staff=True, is_superuser=True)
        self.user = User.objects.create_user("juan", password="pass12345!")
        self.cat = Category.objects.create(user=self.user, bucket="needs", name="Secret rent")
        self.expense = Expense.objects.create(user=self.user, category=self.cat, description="Private note",
                                              amount=Decimal("1234.50"))
        token = self.client.post("/api/login/", {"username": "boss", "password": "pass12345!"},
                                 content_type="application/json").json()["token"]
        self.boss = {"HTTP_AUTHORIZATION": f"Token {token}"}

    def test_lists_and_csv_hold_none_of_their_data(self):
        for path in ("/api/expenses/", "/api/categories/", "/api/expenses/export/"):
            body = self.client.get(path, **self.boss).content.decode("utf-8")
            for secret in ("Private note", "Secret rent", "1234.50"):
                self.assertNotIn(secret, body)

    def test_cannot_edit_or_delete_their_records(self):
        self.assertEqual(self.client.put(f"/api/expenses/{self.expense.pk}/", {"description": "x"},
                                         content_type="application/json", **self.boss).status_code, 404)
        self.assertEqual(self.client.delete(f"/api/expenses/{self.expense.pk}/", **self.boss).status_code, 404)
        self.assertEqual(self.client.delete(f"/api/categories/{self.cat.pk}/", **self.boss).status_code, 404)
        self.assertTrue(Expense.objects.filter(pk=self.expense.pk).exists())

    def test_summary_describes_only_the_logged_in_admin(self):
        data = self.client.get("/api/summary/", **self.boss).json()
        self.assertEqual((data["income"], data["total_spent"]), ("0.00", "0.00"))


class DashboardChartTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("owner", password="pass12345!")
        cat = Category.objects.create(user=self.user, bucket="needs", name="Rent")
        other = Category.objects.create(user=self.user, bucket="daily", name="Snacks")
        today = date.today().replace(day=1)
        Expense.objects.create(user=self.user, category=cat, description="a", amount=Decimal("300"), date=today)
        Expense.objects.create(user=self.user, category=other, description="b", amount=Decimal("100"), date=today)

    def test_category_breakdown_adds_up_to_100_percent(self):
        data = services.category_breakdown(self.user)
        self.assertEqual(data["total"], Decimal("400"))
        self.assertAlmostEqual(sum(i["pct"] for i in data["items"]), 100.0, places=0)
        self.assertEqual(data["items"][0]["name"], "Rent")

    def test_daily_totals_cover_every_day_of_the_month(self):
        data = services.daily_totals(self.user)
        self.assertEqual(len(data["days"]), data["last"])
        self.assertEqual(data["days"][0]["total"], Decimal("400"))
        self.assertEqual(data["days"][0]["h"], 100)

    def test_dashboard_page_renders_the_new_charts(self):
        self.client.force_login(self.user)
        page = self.client.get(reverse("dashboard")).content.decode("utf-8")
        self.assertIn("Where it went", page)
        self.assertIn("Spending by day", page)

    def test_dashboard_uses_spent_and_explains_savings(self):
        self.client.force_login(self.user)
        page = self.client.get(reverse("dashboard")).content.decode("utf-8")
        for word in ("Planned vs spent", "Spent", "Allocated", "not money lost"):
            self.assertIn(word, page)


class ExpensePaginationTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("owner", password="pass12345!")
        self.cat = Category.objects.create(user=self.user, bucket="needs", name="Rent")
        for i in range(45):
            Expense.objects.create(user=self.user, category=self.cat, description=f"item {i}", amount=Decimal("10.00"))
        self.client.force_login(self.user)

    def test_list_is_split_into_pages_and_total_covers_every_match(self):
        first = self.client.get(reverse("expenses"))
        self.assertEqual(len(first.context["expenses"]), 20)
        self.assertEqual(first.context["page"].paginator.num_pages, 3)
        self.assertEqual(first.context["total"], Decimal("450.00"))  # all 45, not just the 20 shown
        last = self.client.get(reverse("expenses"), {"page": 3})
        self.assertEqual(len(last.context["expenses"]), 5)

    def test_bad_page_numbers_never_crash(self):
        self.assertEqual(self.client.get(reverse("expenses"), {"page": "abc"}).status_code, 200)
        self.assertEqual(self.client.get(reverse("expenses"), {"page": 999}).status_code, 200)

    def test_page_links_keep_the_filters_and_csv_stays_complete(self):
        res = self.client.get(reverse("expenses"), {"q": "item", "page": 2})
        page = res.content.decode("utf-8")
        self.assertIn("q=item&amp;page=3", page)
        self.assertNotIn("page=2&amp;page", page)
        csv_rows = self.client.get(reverse("expense_export"), {"q": "item"}).content.decode("utf-8").strip().splitlines()
        self.assertEqual(len(csv_rows), 46)  # header + all 45 rows


class WebAccountSecurityTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("maria", email="maria@example.com", password="pass12345!")
        self.other = User.objects.create_user("juan", email="juan@example.com", password="pass12345!")
        mine = Category.objects.create(user=self.user, bucket="needs", name="Groceries")
        theirs = Category.objects.create(user=self.other, bucket="needs", name="Rent")
        Expense.objects.create(user=self.user, category=mine, description="Rice", amount=Decimal("250.00"))
        Expense.objects.create(user=self.other, category=theirs, description="Private", amount=Decimal("999.00"))

    def test_both_pages_need_login(self):
        for name in ("password_change", "account_delete"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 302)

    def test_change_password_checks_old_password_and_keeps_user_logged_in(self):
        self.client.force_login(self.user)
        bad = self.client.post(reverse("password_change"), {
            "old_password": "wrong", "new_password1": "Brand-new-pass-77", "new_password2": "Brand-new-pass-77"})
        self.assertEqual(bad.status_code, 200)
        ok = self.client.post(reverse("password_change"), {
            "old_password": "pass12345!", "new_password1": "Brand-new-pass-77", "new_password2": "Brand-new-pass-77"})
        self.assertRedirects(ok, reverse("profile"))
        self.assertEqual(self.client.get(reverse("dashboard")).status_code, 200)  # still logged in
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("Brand-new-pass-77"))

    def test_profile_links_to_both_pages(self):
        self.client.force_login(self.user)
        page = self.client.get(reverse("profile")).content.decode("utf-8")
        self.assertIn(reverse("password_change"), page)
        self.assertIn(reverse("account_delete"), page)

    def test_delete_account_needs_the_right_password(self):
        self.client.force_login(self.user)
        res = self.client.post(reverse("account_delete"), {"password": "wrong"})
        self.assertEqual(res.status_code, 200)
        self.assertTrue(User.objects.filter(username="maria").exists())

    def test_delete_account_removes_only_my_data_and_logs_me_out(self):
        self.client.force_login(self.user)
        res = self.client.post(reverse("account_delete"), {"password": "pass12345!"})
        self.assertRedirects(res, reverse("login"))
        self.assertFalse(User.objects.filter(username="maria").exists())
        self.assertEqual(Expense.objects.filter(description="Rice").count(), 0)
        self.assertEqual(Expense.objects.filter(user=self.other).count(), 1)
        self.assertEqual(Category.objects.filter(user=self.other).count(), 1)
        self.assertEqual(self.client.get(reverse("dashboard")).status_code, 302)  # logged out

    def test_unknown_page_shows_the_friendly_404(self):
        res = self.client.get("/no-such-page/")
        self.assertEqual(res.status_code, 404)
        self.assertContains(res, "Page not found", status_code=404)

    def test_register_page_no_longer_claims_there_is_no_admin(self):
        page = self.client.get(reverse("register")).content.decode("utf-8")
        self.assertNotIn("there is no admin", page)
        self.assertIn("never see your income", page)


class StudentAllowanceTests(TestCase):
    """A student may get money every school day or every week instead of a monthly paycheck."""

    def setUp(self):
        self.user = User.objects.create_user("student", password="pass12345!")
        self.plan = services.get_plan(self.user)

    def set_plan(self, period, amount, days=5):
        self.plan.income_period, self.plan.income_amount, self.plan.school_days_per_week = period, Decimal(amount), days
        self.plan.save()

    def test_weekly_allowance_gives_exactly_that_amount_each_week(self):
        self.set_plan("weekly", "500")
        week = services.week_summary(self.user, date(2026, 11, 4))
        self.assertEqual(week["income"], Decimal("500.00"))
        self.assertEqual(week["buckets"][0]["allocated"], Decimal("300.00"))  # 60% needs

    def test_daily_allowance_adds_up_over_the_school_days_of_a_week(self):
        self.set_plan("daily", "100", days=5)
        self.assertEqual(services.week_summary(self.user, date(2026, 11, 4))["income"], Decimal("500.00"))

    def test_daily_allowance_month_is_scaled_to_the_days_in_the_month(self):
        self.set_plan("daily", "100", days=5)
        november = services.month_summary(self.user, "2026-11")["income"]   # 30 days
        self.assertEqual(november, Decimal("2142.86"))                       # 100 x 5 x 30 / 7

    def test_monthly_plan_still_gives_the_full_amount_in_any_month(self):
        self.set_plan("monthly", "25000")
        for month in ("2026-02", "2026-11", "2026-12"):
            self.assertEqual(services.month_summary(self.user, month)["income"], Decimal("25000.00"))

    def test_week_that_crosses_two_months_uses_each_months_plan(self):
        self.set_plan("weekly", "700")
        MonthlyPlan.objects.create(user=self.user, month=date(2026, 12, 1), income_period="weekly",
                                   income_amount=Decimal("1400"))
        week = services.week_summary(self.user, date(2026, 11, 30))  # Mon Nov 30 .. Sun Dec 6
        self.assertEqual(week["income"], Decimal("1300.00"))          # 1 day of 100 + 6 days of 200

    def test_week_spending_only_counts_that_week(self):
        self.set_plan("weekly", "500")
        cat = Category.objects.create(user=self.user, bucket="daily", name="Baon")
        Expense.objects.create(user=self.user, category=cat, description="a", amount=Decimal("80"), date=date(2026, 11, 4))
        Expense.objects.create(user=self.user, category=cat, description="b", amount=Decimal("999"), date=date(2026, 11, 12))
        week = services.week_summary(self.user, date(2026, 11, 4))
        self.assertEqual(week["total_spent"], Decimal("80.00"))

    def test_budget_page_saves_a_daily_allowance(self):
        self.client.force_login(self.user)
        res = self.client.post(reverse("budget"), {
            "month": "2026-11", "income_period": "daily", "income_amount": "120", "school_days_per_week": 5,
            "needs_pct": 60, "savings_pct": 20, "personal_pct": 10, "daily_pct": 10})
        self.assertEqual(res.status_code, 302)
        plan = MonthlyPlan.objects.get(user=self.user, month=date(2026, 11, 1))
        self.assertEqual((plan.income_period, plan.income_amount, plan.school_days_per_week), ("daily", Decimal("120"), 5))

    def test_school_days_must_be_between_1_and_7(self):
        form = BudgetPlanForm({"income_period": "daily", "income_amount": "100", "school_days_per_week": 9,
                               "needs_pct": 60, "savings_pct": 20, "personal_pct": 10, "daily_pct": 10},
                              instance=services.plan_to_edit(self.user, date(2026, 11, 1)))
        self.assertFalse(form.is_valid())

    def test_dashboard_week_view_renders(self):
        self.set_plan("weekly", "500")
        self.client.force_login(self.user)
        page = self.client.get(reverse("dashboard") + "?view=week&week=2026-11-04").content.decode("utf-8")
        self.assertIn("Left this week", page)
        self.assertIn("Nov 2 – Nov 8, 2026", page)
        self.assertIn("every week", page)
        month_page = self.client.get(reverse("dashboard")).content.decode("utf-8")
        self.assertIn("Left this month", month_page)
