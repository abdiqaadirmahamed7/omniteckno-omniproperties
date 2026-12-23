from decimal import Decimal
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Image, LongTable, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


# Provisional document palette aligned with the current OmniProperties UI.
DARK = colors.HexColor("#101010")
NAVY = colors.HexColor("#153553")
CYAN = colors.HexColor("#00AEEF")
SLATE = colors.HexColor("#475569")
PALE = colors.HexColor("#F1F5F9")
CYAN_PALE = colors.HexColor("#E8F6FC")
BORDER = colors.HexColor("#D8E0E9")
LOGO_PATH = Path(__file__).resolve().parent / "assets" / "branding" / "omniteckno-logo.png"

STATUS_COLORS = {
    "paid": (colors.HexColor("#DCFCE7"), colors.HexColor("#166534")),
    "partially_paid": (colors.HexColor("#DBEAFE"), colors.HexColor("#1D4ED8")),
    "overdue": (colors.HexColor("#FEE2E2"), colors.HexColor("#991B1B")),
    "pending": (colors.HexColor("#FEF3C7"), colors.HexColor("#92400E")),
    "cancelled": (colors.HexColor("#E2E8F0"), colors.HexColor("#475569")),
}


def _text(value):
    """Escape user and database text before passing it to ReportLab's XML parser."""
    return escape("" if value is None else str(value)).replace("\r\n", "\n").replace("\n", "<br/>")


def _money(value):
    amount = Decimal(str(value or "0"))
    return f"${amount:,.2f}"


def _date(value):
    return value.strftime("%b %d, %Y") if value else "-"


def _joined_address(address, city):
    return ", ".join(part for part in (address, city) if part) or "-"


def _styles():
    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(
        name="BrandName", parent=styles["Normal"], fontName="Helvetica-Bold",
        fontSize=13, leading=16, textColor=colors.white, alignment=TA_LEFT,
    ))
    styles.add(ParagraphStyle(
        name="BrandFallback", parent=styles["Normal"], fontName="Helvetica-Bold",
        fontSize=15, leading=18, textColor=colors.white, alignment=TA_LEFT,
    ))
    styles.add(ParagraphStyle(
        name="DocumentTitle", parent=styles["Title"], fontName="Helvetica-Bold",
        fontSize=18, leading=21, alignment=TA_RIGHT, textColor=colors.white, spaceAfter=4,
    ))
    styles.add(ParagraphStyle(
        name="DocumentMeta", parent=styles["Normal"], fontName="Helvetica",
        fontSize=8.5, leading=12, alignment=TA_RIGHT, textColor=colors.white,
        wordWrap="CJK",
    ))
    styles.add(ParagraphStyle(
        name="SectionLabel", parent=styles["Heading2"], fontName="Helvetica-Bold",
        fontSize=10, leading=13, textColor=NAVY, spaceBefore=5, spaceAfter=6,
    ))
    styles.add(ParagraphStyle(
        name="BodySmall", parent=styles["BodyText"], fontName="Helvetica",
        fontSize=9, leading=13, textColor=SLATE, wordWrap="CJK",
    ))
    styles.add(ParagraphStyle(
        name="BodyLabel", parent=styles["BodyText"], fontName="Helvetica-Bold",
        fontSize=8.5, leading=12, textColor=SLATE, wordWrap="CJK",
    ))
    styles.add(ParagraphStyle(
        name="AmountValue", parent=styles["BodyText"], fontName="Helvetica-Bold",
        fontSize=10, leading=14, textColor=NAVY, alignment=TA_RIGHT,
    ))
    styles.add(ParagraphStyle(
        name="TableHeader", parent=styles["BodyText"], fontName="Helvetica-Bold",
        fontSize=8.5, leading=11, textColor=colors.white,
    ))
    styles.add(ParagraphStyle(
        name="StatusBadge", parent=styles["BodyText"], fontName="Helvetica-Bold",
        fontSize=8, leading=10, alignment=TA_RIGHT,
    ))
    styles.add(ParagraphStyle(
        name="ReceiptAmountLabel", parent=styles["Normal"], fontName="Helvetica-Bold",
        fontSize=9, leading=12, textColor=SLATE,
    ))
    styles.add(ParagraphStyle(
        name="ReceiptAmount", parent=styles["Title"], fontName="Helvetica-Bold",
        fontSize=25, leading=30, textColor=NAVY,
    ))
    styles.add(ParagraphStyle(
        name="Footer", parent=styles["Normal"], fontName="Helvetica",
        fontSize=8, leading=10, textColor=SLATE,
    ))
    return styles


def _paragraph(value, style):
    return Paragraph(_text(value), style)


def _document(buffer, title):
    return SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=20 * mm,
        leftMargin=20 * mm,
        topMargin=18 * mm,
        bottomMargin=19 * mm,
        title=title,
        author="OmniProperties",
        pageCompression=1,
    )


