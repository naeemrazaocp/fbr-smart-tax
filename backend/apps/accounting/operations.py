from datetime import date
from decimal import Decimal, InvalidOperation
from io import BytesIO

from django.db import transaction
from django.db.models import Sum
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.tenants.models import Tenant
from .models import Account, AccountGroup, AccountingAuditEvent, AccountingPeriod, FiscalYear, JournalEntry, JournalLine
from .permissions import CanManageAccounting, IsActiveAccountingMember


ZERO = Decimal("0.00")


def safe_excel_text(value):
    value = "" if value is None else str(value)
    return "'" + value if value.startswith(("=", "+", "-", "@", "\t", "\r")) else value


def tenant_for(tenant_id):
    return get_object_or_404(Tenant, pk=tenant_id, status=Tenant.Status.ACTIVE)


def audit(tenant, actor, action, obj, metadata=None):
    AccountingAuditEvent.objects.create(
        tenant=tenant, actor=actor, action=action,
        object_type=obj.__class__.__name__, object_id=str(obj.pk),
        metadata=metadata or {},
    )


def journal_number(tenant, prefix):
    return f"{prefix}-{timezone.now().strftime('%Y%m%d%H%M%S%f')}"


def period_for_date(fiscal_year, entry_date):
    return get_object_or_404(
        AccountingPeriod, fiscal_year=fiscal_year,
        start_date__lte=entry_date, end_date__gte=entry_date,
        status=AccountingPeriod.Status.OPEN,
    )


class OpeningBalanceView(APIView):
    permission_classes = [CanManageAccounting]

    @transaction.atomic
    def post(self, request, tenant_id):
        tenant = tenant_for(tenant_id)
        year_id = request.data.get("fiscal_year")
        year = get_object_or_404(FiscalYear.objects.select_for_update(), pk=year_id, tenant=tenant)
        if year.status != FiscalYear.Status.OPEN:
            raise ValidationError("Opening balances require an open fiscal year.")
        if JournalEntry.objects.filter(tenant=tenant, fiscal_year=year, entry_kind="opening").exists():
            raise ValidationError("Opening balances have already been recorded for this fiscal year.")
        if JournalEntry.objects.filter(tenant=tenant, fiscal_year=year, status=JournalEntry.Status.POSTED).exists():
            raise ValidationError("Opening balances must be the first posted journal in the fiscal year.")
        if JournalEntry.objects.filter(tenant=tenant, status=JournalEntry.Status.POSTED, entry_date__lt=year.start_date).exists():
            raise ValidationError("Earlier posted activity exists; opening balances cannot be backdated over it.")
        raw_lines = request.data.get("lines")
        if not isinstance(raw_lines, list) or len(raw_lines) < 2:
            raise ValidationError({"lines": "Provide at least two opening balance lines."})
        lines = []
        debit = credit = ZERO
        for index, raw in enumerate(raw_lines):
            if not isinstance(raw, dict):
                raise ValidationError({"lines": {index: "Each opening balance line must be an object."}})
            account_id = raw.get("account")
            account = get_object_or_404(
                Account, pk=account_id, tenant=tenant, is_active=True, allow_posting=True,
            )
            try:
                dr = Decimal(str(raw.get("debit", "0")))
                cr = Decimal(str(raw.get("credit", "0")))
            except (InvalidOperation, TypeError, ValueError):
                raise ValidationError({"lines": {index: "Debit and credit must be valid decimal amounts."}})
            if not dr.is_finite() or not cr.is_finite():
                raise ValidationError({"lines": {index: "Debit and credit must be finite decimal amounts."}})
            if dr.as_tuple().exponent < -2 or cr.as_tuple().exponent < -2:
                raise ValidationError({"lines": {index: "Amounts may contain no more than two decimal places."}})
            if (
                len(dr.as_tuple().digits) > 18 or len(cr.as_tuple().digits) > 18
                or (dr and dr.adjusted() > 15) or (cr and cr.adjusted() > 15)
            ):
                raise ValidationError({"lines": {index: "Amounts exceed the supported 18-digit precision."}})
            if dr < ZERO or cr < ZERO or (dr > ZERO and cr > ZERO) or (dr == ZERO and cr == ZERO):
                raise ValidationError({"lines": {index: "Each opening line must contain one positive debit or credit."}})
            description = raw.get("description", "Opening balance")
            if not isinstance(description, str) or len(description) > 240:
                raise ValidationError({"lines": {index: "Description must be text of at most 240 characters."}})
            lines.append(JournalLine(account=account, debit=dr, credit=cr, description=description))
            debit += dr
            credit += cr
        if debit <= ZERO or debit != credit:
            raise ValidationError("Opening balances must have equal, positive debit and credit totals.")
        period = period_for_date(year, year.start_date)
        entry = JournalEntry.objects.create(
            tenant=tenant, fiscal_year=year, period=period,
            entry_number=journal_number(tenant, "OB"), entry_date=year.start_date,
            narration="Opening balances", created_by=request.user,
            status=JournalEntry.Status.POSTED, posted_at=timezone.now(), entry_kind="opening",
        )
        for line in lines:
            line.entry = entry
        JournalLine.objects.bulk_create(lines)
        audit(tenant, request.user, "opening_balances_posted", entry, {"line_count": len(lines), "total": str(debit)})
        return Response({"journal_id": entry.id, "entry_number": entry.entry_number, "status": entry.status, "total_debit": f"{debit:.2f}", "total_credit": f"{credit:.2f}"}, status=status.HTTP_201_CREATED)


class FiscalYearCloseView(APIView):
    permission_classes = [CanManageAccounting]

    @transaction.atomic
    def post(self, request, tenant_id, fiscal_year_id):
        tenant = tenant_for(tenant_id)
        year = get_object_or_404(FiscalYear.objects.select_for_update(), pk=fiscal_year_id, tenant=tenant)
        if year.status != FiscalYear.Status.OPEN:
            raise ValidationError("This fiscal year is already closed.")
        if JournalEntry.objects.filter(tenant=tenant, fiscal_year=year, status=JournalEntry.Status.DRAFT).exists():
            raise ValidationError("Post or remove all draft journals before closing the fiscal year.")
        retained_id = request.data.get("retained_earnings_account")
        retained = get_object_or_404(Account, pk=retained_id, tenant=tenant, is_active=True, allow_posting=True, account_type=AccountGroup.AccountType.EQUITY)
        period = period_for_date(year, year.end_date)
        totals = JournalLine.objects.filter(
            entry__tenant=tenant, entry__fiscal_year=year, entry__status=JournalEntry.Status.POSTED,
            account__account_type__in=[AccountGroup.AccountType.INCOME, AccountGroup.AccountType.EXPENSE],
        ).values("account_id", "account__account_type").annotate(debit=Sum("debit"), credit=Sum("credit"))
        closing_lines = []
        total_debit = total_credit = ZERO
        for item in totals:
            debit = item["debit"] or ZERO
            credit = item["credit"] or ZERO
            if item["account__account_type"] == AccountGroup.AccountType.INCOME:
                amount = credit - debit
                if amount > ZERO:
                    closing_lines.append(JournalLine(account_id=item["account_id"], debit=amount, description="Close income account"))
                    total_debit += amount
                elif amount < ZERO:
                    closing_lines.append(JournalLine(account_id=item["account_id"], credit=-amount, description="Close income account"))
                    total_credit += -amount
            else:
                amount = debit - credit
                if amount > ZERO:
                    closing_lines.append(JournalLine(account_id=item["account_id"], credit=amount, description="Close expense account"))
                    total_credit += amount
                elif amount < ZERO:
                    closing_lines.append(JournalLine(account_id=item["account_id"], debit=-amount, description="Close expense account"))
                    total_debit += -amount
        if not closing_lines:
            raise ValidationError("There are no income or expense balances to close.")
        net = total_debit - total_credit
        if net > ZERO:
            closing_lines.append(JournalLine(account=retained, credit=net, description="Transfer net loss/profit to retained earnings" if net < ZERO else "Transfer net result to retained earnings"))
            total_credit += net
        elif net < ZERO:
            closing_lines.append(JournalLine(account=retained, debit=-net, description="Transfer net result to retained earnings"))
            total_debit += -net
        if total_debit != total_credit:
            raise ValidationError("Calculated closing journal is not balanced; closing was cancelled.")
        entry = JournalEntry.objects.create(
            tenant=tenant, fiscal_year=year, period=period,
            entry_number=journal_number(tenant, "CLOSE"), entry_date=year.end_date,
            narration=f"Fiscal year closing — {year.name}", created_by=request.user,
            status=JournalEntry.Status.POSTED, posted_at=timezone.now(), entry_kind="closing",
        )
        for line in closing_lines:
            line.entry = entry
        JournalLine.objects.bulk_create(closing_lines)
        year.status = FiscalYear.Status.CLOSED
        year.save(update_fields=["status"])
        for accounting_period in year.periods.filter(status=AccountingPeriod.Status.OPEN):
            accounting_period.status = AccountingPeriod.Status.CLOSED
            accounting_period.save(update_fields=["status"])
        audit(tenant, request.user, "fiscal_year_closed", entry, {"fiscal_year_id": year.id, "retained_earnings_account": retained.id})
        return Response({"fiscal_year_id": year.id, "status": year.status, "closing_journal_id": entry.id, "entry_number": entry.entry_number, "total_debit": f"{total_debit:.2f}", "total_credit": f"{total_credit:.2f}"})


