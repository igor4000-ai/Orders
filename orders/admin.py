"""Админка заказов: цветные статусы, накладная в письмах, массовая смена статусов."""

from django.contrib import admin, messages
from django.core.exceptions import ValidationError
from django.utils.html import format_html

from orders.models import Order, OrderItem
from orders.services import change_status

STATUS_COLORS = {
    Order.Status.BASKET: "#9e9e9e",
    Order.Status.NEW: "#f57c00",
    Order.Status.CONFIRMED: "#1976d2",
    Order.Status.ASSEMBLED: "#7b1fa2",
    Order.Status.SENT: "#0097a7",
    Order.Status.DELIVERED: "#2e7d32",
    Order.Status.CANCELED: "#c62828",
}


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0
    fields = ("product_info", "quantity", "total_display")
    readonly_fields = ("total_display",)

    @admin.display(description="Сумма, руб.")
    def total_display(self, obj):
        return str(obj.total) if obj.pk else "—"


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "user",
        "colored_status",
        "contact",
        "created_at",
        "items_count",
        "total_sum_display",
    )
    list_filter = ("status",)
    search_fields = ("id", "user__email")
    list_select_related = ("user", "contact")
    readonly_fields = ("created_at", "updated_at")
    inlines = (OrderItemInline,)
    actions = (
        "make_confirmed",
        "make_assembled",
        "make_sent",
        "make_delivered",
        "make_canceled",
    )

    @admin.display(description="Статус", ordering="status")
    def colored_status(self, obj):
        color = STATUS_COLORS.get(obj.status, "black")
        return format_html(
            '<b style="color: {};">{}</b>', color, obj.get_status_display()
        )

    @admin.display(description="Позиций")
    def items_count(self, obj):
        return obj.items.count()

    @admin.display(description="Сумма, руб.")
    def total_sum_display(self, obj):
        return str(obj.total_sum)

    def _change_status_bulk(self, request, queryset, new_status):
        failed = []
        for order in queryset:
            try:
                change_status(order, new_status)
            except ValidationError as exc:
                failed.append(f"№{order.pk}: {exc.messages[0]}")
        if failed:
            self.message_user(
                request,
                "Не изменены: " + "; ".join(failed[:10]),
                level=messages.ERROR,
            )
        changed = queryset.count() - len(failed)
        if changed:
            status_title = dict(Order.Status.choices)[new_status]
            self.message_user(
                request,
                f"Статус «{status_title}» установлен для {changed} заказов; "
                f"покупатели уведомлены письмами.",
            )

    @admin.action(description="Подтвердить выбранные заказы")
    def make_confirmed(self, request, queryset):
        self._change_status_bulk(request, queryset, Order.Status.CONFIRMED)

    @admin.action(description="Отметить как собранные")
    def make_assembled(self, request, queryset):
        self._change_status_bulk(request, queryset, Order.Status.ASSEMBLED)

    @admin.action(description="Отметить как отправленные")
    def make_sent(self, request, queryset):
        self._change_status_bulk(request, queryset, Order.Status.SENT)

    @admin.action(description="Отметить как доставленные")
    def make_delivered(self, request, queryset):
        self._change_status_bulk(request, queryset, Order.Status.DELIVERED)

    @admin.action(description="Отменить выбранные заказы (товар вернётся на склад)")
    def make_canceled(self, request, queryset):
        self._change_status_bulk(request, queryset, Order.Status.CANCELED)

    def save_model(self, request, obj, form, change):
        """Ручная смена статуса в карточке заказа — та же бизнес-логика."""
        old_status = form.initial.get("status") if change else None
        super().save_model(request, obj, form, change)
        if change and old_status and old_status != obj.status:
            try:
                change_status(obj, obj.status, current_status=old_status)
                messages.info(request, "Статус изменён, покупатель уведомлен письмом.")
            except ValidationError as exc:
                obj.status = old_status
                obj.save(update_fields=["status"])
                messages.error(request, f"Статус не изменён: {exc.messages[0]}")