def _footer(canvas, document):
    canvas.saveState()
    page_width, _page_height = A4
    canvas.setStrokeColor(BORDER)
    canvas.setLineWidth(0.6)
    canvas.line(20 * mm, 14 * mm, page_width - 20 * mm, 14 * mm)
    canvas.setFont("Helvetica", 8)
    canvas.setFillColor(SLATE)
    canvas.drawString(20 * mm, 9 * mm, "OmniProperties | Financial document")
    canvas.drawRightString(page_width - 20 * mm, 9 * mm, f"Page {document.page}")
    if document.page > 1:
        canvas.setStrokeColor(CYAN)
        canvas.setLineWidth(1.2)
        canvas.line(20 * mm, A4[1] - 11 * mm, page_width - 20 * mm, A4[1] - 11 * mm)
        canvas.setFont("Helvetica-Bold", 8)
        canvas.setFillColor(NAVY)
        canvas.drawString(20 * mm, A4[1] - 8 * mm, "OmniProperties")
    canvas.restoreState()


def _document_meta(reference, issued_date, styles):
    # CJK wrapping allows unusually long identifiers to break within the right column.
    return Paragraph(
        f"<b>{_text(reference)}</b><br/>Issued: {_text(_date(issued_date))}",
        styles["DocumentMeta"],
    )


def _header(document_title, reference, issued_date, styles):
    try:
        if not LOGO_PATH.is_file():
            raise OSError("OmniTeckno logo is unavailable")
        logo = Image(str(LOGO_PATH), width=60 * mm, height=25 * mm, kind="proportional", hAlign="LEFT")
        logo.wrap(60 * mm, 25 * mm)
        brand_cell = Table(
            [[logo], [_paragraph("OmniProperties", styles["BrandName"])]],
            colWidths=[70 * mm],
            hAlign="LEFT",
        )
        brand_cell.setStyle(TableStyle([
            ("LEFTPADDING", (0, 0), (-1, -1), 0),
            ("RIGHTPADDING", (0, 0), (-1, -1), 0),
            ("TOPPADDING", (0, 0), (-1, -1), 0),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 1),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ]))
    except Exception:
        # Keep the documents useful when an asset is missing or unreadable.
        brand_cell = _paragraph("OmniTeckno<br/>OmniProperties", styles["BrandFallback"])

    header = Table([
        [brand_cell, _paragraph(document_title, styles["DocumentTitle"])],
        [_paragraph("Property management", styles["BodySmall"]), _document_meta(reference, issued_date, styles)],
    ], colWidths=[75 * mm, 95 * mm], hAlign="LEFT")
    header.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), DARK),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("ALIGN", (1, 0), (1, -1), "RIGHT"),
        ("LEFTPADDING", (0, 0), (-1, -1), 10),
        ("RIGHTPADDING", (0, 0), (-1, -1), 10),
        ("TOPPADDING", (0, 0), (-1, -1), 8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
        ("LINEBELOW", (0, -1), (-1, -1), 3, CYAN),
    ]))
    return header


def _details_table(rows, styles, *, widths=(38 * mm, 132 * mm)):
    table = LongTable([
        [_paragraph(label, styles["BodyLabel"]), _paragraph(value, styles["BodySmall"])]
        for label, value in rows
    ], colWidths=list(widths), hAlign="LEFT", repeatRows=0, splitByRow=1)
    table.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ("BACKGROUND", (0, 0), (0, -1), PALE),
        ("LINEBELOW", (0, 0), (-1, -1), 0.4, BORDER),
    ]))
    return table


def _status_paragraph(status, styles):
    key = str(status or "pending").lower()
    background, foreground = STATUS_COLORS.get(key, STATUS_COLORS["pending"])
    label = key.replace("_", " ").title()
    paragraph = Paragraph(f'<font color="{foreground.hexval()}"><b>{escape(label)}</b></font>', styles["StatusBadge"])
    paragraph._status_background = background
    return paragraph


