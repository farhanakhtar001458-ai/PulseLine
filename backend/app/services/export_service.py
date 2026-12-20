from __future__ import annotations

import csv
import io
from datetime import datetime

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


def expenses_csv(rows: list[dict]) -> bytes:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=["date", "label", "category", "kind", "amount", "notes"])
    writer.writeheader()
    for row in rows:
        writer.writerow({
            "date": row.get("incurred_on") or "",
            "label": row.get("label", ""),
            "category": row.get("category", ""),
            "kind": row.get("kind", ""),
            "amount": row.get("amount", ""),
            "notes": row.get("notes") or "",
        })
    return buffer.getvalue().encode("utf-8")


def expense_summary_pdf(*, user_name: str, plan_title: str, budget: float | None,
                        rows: list[dict], totals: dict) -> bytes:
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, topMargin=18 * mm, bottomMargin=18 * mm,
                            leftMargin=16 * mm, rightMargin=16 * mm,
                            title="PulseLine healthcare expense summary")
    styles = getSampleStyleSheet()
    story = [
        Paragraph("PulseLine — Healthcare expense summary", styles["Title"]),
        Paragraph(f"Prepared for {user_name}", styles["Normal"]),
        Paragraph(f"Plan: {plan_title}", styles["Normal"]),
        Paragraph(f"Generated: {datetime.now().strftime('%d %b %Y, %H:%M')}", styles["Normal"]),
        Spacer(1, 8 * mm),
    ]

    summary_rows = [
        ["Budget", f"₹{budget:,.0f}" if budget else "Not set"],
        ["Estimated total", f"₹{totals.get('estimated', 0):,.0f}"],
        ["Actual spend", f"₹{totals.get('actual', 0):,.0f}"],
        ["Remaining", f"₹{totals.get('remaining', 0):,.0f}" if totals.get("remaining") is not None else "—"],
    ]
    table = Table(summary_rows, colWidths=[60 * mm, 60 * mm])
    table.setStyle(TableStyle([
        ("FONT", (0, 0), (-1, -1), "Helvetica", 10),
        ("TEXTCOLOR", (0, 0), (0, -1), colors.HexColor("#475569")),
        ("LINEBELOW", (0, 0), (-1, -1), 0.4, colors.HexColor("#E2E8F0")),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))
    story += [table, Spacer(1, 8 * mm)]

    if rows:
        data = [["Date", "Item", "Category", "Type", "Amount (₹)"]] + [
            [r.get("incurred_on") or "—", r.get("label", "")[:42], r.get("category", ""),
             r.get("kind", ""), f"{float(r.get('amount') or 0):,.0f}"]
            for r in rows
        ]
        items = Table(data, colWidths=[24 * mm, 70 * mm, 32 * mm, 22 * mm, 26 * mm], repeatRows=1)
        items.setStyle(TableStyle([
            ("FONT", (0, 0), (-1, -1), "Helvetica", 9),
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#F1F5F9")),
            ("LINEBELOW", (0, 0), (-1, -1), 0.25, colors.HexColor("#E2E8F0")),
            ("ALIGN", (4, 1), (4, -1), "RIGHT"),
        ]))
        story.append(items)
    else:
        story.append(Paragraph("No expenses recorded yet.", styles["Normal"]))

    story += [Spacer(1, 10 * mm), Paragraph(
        "This summary is generated from the expenses you entered. Estimated amounts are indicative "
        "and are not provider quotations. PulseLine does not provide medical advice.", styles["Italic"])]
    doc.build(story)
    return buffer.getvalue()