class ReverseJournalView(APIView):
    permission_classes = [CanManageAccounting]

    @transaction.atomic
    def post(self, request, tenant_id, entry_id):
        tenant = tenant_for(tenant_id)
        reversal_date_raw = request.data.get("entry_date")
        from django.utils.dateparse import parse_date
        reversal_date = parse_date(reversal_date_raw) if reversal_date_raw else timezone.localdate()
        if not reversal_date:
            raise ValidationError({"entry_date": "Use YYYY-MM-DD."})
        # Use the same year -> period -> journal lock order as normal posting
        # and fiscal-year closing to avoid close/reversal races and deadlocks.
        year = get_object_or_404(
            FiscalYear.objects.select_for_update(),
            tenant=tenant, status=FiscalYear.Status.OPEN,
            start_date__lte=reversal_date, end_date__gte=reversal_date,
        )
        period = get_object_or_404(
            AccountingPeriod.objects.select_for_update(),
            fiscal_year=year, start_date__lte=reversal_date,
            end_date__gte=reversal_date, status=AccountingPeriod.Status.OPEN,
        )
        original = get_object_or_404(
            JournalEntry.objects.select_for_update().prefetch_related("lines"),
            pk=entry_id, tenant=tenant,
        )
        if original.status != JournalEntry.Status.POSTED:
            raise ValidationError("Only posted journals can be reversed.")
        if original.entry_kind == "reversal" or original.reverses_id:
            raise ValidationError("Reversal journals cannot themselves be reversed; create a correcting journal instead.")
        if reversal_date < original.entry_date:
            raise ValidationError({"entry_date": "A journal cannot be reversed before its original posting date."})
        if hasattr(original, "reversal_entry"):
            raise ValidationError("This journal already has a reversal.")
        reversal = JournalEntry.objects.create(
            tenant=tenant, fiscal_year=year, period=period,
            entry_number=journal_number(tenant, "REV"), entry_date=reversal_date,
            narration=f"Reversal of {original.entry_number}", created_by=request.user,
            status=JournalEntry.Status.POSTED, posted_at=timezone.now(),
            entry_kind="reversal", reverses=original,
        )
        JournalLine.objects.bulk_create([
            JournalLine(entry=reversal, account=line.account, description=f"Reversal: {line.description}"[:240], debit=line.credit, credit=line.debit)
            for line in original.lines.all()
        ])
        audit(tenant, request.user, "journal_reversed", reversal, {"original_journal_id": original.id, "original_entry_number": original.entry_number})
        return Response({"reversal_journal_id": reversal.id, "original_journal_id": original.id, "entry_number": reversal.entry_number, "status": reversal.status})


class AccountingAuditTrailView(APIView):
    permission_classes = [CanManageAccounting]

    def get(self, request, tenant_id):
        tenant = tenant_for(tenant_id)
        qs = AccountingAuditEvent.objects.filter(tenant=tenant).select_related("actor")

        action = request.query_params.get("action", "").strip()
        object_type = request.query_params.get("object_type", "").strip()
        object_id = request.query_params.get("object_id", "").strip()
        start_raw = request.query_params.get("start_date", "").strip()
        end_raw = request.query_params.get("end_date", "").strip()

        if action:
            qs = qs.filter(action=action)
        if object_type:
            qs = qs.filter(object_type=object_type)
        if object_id:
            qs = qs.filter(object_id=object_id)

        if start_raw:
            try:
                start_date = date.fromisoformat(start_raw)
            except ValueError:
                raise ValidationError({"start_date": "Use a valid YYYY-MM-DD date."})
            qs = qs.filter(created_at__date__gte=start_date)
        if end_raw:
            try:
                end_date = date.fromisoformat(end_raw)
            except ValueError:
                raise ValidationError({"end_date": "Use a valid YYYY-MM-DD date."})
            qs = qs.filter(created_at__date__lte=end_date)
        if start_raw and end_raw and start_date > end_date:
            raise ValidationError({"start_date": "start_date cannot be after end_date."})

        try:
            limit = int(request.query_params.get("limit", "50"))
            offset = int(request.query_params.get("offset", "0"))
        except (TypeError, ValueError):
            raise ValidationError("limit and offset must be whole numbers.")
        if limit < 1 or limit > 100:
            raise ValidationError({"limit": "Choose a page size between 1 and 100."})
        if offset < 0:
            raise ValidationError({"offset": "offset cannot be negative."})

        qs = qs.order_by("-created_at", "-id")
        count = qs.count()
        events = qs[offset:offset + limit]
        results = [{
            "id": event.id, "actor": event.actor_id,
            "actor_email": event.actor.email if event.actor else None,
            "action": event.action, "object_type": event.object_type,
            "object_id": event.object_id, "metadata": event.metadata,
            "created_at": event.created_at.isoformat(),
        } for event in events]
        return Response({
            "count": count,
            "limit": limit,
            "offset": offset,
            "results": results,
        })


