"""Админка для пользователей, токенов подтверждения и контактов."""

from django import forms
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin
from django.contrib.auth.forms import ReadOnlyPasswordHashField

from accounts.models import ConfirmEmailToken, Contact, User


class UserCreationForm(forms.ModelForm):
    """Создание пользователя в админке с хешированием пароля."""

    password1 = forms.CharField(label="Пароль", widget=forms.PasswordInput)
    password2 = forms.CharField(label="Пароль (повтор)", widget=forms.PasswordInput)

    class Meta:
        model = User
        fields = ("email", "type", "first_name", "last_name", "company", "position")

    def clean_password2(self):
        password1 = self.cleaned_data.get("password1")
        password2 = self.cleaned_data.get("password2")
        if password1 and password1 != password2:
            raise forms.ValidationError("Пароли не совпадают")
        return password2

    def save(self, commit=True):
        user = super().save(commit=False)
        user.set_password(self.cleaned_data["password1"])
        if commit:
            user.save()
        return user


class UserChangeForm(forms.ModelForm):
    """Изменение пользователя: пароль показывается ссылкой на смену."""

    password = ReadOnlyPasswordHashField(
        label="Пароль",
        help_text="Пароли хранятся в хешированном виде; изменить их можно "
        "через <a href=\"../password/\">форму смены пароля</a>.",
    )

    class Meta:
        model = User
        fields = "__all__"


class ContactInline(admin.TabularInline):
    model = Contact
    extra = 0


@admin.register(User)
class UserAdmin(DjangoUserAdmin):
    add_form = UserCreationForm
    form = UserChangeForm
    inlines = (ContactInline,)
    list_display = (
        "email",
        "full_name",
        "type",
        "company",
        "is_active",
        "is_staff",
    )
    list_filter = ("type", "is_active", "is_staff")
    search_fields = ("email", "first_name", "last_name", "company")
    ordering = ("email",)
    fieldsets = (
        (None, {"fields": ("email", "password")}),
        (
            "Личные данные",
            {"fields": ("first_name", "last_name", "company", "position", "type")},
        ),
        ("Статус", {"fields": ("is_active",)}),
        (
            "Права",
            {
                "fields": ("is_staff", "is_superuser", "groups", "user_permissions"),
            },
        ),
        ("Даты", {"fields": ("last_login", "date_joined")}),
    )
    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": (
                    "email",
                    "type",
                    "password1",
                    "password2",
                    "first_name",
                    "last_name",
                ),
            },
        ),
    )
    filter_horizontal = ("groups", "user_permissions")

    @admin.display(description="ФИО", ordering="first_name")
    def full_name(self, obj):
        return obj.get_full_name()


@admin.register(ConfirmEmailToken)
class ConfirmEmailTokenAdmin(admin.ModelAdmin):
    """Токены подтверждения (удобно для ручной проверки в dev-режиме)."""

    list_display = ("user", "created_at", "short_token")
    search_fields = ("user__email", "token")
    readonly_fields = ("user", "token", "created_at")

    @admin.display(description="Токен")
    def short_token(self, obj):
        return f"{obj.token[:16]}…"
