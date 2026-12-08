from django.contrib.auth import views as auth_views
from django.urls import path

from . import admin_api, api, views

urlpatterns = [
    # Web pages
    path("", views.dashboard, name="dashboard"),
    path("register/", views.register, name="register"),
    path("login/", auth_views.LoginView.as_view(template_name="tracker/login.html"), name="login"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("profile/", views.profile, name="profile"),
    path("password-change/", views.PasswordChangeFlow.as_view(), name="password_change"),
    path("account/delete/", views.account_delete, name="account_delete"),
    path("forgot-password/", auth_views.PasswordResetView.as_view(
        template_name="tracker/password_reset_form.html",
        email_template_name="tracker/password_reset_email.txt",
        subject_template_name="tracker/password_reset_subject.txt"), name="password_reset"),
    path("forgot-password/sent/", auth_views.PasswordResetDoneView.as_view(
        template_name="tracker/password_reset_done.html"), name="password_reset_done"),
    path("reset/<uidb64>/<token>/", auth_views.PasswordResetConfirmView.as_view(
        template_name="tracker/password_reset_confirm.html"), name="password_reset_confirm"),
    path("reset/done/", auth_views.PasswordResetCompleteView.as_view(
        template_name="tracker/password_reset_complete.html"), name="password_reset_complete"),
    path("budget/", views.budget, name="budget"),
    path("categories/", views.categories, name="categories"),
    path("categories/add/", views.category_add, name="category_add"),
    path("categories/<int:pk>/edit/", views.category_edit, name="category_edit"),
    path("categories/<int:pk>/delete/", views.category_delete, name="category_delete"),
    path("expenses/", views.expense_list, name="expenses"),
    path("expenses/export/", views.expense_export, name="expense_export"),
    path("expenses/add/", views.expense_add, name="expense_add"),
    path("expenses/<int:pk>/edit/", views.expense_edit, name="expense_edit"),
    path("expenses/<int:pk>/delete/", views.expense_delete, name="expense_delete"),
    # JSON API for the Tkinter dashboard
    path("api/login/", api.login_view),
    path("api/summary/", api.summary),
    path("api/expenses/", api.expenses),
    path("api/expenses/export/", api.expenses_export),
    path("api/expenses/<int:pk>/", api.expense_detail),
    path("api/budget/", api.budget),
    path("api/categories/", api.categories),
    path("api/categories/<int:pk>/", api.category_detail),
    path("api/profile/", api.profile),
    # Administrator API (staff only), used by admin_dashboard.py
    path("api/admin/overview/", admin_api.overview),
    path("api/admin/users/", admin_api.users),
    path("api/admin/users/<int:pk>/", admin_api.user_detail),
    path("api/admin/users/<int:pk>/reset-link/", admin_api.user_reset_link),
]