class AccountingAuditTrailExportView(APIView):
    permission_classes = [CanManageAccounting]

    def get(self, request, tenant_id):
        import csv
        import json

        tenant = tenant_for(tenant_id)
        qs = AccountingAuditEvent.objects.filter(tenant=tenant).select_related("actor")
        action = request.query_params.get("action", "").strip()
        object_type = request.query_params.get("object_type", "").strip()
        object_id = request.query_params.get("object_id", "").strip()
        start_raw = request.query_params.get("start_date", "").strip()
        end_raw = request.query_params.get("end_date", "").strip()

        if action:
            qs = qs.filter(action=action)
        if object_type:
            qs = qs.filter(object_type=object_type)
        if object_id:
            qs = qs.filter(object_id=object_id)
        if start_raw:
            try:
                start_date = date.fromisoformat(start_raw)
            except ValueError:
                raise ValidationError({"start_date": "Use a valid YYYY-MM-DD date."})
            qs = qs.filter(created_at__date__gte=start_date)
        if end_raw:
            try:
                end_date = date.fromisoformat(end_raw)
            except ValueError:
                raise ValidationError({"end_date": "Use a valid YYYY-MM-DD date."})
            qs = qs.filter(created_at__date__lte=end_date)
        if start_raw and end_raw and start_date > end_date:
            raise ValidationError({"start_date": "start_date cannot be after end_date."})

        def safe_cell(value):
            value = "" if value is None else str(value)
            return "'" + value if value.startswith(("=", "+", "-", "@", "\t", "\r")) else value

        response = HttpResponse(content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = 'attachment; filename="accounting-audit-trail.csv"'
        response.write("\ufeff")
        writer = csv.writer(response)
        writer.writerow(["Event ID", "Created At", "Actor Email", "Actor ID", "Action", "Object Type", "Object ID", "Metadata JSON"])
        for event in qs.order_by("-created_at", "-id").iterator():
            writer.writerow([
                event.id, event.created_at.isoformat(),
                safe_cell(event.actor.email if event.actor else ""),
                event.actor_id, safe_cell(event.action), safe_cell(event.object_type),
                safe_cell(event.object_id),
                safe_cell(json.dumps(event.metadata, ensure_ascii=False, sort_keys=True)),
            ])
        return response


class AccountLedgerExportView(APIView):
    permission_classes = [IsActiveAccountingMember]

    def get(self, request, tenant_id, account_id):
        import csv

        tenant = tenant_for(tenant_id)
        account = get_object_or_404(Account, pk=account_id, tenant=tenant)
        start_raw = request.query_params.get("start_date", "").strip()
        end_raw = request.query_params.get("end_date", "").strip()
        try:
            start_date = date.fromisoformat(start_raw) if start_raw else None
            end_date = date.fromisoformat(end_raw) if end_raw else None
        except ValueError:
            raise ValidationError("Dates must be valid calendar dates in YYYY-MM-DD format.")
        if start_date and start_date.isoformat() != start_raw:
            raise ValidationError({"start_date": "Use a valid YYYY-MM-DD date."})
        if end_date and end_date.isoformat() != end_raw:
            raise ValidationError({"end_date": "Use a valid YYYY-MM-DD date."})
        if start_date and end_date and start_date > end_date:
            raise ValidationError({"start_date": "start_date cannot be after end_date."})

        lines = JournalLine.objects.filter(
            account=account,
            entry__tenant=tenant,
            entry__status=JournalEntry.Status.POSTED,
        ).select_related("entry", "account")
        if end_date:
            lines = lines.filter(entry__entry_date__lte=end_date)
        opening = ZERO
        if start_date:
            prior = lines.filter(entry__entry_date__lt=start_date).aggregate(
                debit=Sum("debit"), credit=Sum("credit"),
            )
            opening = (prior["debit"] or ZERO) - (prior["credit"] or ZERO)
            lines = lines.filter(entry__entry_date__gte=start_date)

        def safe_cell(value):
            value = "" if value is None else str(value)
            return "'" + value if value.startswith(("=", "+", "-", "@", "\t", "\r")) else value

        response = HttpResponse(content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = 'attachment; filename="account-ledger.csv"'
        response.write("\ufeff")
        writer = csv.writer(response)
        writer.writerow([
            "Row Type", "Account Code", "Account Name", "Posting Date",
            "Journal Number", "Journal Narration", "Line Description",
            "Debit", "Credit", "Running Balance (Debit Positive)",
        ])
        writer.writerow([
            "OPENING", safe_cell(account.code), safe_cell(account.name), "", "",
            "", "Opening balance before selected period", "", "",
            f"{opening:.2f}",
        ])
        running = opening
        for line in lines.order_by("entry__entry_date", "entry_id", "id").iterator():
            running += line.debit - line.credit
            writer.writerow([
                "TRANSACTION", safe_cell(account.code), safe_cell(account.name),
                line.entry.entry_date.isoformat(), safe_cell(line.entry.entry_number),
                safe_cell(line.entry.narration), safe_cell(line.description),
                f"{line.debit:.2f}", f"{line.credit:.2f}", f"{running:.2f}",
            ])
        return response


class AccountLedgerDocumentExportView(APIView):
    permission_classes = [IsActiveAccountingMember]

    def get(self, request, tenant_id, account_id):
        tenant = tenant_for(tenant_id)
        account = get_object_or_404(Account, pk=account_id, tenant=tenant)
        start_raw = request.query_params.get("start_date", "").strip()
        end_raw = request.query_params.get("end_date", "").strip()
        try:
            start_date = date.fromisoformat(start_raw) if start_raw else None
            end_date = date.fromisoformat(end_raw) if end_raw else None
        except ValueError:
            raise ValidationError("Dates must be valid calendar dates in YYYY-MM-DD format.")
        if start_date and start_date.isoformat() != start_raw:
            raise ValidationError({"start_date": "Use a valid YYYY-MM-DD date."})
        if end_date and end_date.isoformat() != end_raw:
            raise ValidationError({"end_date": "Use a valid YYYY-MM-DD date."})
        if start_date and end_date and start_date > end_date:
            raise ValidationError({"start_date": "start_date cannot be after end_date."})

        lines = JournalLine.objects.filter(
            account=account, entry__tenant=tenant,
            entry__status=JournalEntry.Status.POSTED,
        ).select_related("entry", "account")
        if end_date:
            lines = lines.filter(entry__entry_date__lte=end_date)
        opening = ZERO
        if start_date:
            prior = lines.filter(entry__entry_date__lt=start_date).aggregate(
                debit=Sum("debit"), credit=Sum("credit"),
            )
            opening = (prior["debit"] or ZERO) - (prior["credit"] or ZERO)
            lines = lines.filter(entry__entry_date__gte=start_date)
        rows = []
        running = opening
        total_debit = total_credit = ZERO
        for line in lines.order_by("entry__entry_date", "entry_id", "id").iterator():
            running += line.debit - line.credit
            total_debit += line.debit
            total_credit += line.credit
            rows.append((line.entry.entry_date.isoformat(), line.entry.entry_number,
                         line.entry.narration, line.description, line.debit, line.credit, running))

        def safe_excel_text(value):
            value = "" if value is None else str(value)
            return "'" + value if value.startswith(("=", "+", "-", "@", "\\t", "\\r")) else value

        fmt = request.query_params.get("export_format", "xlsx").lower()
        if fmt == "xlsx":
            from openpyxl import Workbook
            from openpyxl.styles import Font, PatternFill
            from openpyxl.utils import get_column_letter

            workbook = Workbook()
            sheet = workbook.active
            sheet.title = "Account Ledger"
            sheet.append(["Account Code", safe_excel_text(account.code)])
            sheet.append(["Account Name", safe_excel_text(account.name)])
            sheet.append(["Period Start", start_raw or "All available"])
            sheet.append(["Period End", end_raw or "All available"])
            sheet.append([])
            sheet.append(["Row Type", "Posting Date", "Journal Number", "Journal Narration",
                          "Line Description", "Debit", "Credit", "Running Balance (Debit Positive)"])
            sheet.append(["OPENING", "", "", "", "Opening balance before selected period",
                          0, 0, float(opening)])
            for row in rows:
                sheet.append(["TRANSACTION", row[0], safe_excel_text(row[1]), safe_excel_text(row[2]), safe_excel_text(row[3]),
                              float(row[4]), float(row[5]), float(row[6])])
            sheet.append(["TOTAL", "", "", "", "", float(total_debit), float(total_credit), float(running)])
            header_row = 6
            for cell in sheet[header_row]:
                cell.font = Font(bold=True, color="FFFFFF")
                cell.fill = PatternFill("solid", fgColor="183153")
            for cell in sheet[sheet.max_row]:
                cell.font = Font(bold=True)
            for row_index in range(7, sheet.max_row + 1):
                for col_index in range(6, 9):
                    sheet.cell(row_index, col_index).number_format = '#,##0.00;[Red](#,##0.00)'
            widths = [16, 14, 22, 32, 32, 16, 16, 28]
            for index, width in enumerate(widths, 1):
                sheet.column_dimensions[get_column_letter(index)].width = width
            sheet.freeze_panes = "A7"
            sheet.auto_filter.ref = f"A6:H{sheet.max_row - 1}"
            output = BytesIO()
            workbook.save(output)
            response = HttpResponse(output.getvalue(), content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
            response["Content-Disposition"] = 'attachment; filename="account-ledger.xlsx"'
            return response

        if fmt == "pdf":
            from reportlab.lib import colors
            from reportlab.lib.pagesizes import A4, landscape
            from reportlab.lib.styles import getSampleStyleSheet
            from reportlab.lib.units import mm
            from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
            from xml.sax.saxutils import escape

            output = BytesIO()
            doc = SimpleDocTemplate(output, pagesize=landscape(A4),
                                    rightMargin=12*mm, leftMargin=12*mm,
                                    topMargin=12*mm, bottomMargin=12*mm)
            styles = getSampleStyleSheet()
            story = [
                Paragraph("Account Ledger", styles["Title"]),
                Paragraph(f"<b>{escape(str(account.code))} — {escape(str(account.name))}</b>", styles["Normal"]),
                Paragraph(f"Period: {start_raw or 'All available'} to {end_raw or 'All available'}", styles["Normal"]),
                Spacer(1, 6*mm),
            ]
            data = [["Row Type", "Date", "Journal", "Narration / Description",
                     "Debit", "Credit", "Running Balance"]]
            data.append(["OPENING", "", "", "Opening balance before selected period",
                         "—", "—", f"{opening:,.2f}"])
            for row in rows:
                description = " — ".join(part for part in (row[2], row[3]) if part)
                data.append(["TRANSACTION", row[0], row[1], Paragraph(escape(description[:500]), styles["BodyText"]),
                             f"{row[4]:,.2f}", f"{row[5]:,.2f}", f"{row[6]:,.2f}"])
            data.append(["TOTAL", "", "", "Period movement",
                         f"{total_debit:,.2f}", f"{total_credit:,.2f}", f"{running:,.2f}"])
            table = Table(data, repeatRows=1, colWidths=[22*mm, 23*mm, 30*mm, 85*mm, 25*mm, 25*mm, 30*mm])
            table.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#183153")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("GRID", (0, 0), (-1, -1), 0.35, colors.grey),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTNAME", (0, 1), (-1, 1), "Helvetica-Bold"),
                ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
                ("ALIGN", (4, 1), (-1, -1), "RIGHT"),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("ROWBACKGROUNDS", (0, 1), (-1, -2), [colors.white, colors.HexColor("#F3F6FA")]),
            ]))
            story.append(table)
            story.append(Spacer(1, 4*mm))
            story.append(Paragraph("Read-only report. Draft journals are excluded. Balances are debit-positive / credit-negative.", styles["Italic"]))
            doc.build(story)
            response = HttpResponse(output.getvalue(), content_type="application/pdf")
            response["Content-Disposition"] = 'attachment; filename="account-ledger.pdf"'
            return response

        raise ValidationError("format must be xlsx or pdf.")


