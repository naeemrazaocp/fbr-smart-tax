from django.contrib import admin
from .models import Account, AccountGroup, AccountingPeriod, FiscalYear, JournalEntry, JournalLine


class JournalLineInline(admin.TabularInline):
    model = JournalLine
    extra = 0


@admin.register(JournalEntry)
class JournalEntryAdmin(admin.ModelAdmin):
    list_display = ("entry_number", "tenant", "entry_date", "status", "posted_at")
    list_filter = ("status", "entry_date")
    search_fields = ("entry_number", "narration")
    inlines = [JournalLineInline]
    readonly_fields = ("tenant", "fiscal_year", "period", "entry_number", "entry_date", "narration", "created_by", "created_at", "posted_at", "status")


admin.site.register(AccountGroup)
admin.site.register(Account)
admin.site.register(FiscalYear)
admin.site.register(AccountingPeriod)
