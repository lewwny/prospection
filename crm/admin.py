from django.contrib import admin

from .models import Activity, AIRequest, AppSettings, BlacklistEntry, Draft, Hunt, Mockup, Prospect


class ActivityInline(admin.TabularInline):
    model = Activity
    extra = 0
    fields = ("at", "kind", "label", "text")


@admin.register(Prospect)
class ProspectAdmin(admin.ModelAdmin):
    list_display = ("name", "camp", "job", "city", "dept", "phone", "email", "grade", "score", "status", "next_date")
    list_filter = ("camp", "status", "grade", "sector", "web_kind")
    search_fields = ("name", "legal_name", "city", "phone_e164", "email", "siret", "boss")
    inlines = [ActivityInline]
    list_per_page = 50


@admin.register(Hunt)
class HuntAdmin(admin.ModelAdmin):
    list_display = ("id", "kind", "status", "found", "created", "updated", "skipped", "created_at")
    list_filter = ("kind", "status")


@admin.register(BlacklistEntry)
class BlacklistAdmin(admin.ModelAdmin):
    list_display = ("kind", "value", "label", "reason", "created_at")
    list_filter = ("kind",)
    search_fields = ("value", "label")


@admin.register(Draft)
class DraftAdmin(admin.ModelAdmin):
    list_display = ("prospect", "kind", "author", "created_at", "used_at")
    list_filter = ("kind", "author")


@admin.register(Mockup)
class MockupAdmin(admin.ModelAdmin):
    list_display = ("prospect", "views", "created_at")


@admin.register(AIRequest)
class AIRequestAdmin(admin.ModelAdmin):
    list_display = ("id", "kind", "prospect", "status", "created_at", "done_at")
    list_filter = ("status", "kind")


admin.site.register(AppSettings)