class GeneralLedgerExportView(APIView):
    permission_classes = [IsActiveAccountingMember]

    def get(self, request, tenant_id):
        import csv

        tenant = tenant_for(tenant_id)
        start_raw = request.query_params.get("start_date", "").strip()
        end_raw = request.query_params.get("end_date", "").strip()
        try:
            start_date = date.fromisoformat(start_raw) if start_raw else None
            end_date = date.fromisoformat(end_raw) if end_raw else None
        except ValueError:
            raise ValidationError("Dates must be valid calendar dates in YYYY-MM-DD format.")
        if start_date and start_date.isoformat() != start_raw:
            raise ValidationError({"start_date": "Use a valid YYYY-MM-DD date."})
        if end_date and end_date.isoformat() != end_raw:
            raise ValidationError({"end_date": "Use a valid YYYY-MM-DD date."})
        if start_date and end_date and start_date > end_date:
            raise ValidationError({"start_date": "start_date cannot be after end_date."})

        lines = JournalLine.objects.filter(
            entry__tenant=tenant,
            entry__status=JournalEntry.Status.POSTED,
        ).select_related("entry", "account")
        if start_date:
            lines = lines.filter(entry__entry_date__gte=start_date)
        if end_date:
            lines = lines.filter(entry__entry_date__lte=end_date)

        def safe_cell(value):
            value = "" if value is None else str(value)
            return "'" + value if value.startswith(("=", "+", "-", "@", "\t", "\r")) else value

        response = HttpResponse(content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = 'attachment; filename="general-ledger.csv"'
        response.write("\\ufeff")
        writer = csv.writer(response)
        writer.writerow([
            "Posting Date", "Journal Number", "Account Code", "Account Name",
            "Journal Narration", "Line Description", "Debit", "Credit",
        ])
        for line in lines.order_by("entry__entry_date", "entry_id", "id").iterator():
            writer.writerow([
                line.entry.entry_date.isoformat(),
                safe_cell(line.entry.entry_number),
                safe_cell(line.account.code),
                safe_cell(line.account.name),
                safe_cell(line.entry.narration),
                safe_cell(line.description),
                f"{line.debit:.2f}",
                f"{line.credit:.2f}",
            ])
        return response


class GeneralLedgerDocumentExportView(APIView):
    permission_classes = [IsActiveAccountingMember]

    def get(self, request, tenant_id):
        tenant = tenant_for(tenant_id)
        start_raw = request.query_params.get("start_date", "").strip()
        end_raw = request.query_params.get("end_date", "").strip()
        try:
            start_date = date.fromisoformat(start_raw) if start_raw else None
            end_date = date.fromisoformat(end_raw) if end_raw else None
        except ValueError:
            raise ValidationError("Dates must be valid calendar dates in YYYY-MM-DD format.")
        if start_date and start_date.isoformat() != start_raw:
            raise ValidationError({"start_date": "Use a valid YYYY-MM-DD date."})
        if end_date and end_date.isoformat() != end_raw:
            raise ValidationError({"end_date": "Use a valid YYYY-MM-DD date."})
        if start_date and end_date and start_date > end_date:
            raise ValidationError({"start_date": "start_date cannot be after end_date."})

        lines = JournalLine.objects.filter(
            entry__tenant=tenant, entry__status=JournalEntry.Status.POSTED,
        ).select_related("entry", "account")
        if start_date:
            lines = lines.filter(entry__entry_date__gte=start_date)
        if end_date:
            lines = lines.filter(entry__entry_date__lte=end_date)
        rows = list(lines.order_by("entry__entry_date", "entry_id", "id").iterator())
        total_debit = sum((line.debit for line in rows), ZERO)
        total_credit = sum((line.credit for line in rows), ZERO)
        fmt = request.query_params.get("export_format", "xlsx").lower()

        def safe_text(value):
            value = "" if value is None else str(value)
            return "'" + value if value.startswith(("=", "+", "-", "@", "\\t", "\\r")) else value

        if fmt == "xlsx":
            from openpyxl import Workbook
            from openpyxl.styles import Font, PatternFill
            from openpyxl.utils import get_column_letter

            workbook = Workbook()
            sheet = workbook.active
            sheet.title = "General Ledger"
            sheet.append(["Period Start", start_raw or "All available"])
            sheet.append(["Period End", end_raw or "All available"])
            sheet.append([])
            sheet.append(["Posting Date", "Journal Number", "Account Code", "Account Name",
                          "Journal Narration", "Line Description", "Debit", "Credit"])
            for line in rows:
                sheet.append([
                    line.entry.entry_date.isoformat(), safe_text(line.entry.entry_number),
                    safe_text(line.account.code), safe_text(line.account.name),
                    safe_text(line.entry.narration), safe_text(line.description),
                    float(line.debit), float(line.credit),
                ])
            sheet.append(["", "", "", "", "", "TOTAL", float(total_debit), float(total_credit)])
            for cell in sheet[4]:
                cell.font = Font(bold=True, color="FFFFFF")
                cell.fill = PatternFill("solid", fgColor="183153")
            for cell in sheet[sheet.max_row]:
                cell.font = Font(bold=True)
            for row_index in range(5, sheet.max_row + 1):
                for col_index in (7, 8):
                    sheet.cell(row_index, col_index).number_format = '#,##0.00;[Red](#,##0.00)'
            for index, width in enumerate([15, 22, 16, 28, 34, 34, 16, 16], 1):
                sheet.column_dimensions[get_column_letter(index)].width = width
            sheet.freeze_panes = "A5"
            if sheet.max_row > 5:
                sheet.auto_filter.ref = f"A4:H{sheet.max_row - 1}"
            output = BytesIO()
            workbook.save(output)
            response = HttpResponse(output.getvalue(), content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
            response["Content-Disposition"] = 'attachment; filename="general-ledger.xlsx"'
            return response

        if fmt == "pdf":
            from reportlab.lib import colors
            from reportlab.lib.pagesizes import A4, landscape
            from reportlab.lib.styles import getSampleStyleSheet
            from reportlab.lib.units import mm
            from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
            from xml.sax.saxutils import escape

            output = BytesIO()
            doc = SimpleDocTemplate(output, pagesize=landscape(A4),
                                    rightMargin=10*mm, leftMargin=10*mm,
                                    topMargin=10*mm, bottomMargin=10*mm)
            styles = getSampleStyleSheet()
            story = [
                Paragraph("General Ledger", styles["Title"]),
                Paragraph(f"Period: {escape(start_raw or 'All available')} to {escape(end_raw or 'All available')}", styles["Normal"]),
                Spacer(1, 5*mm),
            ]
            data = [["Date", "Journal", "Account", "Account Name", "Narration / Description", "Debit", "Credit"]]
            for line in rows:
                detail = " — ".join(part for part in (line.entry.narration, line.description) if part)
                data.append([
                    line.entry.entry_date.isoformat(), escape(str(line.entry.entry_number)),
                    escape(str(line.account.code)), Paragraph(escape(str(line.account.name)), styles["BodyText"]),
                    Paragraph(escape(detail[:500]), styles["BodyText"]),
                    f"{line.debit:,.2f}", f"{line.credit:,.2f}",
                ])
            data.append(["", "", "", "", "TOTAL", f"{total_debit:,.2f}", f"{total_credit:,.2f}"])
            table = Table(data, repeatRows=1, colWidths=[22*mm, 28*mm, 20*mm, 38*mm, 94*mm, 25*mm, 25*mm])
            table.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#183153")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("GRID", (0, 0), (-1, -1), 0.35, colors.grey),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
                ("ALIGN", (5, 1), (-1, -1), "RIGHT"),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("ROWBACKGROUNDS", (0, 1), (-1, -2), [colors.white, colors.HexColor("#F3F6FA")]),
            ]))
            story.append(table)
            story.append(Spacer(1, 3*mm))
            story.append(Paragraph("Read-only report. Draft journals are excluded.", styles["Italic"]))
            doc.build(story)
            response = HttpResponse(output.getvalue(), content_type="application/pdf")
            response["Content-Disposition"] = 'attachment; filename="general-ledger.pdf"'
            return response

        raise ValidationError("format must be xlsx or pdf.")