def _invoice_amounts(invoice, styles):
    status = _status_paragraph(invoice.status, styles)
    rows = [
        [_paragraph("Description", styles["TableHeader"]), _paragraph("Amount", styles["TableHeader"])],
        [_paragraph(f"Rent: {_date(invoice.period_start)} - {_date(invoice.period_end)}", styles["BodySmall"]), _paragraph(_money(invoice.original_amount), styles["AmountValue"])],
        [_paragraph("Original invoice amount", styles["BodyLabel"]), _paragraph(_money(invoice.original_amount), styles["AmountValue"])],
        [_paragraph("Amount paid", styles["BodyLabel"]), _paragraph(_money(invoice.total_paid), styles["AmountValue"])],
        [_paragraph("Outstanding balance", styles["BodyLabel"]), _paragraph(_money(invoice.outstanding_balance), styles["AmountValue"])],
        [_paragraph("Invoice status", styles["BodyLabel"]), status],
    ]
    table = LongTable(rows, colWidths=[115 * mm, 55 * mm], hAlign="LEFT", splitByRow=1)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
        ("BACKGROUND", (0, 2), (-1, -1), PALE),
        ("BACKGROUND", (0, 4), (-1, 4), CYAN_PALE),
        ("BACKGROUND", (1, 5), (1, 5), status._status_background),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("ALIGN", (1, 0), (1, -1), "RIGHT"),
        ("LEFTPADDING", (0, 0), (-1, -1), 9),
        ("RIGHTPADDING", (0, 0), (-1, -1), 9),
        ("TOPPADDING", (0, 0), (-1, -1), 8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
        ("LINEBELOW", (0, 1), (-1, -1), 0.45, BORDER),
    ]))
    return table


def _receipt_amount_panel(amount, styles):
    panel = Table([
        [_paragraph("PAYMENT RECEIVED", styles["ReceiptAmountLabel"])],
        [_paragraph(_money(amount), styles["ReceiptAmount"])],
    ], colWidths=[170 * mm], hAlign="LEFT")
    panel.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), CYAN_PALE),
        ("BOX", (0, 0), (-1, -1), 0.8, CYAN),
        ("LEFTPADDING", (0, 0), (-1, -1), 13),
        ("RIGHTPADDING", (0, 0), (-1, -1), 13),
        ("TOPPADDING", (0, 0), (-1, -1), 9),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 9),
    ]))
    return panel


def render_invoice_pdf(invoice):
    buffer = BytesIO()
    document = _document(buffer, f"Invoice {invoice.invoice_number}")
    styles = _styles()
    story = [
        _header("INVOICE", invoice.invoice_number, invoice.issued_date, styles),
        Spacer(1, 8 * mm),
        _paragraph("Tenant and property", styles["SectionLabel"]),
        _details_table([
            ("Tenant", invoice.tenant_name),
            ("Tenant email", invoice.tenant_email or "-"),
            ("Property", invoice.property_name),
            ("Address", _joined_address(invoice.property_address, invoice.property_city)),
            ("Unit", invoice.unit_number),
            ("Lease reference", invoice.lease_number),
        ], styles),
        Spacer(1, 5 * mm),
        _paragraph("Billing period", styles["SectionLabel"]),
        _details_table([
            ("Period", f"{_date(invoice.period_start)} - {_date(invoice.period_end)}"),
            ("Issue date", _date(invoice.issued_date)),
            ("Due date", _date(invoice.due_date)),
        ], styles),
        Spacer(1, 5 * mm),
        _paragraph("Invoice amounts", styles["SectionLabel"]),
        _invoice_amounts(invoice, styles),
        Spacer(1, 5 * mm),
        _paragraph(
            "Paid and outstanding balances reflect payments recorded when this invoice PDF was generated.",
            styles["BodySmall"],
        ),
    ]
    document.build(story, onFirstPage=_footer, onLaterPages=_footer)
    return buffer.getvalue()


def render_receipt_pdf(receipt):
    buffer = BytesIO()
    document = _document(buffer, f"Receipt {receipt.receipt_number}")
    styles = _styles()
    notes = getattr(getattr(receipt, "rent_payment", None), "notes", "")
    story = [
        _header("PAYMENT RECEIPT", receipt.receipt_number, receipt.issued_date, styles),
        Spacer(1, 8 * mm),
        _receipt_amount_panel(receipt.payment_amount, styles),
        Spacer(1, 5 * mm),
        _paragraph("Payment details", styles["SectionLabel"]),
        _details_table([
            ("Receipt number", receipt.receipt_number),
            ("Related invoice", receipt.invoice_number),
            ("Payment date", _date(receipt.payment_date)),
            ("Payment reference", receipt.payment_reference or "-"),
            ("Recorded by", receipt.recorded_by_name or receipt.recorded_by.username),
            ("Tenant", receipt.tenant_name),
            ("Property", receipt.property_name),
            ("Address", _joined_address(receipt.property_address, receipt.property_city)),
            ("Unit", receipt.unit_number),
            ("Lease reference", receipt.lease_number),
            ("Rental period", f"{_date(receipt.period_start)} - {_date(receipt.period_end)}"),
        ], styles),
        Spacer(1, 5 * mm),
        _paragraph("This receipt acknowledges this payment only. Refer to the invoice for the current balance.", styles["BodySmall"]),
    ]
    if notes:
        story.extend([
            Spacer(1, 3 * mm),
            _paragraph("Payment notes", styles["SectionLabel"]),
            _paragraph(notes, styles["BodySmall"]),
        ])
    document.build(story, onFirstPage=_footer, onLaterPages=_footer)
    return buffer.getvalue()