class TrialBalanceExportView(APIView):
    permission_classes = [IsActiveAccountingMember]

    def get(self, request, tenant_id):
        tenant = tenant_for(tenant_id)
        accounts = Account.objects.filter(tenant=tenant, is_active=True).order_by("code")
        start_raw = request.query_params.get("start_date", "").strip()
        end_raw = request.query_params.get("end_date", "").strip()
        try:
            start_date = date.fromisoformat(start_raw) if start_raw else None
            end_date = date.fromisoformat(end_raw) if end_raw else None
        except ValueError:
            raise ValidationError("Dates must be valid calendar dates in YYYY-MM-DD format.")
        if start_raw and not start_date:
            raise ValidationError({"start_date": "Use a valid YYYY-MM-DD date."})
        if end_raw and not end_date:
            raise ValidationError({"end_date": "Use a valid YYYY-MM-DD date."})
        if start_date and end_date and start_date > end_date:
            raise ValidationError({"start_date": "start_date cannot be after end_date."})

        rows = []
        for account in accounts:
            lines = JournalLine.objects.filter(
                account=account, entry__tenant=tenant, entry__status=JournalEntry.Status.POSTED,
            )
            if start_date:
                lines = lines.filter(entry__entry_date__gte=start_date)
            if end_date:
                lines = lines.filter(entry__entry_date__lte=end_date)
            totals = lines.aggregate(debit=Sum("debit"), credit=Sum("credit"))
            net = (totals["debit"] or ZERO) - (totals["credit"] or ZERO)
            debit_balance = max(net, ZERO)
            credit_balance = max(-net, ZERO)
            rows.append((account.code, account.name, account.account_type, debit_balance, credit_balance))
        fmt = request.query_params.get("export_format", "xlsx").lower()
        if fmt == "xlsx":
            from openpyxl import Workbook
            workbook = Workbook()
            sheet = workbook.active
            sheet.title = "Trial Balance"
            sheet.append(["Account Code", "Account Name", "Type", "Debit", "Credit"])
            for row in rows:
                sheet.append([safe_excel_text(row[0]), safe_excel_text(row[1]), row[2], float(row[3]), float(row[4])])
            output = BytesIO()
            workbook.save(output)
            response = HttpResponse(output.getvalue(), content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
            response["Content-Disposition"] = 'attachment; filename="trial-balance.xlsx"'
            return response
        if fmt == "pdf":
            from reportlab.lib import colors
            from reportlab.lib.pagesizes import A4, landscape
            from reportlab.platypus import SimpleDocTemplate, Table, TableStyle
            output = BytesIO()
            table_data = [["Account Code", "Account Name", "Type", "Debit", "Credit"]]
            table_data += [[a, b, c, f"{d:.2f}", f"{e:.2f}"] for a, b, c, d, e in rows]
            table_data.append(["", "TOTAL", "", f"{sum((r[3] for r in rows), ZERO):.2f}", f"{sum((r[4] for r in rows), ZERO):.2f}"])
            doc = SimpleDocTemplate(output, pagesize=landscape(A4))
            table = Table(table_data, repeatRows=1)
            table.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#183153")), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white), ("GRID", (0, 0), (-1, -1), 0.4, colors.grey), ("ALIGN", (3, 1), (-1, -1), "RIGHT")]))
            doc.build([table])
            response = HttpResponse(output.getvalue(), content_type="application/pdf")
            response["Content-Disposition"] = 'attachment; filename="trial-balance.pdf"'
            return response
        raise ValidationError("format must be xlsx or pdf.")


class TrialBalanceMovementExportView(APIView):
    """Export the tenant's opening, period movement and closing Trial Balance."""
    permission_classes = [IsActiveAccountingMember]

    def get(self, request, tenant_id):
        tenant = tenant_for(tenant_id)
        start_raw = request.query_params.get("start_date", "").strip()
        end_raw = request.query_params.get("end_date", "").strip()
        try:
            start_date = date.fromisoformat(start_raw) if start_raw else None
            end_date = date.fromisoformat(end_raw) if end_raw else None
        except ValueError:
            raise ValidationError("Dates must be valid calendar dates in YYYY-MM-DD format.")
        if not start_date or not end_date:
            raise ValidationError("Both start_date and end_date are required for Trial Balance Movement exports.")
        if start_date.isoformat() != start_raw or end_date.isoformat() != end_raw:
            raise ValidationError("Dates must use YYYY-MM-DD format.")
        if start_date > end_date:
            raise ValidationError({"start_date": "start_date cannot be after end_date."})

        accounts = Account.objects.filter(tenant=tenant, is_active=True).order_by("code")
        rows = []
        totals = [ZERO, ZERO, ZERO, ZERO, ZERO, ZERO]
        for account in accounts:
            opening = JournalLine.objects.filter(
                account=account, entry__tenant=tenant,
                entry__status=JournalEntry.Status.POSTED,
                entry__entry_date__lt=start_date,
            ).aggregate(debit=Sum("debit"), credit=Sum("credit"))
            period = JournalLine.objects.filter(
                account=account, entry__tenant=tenant,
                entry__status=JournalEntry.Status.POSTED,
                entry__entry_date__gte=start_date,
                entry__entry_date__lte=end_date,
            ).aggregate(debit=Sum("debit"), credit=Sum("credit"))
            opening_net = (opening["debit"] or ZERO) - (opening["credit"] or ZERO)
            period_debit, period_credit = period["debit"] or ZERO, period["credit"] or ZERO
            closing_net = opening_net + period_debit - period_credit
            values = (
                max(opening_net, ZERO), max(-opening_net, ZERO),
                period_debit, period_credit,
                max(closing_net, ZERO), max(-closing_net, ZERO),
            )
            totals = [total + value for total, value in zip(totals, values)]
            rows.append((account.code, account.name, account.account_type, *values))

        fmt = request.query_params.get("export_format", "xlsx").lower()
        headers = ["Account Code", "Account Name", "Type", "Opening Debit", "Opening Credit",
                   "Period Debit", "Period Credit", "Closing Debit", "Closing Credit"]
        if fmt == "xlsx":
            from openpyxl import Workbook
            from openpyxl.styles import Font, PatternFill
            from openpyxl.utils import get_column_letter
            workbook = Workbook()
            sheet = workbook.active
            sheet.title = "TB Movement"
            sheet.append(["Trial Balance Movement", f"{start_raw} to {end_raw}"])
            sheet.append(headers)
            for row in rows:
                sheet.append([safe_excel_text(row[0]), safe_excel_text(row[1]), row[2], *[float(value) for value in row[3:]]])
            sheet.append(["", "TOTAL", "", *[float(value) for value in totals]])
            sheet.freeze_panes = "A3"
            for cell in sheet[2]:
                cell.font = Font(bold=True, color="FFFFFF")
                cell.fill = PatternFill("solid", fgColor="183153")
            for cell in sheet[sheet.max_row]:
                cell.font = Font(bold=True)
            for row in sheet.iter_rows(min_row=3, min_col=4):
                for cell in row:
                    cell.number_format = '#,##0.00;[Red](#,##0.00)'
            for column in sheet.columns:
                letter = get_column_letter(column[0].column)
                sheet.column_dimensions[letter].width = min(max(max(len(str(cell.value or "")) for cell in column) + 2, 14), 42)
            output = BytesIO()
            workbook.save(output)
            response = HttpResponse(output.getvalue(), content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
            response["Content-Disposition"] = 'attachment; filename="trial-balance-movement.xlsx"'
            return response
        if fmt == "pdf":
            from reportlab.lib import colors
            from reportlab.lib.pagesizes import A3, landscape
            from reportlab.lib.styles import getSampleStyleSheet
            from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
            output = BytesIO()
            data = [[Paragraph(str(value), getSampleStyleSheet()["BodyText"]) for value in headers]]
            data.extend([[str(row[0]), str(row[1]), str(row[2]), *[f"{value:.2f}" for value in row[3:]]] for row in rows])
            data.append(["", "TOTAL", "", *[f"{value:.2f}" for value in totals]])
            doc = SimpleDocTemplate(output, pagesize=landscape(A3), leftMargin=18, rightMargin=18)
            table = Table(data, repeatRows=1, colWidths=[75, 110, 65, 90, 90, 90, 90, 90, 90])
            table.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#183153")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("GRID", (0, 0), (-1, -1), 0.35, colors.grey),
                ("ALIGN", (3, 1), (-1, -1), "RIGHT"),
                ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 7),
            ]))
            doc.build([Paragraph(f"Trial Balance Movement: {start_raw} to {end_raw}", getSampleStyleSheet()["Title"]), Spacer(1, 10), table])
            response = HttpResponse(output.getvalue(), content_type="application/pdf")
            response["Content-Disposition"] = 'attachment; filename="trial-balance-movement.pdf"'
            return response
        raise ValidationError("export_format must be xlsx or pdf.")


class FinancialStatementsDocumentExportView(APIView):
    permission_classes = [IsActiveAccountingMember]

    def get(self, request, tenant_id):
        tenant = tenant_for(tenant_id)
        start_raw = request.query_params.get("start_date", "").strip()
        end_raw = request.query_params.get("end_date", "").strip()
        try:
            start_date = date.fromisoformat(start_raw) if start_raw else None
            end_date = date.fromisoformat(end_raw) if end_raw else None
        except ValueError:
            raise ValidationError("Dates must be valid calendar dates in YYYY-MM-DD format.")
        if not start_date or not end_date:
            raise ValidationError("Both start_date and end_date are required for financial statement exports.")
        if start_date.isoformat() != start_raw or end_date.isoformat() != end_raw:
            raise ValidationError("Dates must use YYYY-MM-DD format.")
        if start_date > end_date:
            raise ValidationError({"start_date": "start_date cannot be after end_date."})

        from .reports import ProfitAndLossView, BalanceSheetView, CashFlowStatementView

        def report_data(view_class, params):
            view = view_class()
            view.kwargs = {"tenant_id": tenant_id}
            return view.get(request, tenant_id).data

        pnl = report_data(ProfitAndLossView, request.query_params)
        balance = report_data(BalanceSheetView, request.query_params)
        cash_flow = report_data(CashFlowStatementView, request.query_params)
        fmt = request.query_params.get("export_format", "xlsx").lower()

        if fmt == "xlsx":
            from openpyxl import Workbook
            from openpyxl.styles import Font, PatternFill
            from openpyxl.utils import get_column_letter

            workbook = Workbook()
            income = workbook.active
            income.title = "Profit and Loss"
            income.append(["Profit & Loss", f"{start_raw} to {end_raw}"])
            income.append([])
            income.append(["Income Account", "Code", "Amount"])
            for row in pnl["income"]:
                income.append([safe_excel_text(row["name"]), safe_excel_text(row["code"]), float(Decimal(row["amount"]))])
            income.append(["Total Income", "", float(Decimal(pnl["total_income"]))])
            income.append([])
            income.append(["Expense Account", "Code", "Amount"])
            for row in pnl["expenses"]:
                income.append([row["name"], row["code"], float(Decimal(row["amount"]))])
            income.append(["Total Expenses", "", float(Decimal(pnl["total_expenses"]))])
            income.append(["Net Profit", "", float(Decimal(pnl["net_profit"]))])

            sheet = workbook.create_sheet("Balance Sheet")
            sheet.append(["Balance Sheet", f"As of {end_raw}"])
            for title, key, total_key in [
                ("Assets", "assets", "total_assets"),
                ("Liabilities", "liabilities", "total_liabilities"),
                ("Equity", "equity", "total_equity"),
            ]:
                sheet.append([])
                sheet.append([title, "Code", "Balance"])
                for row in balance[key]:
                    sheet.append([safe_excel_text(row["name"]), safe_excel_text(row["code"]), float(Decimal(row["balance"]))])
                sheet.append([f"Total {title}", "", float(Decimal(balance[total_key]))])
            sheet.append(["Current and Accumulated Earnings", "", float(Decimal(balance["current_and_accumulated_earnings"]))])
            sheet.append(["Total Liabilities and Equity", "", float(Decimal(balance["total_liabilities_and_equity"]))])
            sheet.append(["Balanced", "", "Yes" if balance["is_balanced"] else "No"])

            cash = workbook.create_sheet("Cash Flow")
            cash.append(["Cash Flow Statement", f"{start_raw} to {end_raw}"])
            cash.append(["Opening Cash and Bank", float(Decimal(cash_flow["opening_cash_and_bank"]))])
            cash.append(["Operating Cash Flow", float(Decimal(cash_flow["operating_cash_flow"]))])
            cash.append(["Investing Cash Flow", float(Decimal(cash_flow["investing_cash_flow"]))])
            cash.append(["Financing Cash Flow", float(Decimal(cash_flow["financing_cash_flow"]))])
            cash.append(["Unclassified Cash Flow", float(Decimal(cash_flow["unclassified_cash_flow"]))])
            cash.append(["Net Change in Cash", float(Decimal(cash_flow["net_change_in_cash"]))])
            cash.append(["Closing Cash and Bank", float(Decimal(cash_flow["closing_cash_and_bank"]))])
            cash.append([])
            cash.append(["Classification Note", cash_flow["classification_note"]])

            for ws in workbook.worksheets:
                ws.freeze_panes = "A3"
                for row in ws.iter_rows():
                    for cell in row:
                        if cell.row in (1, 3) and cell.value is not None:
                            cell.font = Font(bold=True, color="FFFFFF")
                            cell.fill = PatternFill("solid", fgColor="183153")
                        if isinstance(cell.value, (int, float)):
                            cell.number_format = '#,##0.00;[Red](#,##0.00)'
                for column in ws.columns:
                    letter = get_column_letter(column[0].column)
                    width = min(max(max(len(str(cell.value or "")) for cell in column) + 2, 14), 52)
                    ws.column_dimensions[letter].width = width
            output = BytesIO()
            workbook.save(output)
            response = HttpResponse(output.getvalue(), content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
            response["Content-Disposition"] = 'attachment; filename="financial-statements.xlsx"'
            return response

        if fmt == "pdf":
            from reportlab.lib import colors
            from reportlab.lib.pagesizes import A4, landscape
            from reportlab.lib.styles import getSampleStyleSheet
            from reportlab.lib.units import mm
            from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
            from xml.sax.saxutils import escape

            output = BytesIO()
            doc = SimpleDocTemplate(output, pagesize=landscape(A4), rightMargin=12*mm, leftMargin=12*mm, topMargin=12*mm, bottomMargin=12*mm)
            styles = getSampleStyleSheet()
            story = [Paragraph("Financial Statements", styles["Title"]), Paragraph(f"Period: {start_raw} to {end_raw}", styles["Normal"]), Spacer(1, 5*mm)]

            def add_table(title, headers, rows):
                story.append(Paragraph(escape(title), styles["Heading2"]))
                data = [headers] + rows
                table = Table(data, repeatRows=1)
                table.setStyle(TableStyle([
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#183153")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("GRID", (0, 0), (-1, -1), 0.35, colors.grey),
                    ("ALIGN", (1, 1), (-1, -1), "RIGHT"),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F3F6FA")]),
                ]))
                story.append(table)
                story.append(Spacer(1, 4*mm))

            pnl_rows = [["Income", "", ""]]
            pnl_rows += [[escape(r["name"]), escape(r["code"]), f'{Decimal(r["amount"]):,.2f}'] for r in pnl["income"]]
            pnl_rows += [["Total Income", "", f'{Decimal(pnl["total_income"]):,.2f}'], ["Expenses", "", ""]]
            pnl_rows += [[escape(r["name"]), escape(r["code"]), f'{Decimal(r["amount"]):,.2f}'] for r in pnl["expenses"]]
            pnl_rows += [["Total Expenses", "", f'{Decimal(pnl["total_expenses"]):,.2f}'], ["Net Profit", "", f'{Decimal(pnl["net_profit"]):,.2f}']]
            add_table("Profit & Loss", ["Account", "Code", "Amount"], pnl_rows)

            bs_rows = []
            for label, key in [("Assets", "assets"), ("Liabilities", "liabilities"), ("Equity", "equity")]:
                bs_rows.append([label, "", ""])
                bs_rows += [[escape(r["name"]), escape(r["code"]), f'{Decimal(r["balance"]):,.2f}'] for r in balance[key]]
            bs_rows += [["Current and Accumulated Earnings", "", f'{Decimal(balance["current_and_accumulated_earnings"]):,.2f}']]
            bs_rows += [["Total Liabilities and Equity", "", f'{Decimal(balance["total_liabilities_and_equity"]):,.2f}']]
            bs_rows += [["Balance Check", "", "Balanced" if balance["is_balanced"] else "Out of balance"]]
            add_table(f"Balance Sheet — As of {end_raw}", ["Account", "Code", "Balance"], bs_rows)

            cf_rows = [
                ["Opening Cash and Bank", f'{Decimal(cash_flow["opening_cash_and_bank"]):,.2f}'],
                ["Operating Cash Flow", f'{Decimal(cash_flow["operating_cash_flow"]):,.2f}'],
                ["Investing Cash Flow", f'{Decimal(cash_flow["investing_cash_flow"]):,.2f}'],
                ["Financing Cash Flow", f'{Decimal(cash_flow["financing_cash_flow"]):,.2f}'],
                ["Unclassified Cash Flow", f'{Decimal(cash_flow["unclassified_cash_flow"]):,.2f}'],
                ["Net Change in Cash", f'{Decimal(cash_flow["net_change_in_cash"]):,.2f}'],
                ["Closing Cash and Bank", f'{Decimal(cash_flow["closing_cash_and_bank"]):,.2f}'],
            ]
            add_table("Cash Flow", ["Category", "Amount"], cf_rows)
            story.append(Paragraph(escape(cash_flow["classification_note"]), styles["Italic"]))
            story.append(Spacer(1, 3*mm))
            story.append(Paragraph("Read-only management reports. Posted journal entries only; not statutory financial statements.", styles["Italic"]))
            doc.build(story)
            response = HttpResponse(output.getvalue(), content_type="application/pdf")
            response["Content-Disposition"] = 'attachment; filename="financial-statements.pdf"'
            return response

        raise ValidationError("format must be xlsx or pdf.")


class ComparativeTrialBalanceExportView(APIView):
    """Export current and previous cumulative Trial Balance balances."""
    permission_classes = [IsActiveAccountingMember]

    def get(self, request, tenant_id):
        from .reports import ComparativeTrialBalanceView

        view = ComparativeTrialBalanceView()
        view.kwargs = {"tenant_id": tenant_id}
        report = view.get(request, tenant_id).data
        fmt = request.query_params.get("export_format", "xlsx").lower()
        headers = ["Account Code", "Account Name", "Category", "Previous Balance", "Current Balance", "Variance", "Variance %"]
        rows = [
            [row["code"], row["name"], row["category"],
             Decimal(row["previous"]), Decimal(row["current"]), Decimal(row["variance"]),
             row["variance_percent"] if row["variance_percent"] is not None else "N/A"]
            for row in report["accounts"]
        ]
        totals = [
            "TOTAL", "", "",
            Decimal(report["previous_totals"]["debit"]) - Decimal(report["previous_totals"]["credit"]),
            Decimal(report["current_totals"]["debit"]) - Decimal(report["current_totals"]["credit"]),
            (Decimal(report["current_totals"]["debit"]) - Decimal(report["current_totals"]["credit"])) -
            (Decimal(report["previous_totals"]["debit"]) - Decimal(report["previous_totals"]["credit"])),
            "N/A",
        ]

        if fmt == "xlsx":
            from openpyxl import Workbook
            from openpyxl.styles import Font, PatternFill
            from openpyxl.utils import get_column_letter
            workbook = Workbook()
            sheet = workbook.active
            sheet.title = "Comparative TB"
            sheet.append(["Comparative Trial Balance", f'{report["previous_as_of_date"]} vs {report["current_as_of_date"]}'])
            sheet.append(headers)
            for row in rows:
                sheet.append([safe_excel_text(row[0]), safe_excel_text(row[1]), safe_excel_text(row[2]), *[float(v) if isinstance(v, Decimal) else v for v in row[3:]]])
            sheet.append([*totals[:3], *[float(v) if isinstance(v, Decimal) else v for v in totals[3:]]])
            sheet.freeze_panes = "A3"
            for cell in sheet[2]:
                cell.font = Font(bold=True, color="FFFFFF")
                cell.fill = PatternFill("solid", fgColor="183153")
            for cell in sheet[sheet.max_row]:
                cell.font = Font(bold=True)
            for row in sheet.iter_rows(min_row=3, min_col=4, max_col=6):
                for cell in row:
                    cell.number_format = '#,##0.00;[Red](#,##0.00)'
            for column in sheet.columns:
                letter = get_column_letter(column[0].column)
                sheet.column_dimensions[letter].width = min(max(max(len(str(cell.value or "")) for cell in column) + 2, 14), 42)
            output = BytesIO()
            workbook.save(output)
            response = HttpResponse(output.getvalue(), content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
            response["Content-Disposition"] = 'attachment; filename="comparative-trial-balance.xlsx"'
            return response

        if fmt == "pdf":
            from reportlab.lib import colors
            from reportlab.lib.pagesizes import A3, landscape
            from reportlab.lib.styles import getSampleStyleSheet
            from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
            from xml.sax.saxutils import escape
            output = BytesIO()
            data = [[Paragraph(escape(value), getSampleStyleSheet()["BodyText"]) for value in headers]]
            data.extend([
                [str(row[0]), str(row[1]), str(row[2]), *[f"{v:,.2f}" if isinstance(v, Decimal) else str(v) for v in row[3:]]]
                for row in rows
            ])
            data.append([str(totals[0]), "", "", *[f"{v:,.2f}" if isinstance(v, Decimal) else str(v) for v in totals[3:]]])
            doc = SimpleDocTemplate(output, pagesize=landscape(A3), leftMargin=18, rightMargin=18)
            table = Table(data, repeatRows=1)
            table.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#183153")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("GRID", (0, 0), (-1, -1), 0.35, colors.grey),
                ("ALIGN", (3, 1), (-1, -1), "RIGHT"),
                ("FONTSIZE", (0, 0), (-1, -1), 7),
            ]))
            title = f'Comparative Trial Balance: {report["previous_as_of_date"]} vs {report["current_as_of_date"]}'
            doc.build([Paragraph(escape(title), getSampleStyleSheet()["Title"]), Spacer(1, 10), table])
            response = HttpResponse(output.getvalue(), content_type="application/pdf")
            response["Content-Disposition"] = 'attachment; filename="comparative-trial-balance.pdf"'
            return response

        raise ValidationError("export_format must be xlsx or pdf.")


class ComparativeFinancialReportsExportView(APIView):
    """Export comparative Profit & Loss, Balance Sheet, Cash Flow and Trial Balance together."""
    permission_classes = [IsActiveAccountingMember]

    def get(self, request, tenant_id):
        from .reports import ComparativeProfitAndLossView, ComparativeBalanceSheetView, ComparativeCashFlowView, ComparativeTrialBalanceView

        start_raw = request.query_params.get("start_date", "").strip()
        end_raw = request.query_params.get("end_date", "").strip()
        try:
            start_date = date.fromisoformat(start_raw) if start_raw else None
            end_date = date.fromisoformat(end_raw) if end_raw else None
        except ValueError:
            raise ValidationError("Dates must be valid calendar dates in YYYY-MM-DD format.")
        if not start_date or not end_date or start_date.isoformat() != start_raw or end_date.isoformat() != end_raw:
            raise ValidationError("Both start_date and end_date are required in YYYY-MM-DD format.")
        if start_date > end_date:
            raise ValidationError({"start_date": "start_date cannot be after end_date."})

        def get_report(view_class, params):
            view = view_class()
            view.kwargs = {"tenant_id": tenant_id}
            query = request._request.GET.copy()
            query.clear()
            query.update(params)
            original = request._request.GET
            request._request.GET = query
            try:
                return view.get(request, tenant_id).data
            finally:
                request._request.GET = original

        pnl = get_report(ComparativeProfitAndLossView, {"start_date": start_raw, "end_date": end_raw})
        balance = get_report(ComparativeBalanceSheetView, {"as_of_date": end_raw})
        cash = get_report(ComparativeCashFlowView, {"start_date": start_raw, "end_date": end_raw})
        trial_balance = get_report(ComparativeTrialBalanceView, {"start_date": start_raw, "end_date": end_raw})
        fmt = request.query_params.get("export_format", "xlsx").lower()

        def metric_rows(metrics):
            return [[label, Decimal(value["current"]), Decimal(value["previous"]),
                     Decimal(value["variance"]), value["variance_percent"] or "N/A"]
                    for label, value in metrics]

        pnl_rows = metric_rows([
            ("Income", pnl["income"]), ("Expenses", pnl["expenses"]), ("Net Profit", pnl["net_profit"])
        ])
        pnl_rows.extend([[f'{row["code"]} - {row["name"]} ({row["category"]})',
                          Decimal(row["current"]), Decimal(row["previous"]), Decimal(row["variance"]),
                          row["variance_percent"] or "N/A"] for row in pnl["accounts"]])
        balance_rows = metric_rows([
            ("Assets", balance["assets"]), ("Liabilities", balance["liabilities"]), ("Equity", balance["equity"])
        ])
        balance_rows.extend([[f'{row["code"]} - {row["name"]} ({row["category"]})',
                              Decimal(row["current"]), Decimal(row["previous"]), Decimal(row["variance"]),
                              row["variance_percent"] or "N/A"] for row in balance["accounts"]])
        cash_labels = {
            "opening_cash_and_bank": "Opening Cash & Bank", "operating_cash_flow": "Operating Cash Flow",
            "investing_cash_flow": "Investing Cash Flow", "financing_cash_flow": "Financing Cash Flow",
            "unclassified_cash_flow": "Unclassified Cash Flow", "net_change_in_cash": "Net Change in Cash",
            "closing_cash_and_bank": "Closing Cash & Bank",
        }
        cash_rows = metric_rows([(cash_labels[key], value) for key, value in cash["metrics"].items()])
        trial_balance_rows = [[f'{row["code"]} - {row["name"]} ({row["category"]})',
                               Decimal(row["current"]), Decimal(row["previous"]), Decimal(row["variance"]),
                               row["variance_percent"] if row["variance_percent"] is not None else "N/A"]
                              for row in trial_balance["accounts"]]
        trial_balance_rows.extend([
            ["Total Debits", Decimal(trial_balance["current_totals"]["debit"]),
             Decimal(trial_balance["previous_totals"]["debit"]), "N/A", "N/A"],
            ["Total Credits", Decimal(trial_balance["current_totals"]["credit"]),
             Decimal(trial_balance["previous_totals"]["credit"]), "N/A", "N/A"],
        ])
        columns = ["Report Line", "Current", "Previous", "Variance", "Variance %"]

        if fmt == "xlsx":
            from openpyxl import Workbook
            from openpyxl.styles import Font, PatternFill
            from openpyxl.utils import get_column_letter
            workbook = Workbook()
            for index, (name, rows, subtitle) in enumerate([
                ("Profit and Loss", pnl_rows, f'{pnl["current_period"]["start_date"]} to {pnl["current_period"]["end_date"]} vs {pnl["previous_period"]["start_date"]} to {pnl["previous_period"]["end_date"]}'),
                ("Balance Sheet", balance_rows, f'{balance["current_as_of_date"]} vs {balance["previous_as_of_date"]}'),
                ("Cash Flow", cash_rows, f'{cash["current_period"]["start_date"]} to {cash["current_period"]["end_date"]} vs {cash["previous_period"]["start_date"]} to {cash["previous_period"]["end_date"]}'),
                ("Trial Balance", trial_balance_rows, f'{trial_balance["current_as_of_date"]} vs {trial_balance["previous_as_of_date"]}'),
            ]):
                sheet = workbook.active if index == 0 else workbook.create_sheet()
                sheet.title = name
                sheet.append([f"Comparative {name}", subtitle])
                sheet.append(columns)
                for row in rows:
                    sheet.append([safe_excel_text(row[0]), *[float(v) if isinstance(v, Decimal) else v for v in row[1:]]])
                sheet.freeze_panes = "A3"
                for cell in sheet[2]:
                    cell.font = Font(bold=True, color="FFFFFF")
                    cell.fill = PatternFill("solid", fgColor="183153")
                for row in sheet.iter_rows(min_row=3, min_col=2, max_col=4):
                    for cell in row:
                        cell.number_format = '#,##0.00;[Red](#,##0.00)'
                for column in sheet.columns:
                    letter = get_column_letter(column[0].column)
                    sheet.column_dimensions[letter].width = min(max(max(len(str(cell.value or "")) for cell in column) + 2, 14), 48)
            output = BytesIO()
            workbook.save(output)
            response = HttpResponse(output.getvalue(), content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
            response["Content-Disposition"] = 'attachment; filename="comparative-financial-reports.xlsx"'
            return response

        if fmt == "pdf":
            from reportlab.lib import colors
            from reportlab.lib.pagesizes import A3, landscape
            from reportlab.lib.styles import getSampleStyleSheet
            from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
            from xml.sax.saxutils import escape
            output = BytesIO()
            styles = getSampleStyleSheet()
            story = [Paragraph("Comparative Financial Reports", styles["Title"]),
                     Paragraph(f"{start_raw} to {end_raw}", styles["Normal"]), Spacer(1, 12)]
            for name, rows in [("Profit and Loss", pnl_rows), ("Balance Sheet", balance_rows), ("Cash Flow", cash_rows), ("Trial Balance", trial_balance_rows)]:
                data = [[Paragraph(escape(value), styles["BodyText"]) for value in columns]]
                data.extend([
                    [str(row[0]), *[f"{v:,.2f}" if isinstance(v, Decimal) else str(v) for v in row[1:]]]
                    for row in rows
                ])
                table = Table(data, repeatRows=1)
                table.setStyle(TableStyle([
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#183153")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("GRID", (0, 0), (-1, -1), 0.35, colors.grey),
                    ("ALIGN", (1, 1), (-1, -1), "RIGHT"),
                    ("FONTSIZE", (0, 0), (-1, -1), 7),
                ]))
                story.extend([Paragraph(escape(name), styles["Heading2"]), table, Spacer(1, 14)])
            doc = SimpleDocTemplate(output, pagesize=landscape(A3), leftMargin=20, rightMargin=20)
            doc.build(story)
            response = HttpResponse(output.getvalue(), content_type="application/pdf")
            response["Content-Disposition"] = 'attachment; filename="comparative-financial-reports.pdf"'
            return response

        raise ValidationError("export_format must be xlsx or pdf.")


class FinancialKpiTrendExportView(APIView):
    """Export the bounded monthly financial KPI trend for the active tenant."""
    permission_classes = [IsActiveAccountingMember]

    def get(self, request, tenant_id):
        from .reports import FinancialKpiTrendView
        view = FinancialKpiTrendView()
        view.kwargs = {"tenant_id": tenant_id}
        report = view.get(request, tenant_id).data
        headers = [
            "Month", "Period start", "Period end", "Income", "Expenses",
            "Net profit", "Net profit margin %", "Expense to income %",
            "Liabilities to assets %", "Equity to assets %",
            "Return on average assets %",
        ]
        metric_keys = [
            "net_profit_margin", "expense_to_income", "liabilities_to_assets",
            "equity_to_assets", "return_on_average_assets",
        ]
        rows = []
        for period in report["periods"]:
            rows.append([
                period["label"], period["start_date"], period["end_date"],
                *[float(Decimal(period[key])) for key in ("income", "expenses", "net_profit")],
                *[period["metrics"][key] if period["metrics"][key] is not None else "N/A" for key in metric_keys],
            ])
        fmt = request.query_params.get("export_format", "xlsx").lower()
        if fmt == "xlsx":
            from openpyxl import Workbook
            from openpyxl.styles import Font, PatternFill
            from openpyxl.utils import get_column_letter
            workbook = Workbook()
            sheet = workbook.active
            sheet.title = "Monthly KPI Trend"
            sheet.append(["Monthly Financial KPI Trend", f'{report["start_date"]} to {report["end_date"]}'])
            sheet.append(headers)
            for row in rows:
                sheet.append(row)
            for cell in sheet[2]:
                cell.font = Font(bold=True, color="FFFFFF")
                cell.fill = PatternFill("solid", fgColor="183153")
            for row in sheet.iter_rows(min_row=3, max_row=2 + len(rows), min_col=4, max_col=6):
                for cell in row:
                    cell.number_format = '#,##0.00;[Red](#,##0.00)'
            for column in sheet.columns:
                letter = get_column_letter(column[0].column)
                sheet.column_dimensions[letter].width = min(max(max(len(str(cell.value or "")) for cell in column) + 2, 14), 30)
            sheet.freeze_panes = "A3"
            output = BytesIO()
            workbook.save(output)
            response = HttpResponse(output.getvalue(), content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
            response["Content-Disposition"] = 'attachment; filename="monthly-financial-kpi-trend.xlsx"'
            return response
        if fmt == "pdf":
            from reportlab.lib import colors
            from reportlab.lib.pagesizes import A3, landscape
            from reportlab.lib.styles import getSampleStyleSheet
            from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
            from xml.sax.saxutils import escape
            output = BytesIO()
            styles = getSampleStyleSheet()
            data = [[Paragraph(escape(value), styles["BodyText"]) for value in headers]]
            data.extend([[Paragraph(escape(str(value)), styles["BodyText"]) for value in row] for row in rows])
            table = Table(data, repeatRows=1)
            table.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#183153")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("GRID", (0, 0), (-1, -1), 0.35, colors.grey),
                ("FONTSIZE", (0, 0), (-1, -1), 6),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]))
            title = f'Monthly Financial KPI Trend: {report["start_date"]} to {report["end_date"]}'
            SimpleDocTemplate(output, pagesize=landscape(A3), leftMargin=18, rightMargin=18).build([
                Paragraph(escape(title), styles["Title"]), Spacer(1, 10), table,
                Spacer(1, 10), Paragraph("Management indicators based on posted entries. Not a statutory filing.", styles["BodyText"]),
            ])
            response = HttpResponse(output.getvalue(), content_type="application/pdf")
            response["Content-Disposition"] = 'attachment; filename="monthly-financial-kpi-trend.pdf"'
            return response
        raise ValidationError("export_format must be xlsx or pdf.")


class CashFlowTrendExportView(APIView):
    """Export the selected monthly cash-flow trend for the active tenant."""
    permission_classes = [IsActiveAccountingMember]

    def get(self, request, tenant_id):
        from .reports import CashFlowTrendView
        view = CashFlowTrendView()
        view.kwargs = {"tenant_id": tenant_id}
        report = view.get(request, tenant_id).data
        headers = [
            "Month", "Period start", "Period end", "Opening cash and bank",
            "Operating cash flow", "Investing cash flow", "Financing cash flow",
            "Unclassified cash flow", "Net change in cash", "Closing cash and bank",
        ]
        amount_keys = [
            "opening_cash_and_bank", "operating_cash_flow", "investing_cash_flow",
            "financing_cash_flow", "unclassified_cash_flow", "net_change_in_cash",
            "closing_cash_and_bank",
        ]
        rows = []
        for period in report["periods"]:
            rows.append([
                period["label"], period["start_date"], period["end_date"],
                *[float(Decimal(period[key])) for key in amount_keys],
            ])
        fmt = request.query_params.get("export_format", "xlsx").lower()
        if fmt == "xlsx":
            from openpyxl import Workbook
            from openpyxl.styles import Font, PatternFill
            from openpyxl.utils import get_column_letter
            workbook = Workbook()
            sheet = workbook.active
            sheet.title = "Monthly Cash Flow"
            sheet.append(["Monthly Cash Flow Trend", f'{report["start_date"]} to {report["end_date"]}'])
            sheet.append(headers)
            for row in rows:
                sheet.append(row)
            for cell in sheet[2]:
                cell.font = Font(bold=True, color="FFFFFF")
                cell.fill = PatternFill("solid", fgColor="183153")
            for row in sheet.iter_rows(min_row=3, max_row=2 + len(rows), min_col=4, max_col=10):
                for cell in row:
                    cell.number_format = '#,##0.00;[Red](#,##0.00)'
            for column in sheet.columns:
                letter = get_column_letter(column[0].column)
                sheet.column_dimensions[letter].width = min(max(max(len(str(cell.value or "")) for cell in column) + 2, 14), 30)
            sheet.freeze_panes = "A3"
            sheet.append([])
            sheet.append(["Classification note", report["classification_note"]])
            output = BytesIO()
            workbook.save(output)
            response = HttpResponse(output.getvalue(), content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
            response["Content-Disposition"] = 'attachment; filename="monthly-cash-flow-trend.xlsx"'
            return response
        if fmt == "pdf":
            from reportlab.lib import colors
            from reportlab.lib.pagesizes import A3, landscape
            from reportlab.lib.styles import getSampleStyleSheet
            from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
            from xml.sax.saxutils import escape
            output = BytesIO()
            styles = getSampleStyleSheet()
            data = [[Paragraph(escape(value), styles["BodyText"]) for value in headers]]
            data.extend([[Paragraph(escape(str(value)), styles["BodyText"]) for value in row] for row in rows])
            table = Table(data, repeatRows=1, colWidths=[62, 68, 68, 78, 78, 78, 78, 78, 78, 78])
            table.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#183153")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("GRID", (0, 0), (-1, -1), 0.35, colors.grey),
                ("FONTSIZE", (0, 0), (-1, -1), 6),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]))
            title = f'Monthly Cash Flow Trend: {report["start_date"]} to {report["end_date"]}'
            SimpleDocTemplate(output, pagesize=landscape(A3), leftMargin=18, rightMargin=18).build([
                Paragraph(escape(title), styles["Title"]), Spacer(1, 10), table,
                Spacer(1, 10), Paragraph(escape(report["classification_note"]), styles["BodyText"]),
                Paragraph("Posted journal entries only. Management report; not a statutory IAS 7 statement.", styles["BodyText"]),
            ])
            response = HttpResponse(output.getvalue(), content_type="application/pdf")
            response["Content-Disposition"] = 'attachment; filename="monthly-cash-flow-trend.pdf"'
            return response
        raise ValidationError("export_format must be xlsx or pdf.")


class FinancialKpiRatiosExportView(APIView):
    """Export selected-period financial KPI ratios and calculation inputs."""
    permission_classes = [IsActiveAccountingMember]

    def get(self, request, tenant_id):
        from .reports import FinancialKpiRatiosView
        view = FinancialKpiRatiosView()
        view.kwargs = {"tenant_id": tenant_id}
        report = view.get(request, tenant_id).data
        labels = {
            "net_profit_margin": "Net profit margin",
            "expense_to_income": "Expense to income",
            "liabilities_to_assets": "Liabilities to assets",
            "equity_to_assets": "Equity to assets",
            "return_on_average_assets": "Return on average assets",
        }
        rows = []
        for key, label in labels.items():
            metric = report["metrics"][key]
            rows.append([label, metric["numerator"], metric["denominator"],
                         metric["value_percent"] if metric["value_percent"] is not None else "N/A",
                         metric["formula"]])
        totals = report["totals"]
        fmt = request.query_params.get("export_format", "xlsx").lower()
        headers = ["Indicator", "Numerator", "Denominator", "Result %", "Formula"]
        supporting = [
            ("Income", "income"), ("Expenses", "expenses"), ("Net profit", "net_profit"),
            ("Opening assets", "opening_assets"), ("Closing assets", "closing_assets"),
            ("Liabilities", "liabilities"), ("Equity including earnings", "equity_including_earnings"),
        ]
        if fmt == "xlsx":
            from openpyxl import Workbook
            from openpyxl.styles import Font, PatternFill
            from openpyxl.utils import get_column_letter
            workbook = Workbook()
            sheet = workbook.active
            sheet.title = "Financial KPIs"
            sheet.append(["Financial KPI Ratios", f'{report["period"]["start_date"]} to {report["period"]["end_date"]}'])
            sheet.append(headers)
            for row in rows:
                sheet.append(row)
            sheet.append([])
            sheet.append(["Supporting total", "Amount"])
            for label, key in supporting:
                sheet.append([label, float(Decimal(totals[key]))])
            for row_num in (2, 9):
                for cell in sheet[row_num]:
                    cell.font = Font(bold=True, color="FFFFFF")
                    cell.fill = PatternFill("solid", fgColor="183153")
            for row in sheet.iter_rows(min_row=3, max_row=7, min_col=2, max_col=3):
                for cell in row:
                    cell.number_format = '#,##0.00;[Red](#,##0.00)'
            for column in sheet.columns:
                letter = get_column_letter(column[0].column)
                sheet.column_dimensions[letter].width = min(max(max(len(str(cell.value or "")) for cell in column) + 2, 14), 58)
            sheet.freeze_panes = "A3"
            output = BytesIO()
            workbook.save(output)
            response = HttpResponse(output.getvalue(), content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
            response["Content-Disposition"] = 'attachment; filename="financial-kpi-ratios.xlsx"'
            return response
        if fmt == "pdf":
            from reportlab.lib import colors
            from reportlab.lib.pagesizes import A4, landscape
            from reportlab.lib.styles import getSampleStyleSheet
            from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
            from xml.sax.saxutils import escape
            output = BytesIO()
            styles = getSampleStyleSheet()
            data = [[Paragraph(escape(value), styles["BodyText"]) for value in headers]]
            data.extend([[Paragraph(escape(str(value)), styles["BodyText"]) for value in row] for row in rows])
            data.append(["Supporting total", "Amount", "", "", ""])
            data.extend([[label, f'{Decimal(totals[key]):,.2f}', "", "", ""] for label, key in supporting])
            table = Table(data, repeatRows=1, colWidths=[125, 85, 85, 65, 330])
            table.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#183153")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("GRID", (0, 0), (-1, -1), 0.35, colors.grey),
                ("FONTSIZE", (0, 0), (-1, -1), 7),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]))
            title = f'Financial KPI Ratios: {report["period"]["start_date"]} to {report["period"]["end_date"]}'
            SimpleDocTemplate(output, pagesize=landscape(A4), leftMargin=18, rightMargin=18).build([
                Paragraph(escape(title), styles["Title"]), Spacer(1, 10), table,
                Spacer(1, 10), Paragraph("Management indicators based on posted entries. Not a statutory filing.", styles["BodyText"]),
            ])
            response = HttpResponse(output.getvalue(), content_type="application/pdf")
            response["Content-Disposition"] = 'attachment; filename="financial-kpi-ratios.pdf"'
            return response
        raise ValidationError("export_format must be xlsx or pdf.")
