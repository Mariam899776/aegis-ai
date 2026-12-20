#!/usr/bin/env python
"""Generate the synthetic enterprise corpus.

Everything written here is invented for this project: a fictional company
(Northwind Industrial Group), fictional suppliers, fictional incidents. No real
organisation, person, contract or price is represented, which is what makes the
corpus safe to publish and to commit.

The documents are deliberately cross-referencing so that later milestones have
real multi-document and multi-hop questions to ask, and they include planted
contradictions, an outdated policy and a missing certificate.

    python scripts/generate_corpus.py --output sample_data/corpus
"""

from __future__ import annotations

import argparse
import io
import pathlib

import pymupdf
from docx import Document as DocxDocument
from openpyxl import Workbook
from PIL import Image, ImageDraw, ImageFont


ARABIC_LETTER = {
    "file": "supplier-letter-alnoor-ar.txt",
    "body": """مجموعة نورث ويند الصناعية

خطاب مورد - النور للخدمات اللوجستية
التاريخ: 12 مايو 2025

السيد مدير المشتريات المحترم،

نود أن نحيطكم علماً بأن أسطول النقل لدينا يعمل حالياً بأربع عشرة شاحنة مبردة، بعد إضافة شاحنتين
جديدتين في شهر أبريل. تبلغ سعة كل شاحنة ثمانية عشر طناً.

بخصوص غرامات التأخير، نطلب مراجعة البند 4.2 من العقد، لأن حساب الغرامة بنسبة 2% من قيمة العقد
الشهرية لكل أسبوع تأخير يضع عبئاً غير متوقع على التشغيل خلال موسم الذروة.

كما نرفق شهادة الصيانة الدورية للمستودع، ونؤكد التزامنا بمواعيد التسليم من الساعة السادسة حتى
العاشرة صباحاً.

وتفضلوا بقبول فائق الاحترام،
قسم العمليات - النور للخدمات اللوجستية
""",
}

COMPANY = "Northwind Industrial Group"

CONTRACTS = [
    {
        "file": "contract-alnoor-logistics-2025.pdf",
        "supplier": "Al-Noor Logistics",
        "reference": "NW-C-2025-014",
        "value": "EGP 4,850,000",
        "start": "1 February 2025",
        "end": "31 January 2026",
        "penalty": "2% of the monthly contract value for each full week of delay",
        "sections": [
            (
                "1. Parties",
                f"This agreement is made between {COMPANY} (the Client) and Al-Noor Logistics "
                "(the Supplier) for the transport of finished goods between the Tenth of Ramadan "
                "plant and the Cairo distribution centre.",
            ),
            (
                "2. Term and value",
                "The contract runs from 1 February 2025 to 31 January 2026. Its total value is "
                "EGP 4,850,000, invoiced monthly in arrears. Either party may terminate with 60 "
                "days written notice.",
            ),
            (
                "3. Delivery obligations",
                "The Supplier shall provide twelve refrigerated vehicles with a capacity of not "
                "less than eighteen tonnes each. Delivery windows are 06:00 to 10:00 daily, "
                "including weekends.",
            ),
            (
                "4.2 Delivery penalties",
                "A late delivery is any consignment arriving more than two hours after the end of "
                "its delivery window. The penalty for late delivery is 2% of the monthly contract "
                "value for each full week of delay, capped at 15% of the monthly value.",
            ),
            (
                "5. Liability",
                "The Supplier's total liability under this agreement is limited to the value of "
                "three months of invoices.",
            ),
        ],
    },
    {
        "file": "contract-horizon-packaging-2025.pdf",
        "supplier": "Horizon Packaging",
        "reference": "NW-C-2025-031",
        "value": "EGP 1,275,000",
        "start": "15 March 2025",
        "end": "14 March 2026",
        "penalty": "1.5% of the monthly contract value for each full week of delay",
        "sections": [
            (
                "1. Parties",
                f"This agreement is between {COMPANY} (the Client) and Horizon Packaging (the "
                "Supplier) for corrugated cartons supplied to the Tenth of Ramadan plant.",
            ),
            (
                "2. Term and value",
                "The contract runs from 15 March 2025 to 14 March 2026 with a total value of EGP "
                "1,275,000.",
            ),
            (
                "4.2 Delivery penalties",
                "The penalty for late delivery is 1.5% of the monthly contract value for each full "
                "week of delay.",
            ),
        ],
    },
]

INCIDENTS = [
    {
        "file": "incident-report-2025-017-conveyor.pdf",
        "reference": "INC-2025-017",
        "date": "12 June 2025",
        "severity": "High",
        "project": "Line 3 capacity upgrade",
        "equipment": "Conveyor CV-304",
        "body": (
            "At 14:20 on 12 June 2025 the CV-304 conveyor on Line 3 stopped after a bearing "
            "seizure. The line was down for 6 hours and 40 minutes. No injuries were reported. "
            "Maintenance records show the bearing was last replaced on 3 February 2024, which is "
            "outside the 12-month replacement interval in the CV-304 technical manual."
        ),
    },
    {
        "file": "incident-report-2025-023-forklift.pdf",
        "reference": "INC-2025-023",
        "date": "4 September 2025",
        "severity": "Medium",
        "project": "Warehouse expansion",
        "equipment": "Forklift FL-12",
        "body": (
            "On 4 September 2025 forklift FL-12 struck a racking upright in bay 7 during the "
            "night shift. The rack was inspected and returned to service. The operator had "
            "completed refresher training 11 months earlier. Al-Noor Logistics was the transport "
            "supplier on site at the time."
        ),
    },
    {
        "file": "incident-report-2025-031-delivery.pdf",
        "reference": "INC-2025-031",
        "date": "18 November 2025",
        "severity": "Low",
        "project": "Line 3 capacity upgrade",
        "equipment": "Refrigerated trailer RT-08",
        "body": (
            "Three consecutive late deliveries were recorded between 11 and 18 November 2025, all "
            "by Al-Noor Logistics. The longest delay was five days on a consignment of temperature "
            "sensitive adhesive."
        ),
    },
]

SUPPLIERS = [
    {
        "file": "supplier-report-alnoor-q3-2025.docx",
        "supplier": "Al-Noor Logistics",
        "body": [
            ("Summary", "Al-Noor Logistics delivered 412 of 458 consignments on time in Q3 2025, an on-time rate of 90.0%."),
            ("Quality", "Two consignments arrived with damaged pallets. Both were replaced within four working days."),
            ("Compliance", "The supplier's goods-in-transit certificate expired on 30 September 2025 and had not been renewed at the time of this report."),
            ("Recommendation", "Request a renewal certificate before the next quarterly review."),
        ],
    },
    {
        "file": "supplier-report-horizon-q3-2025.docx",
        "supplier": "Horizon Packaging",
        "body": [
            ("Summary", "Horizon Packaging delivered 97 of 100 carton orders on time in Q3 2025."),
            ("Quality", "One order was rejected for incorrect board grade and reissued at no cost."),
            ("Compliance", "Certificates current as of 30 September 2025."),
        ],
    },
]

AUDIT_NOTE = {
    "file": "audit-report-2025-q4-procurement.pdf",
    "body": [
        (
            "Scope",
            "This review covered procurement and delivery performance for the period 1 July to 30 "
            "September 2025.",
        ),
        (
            "Finding 1",
            "The delivery penalty applied to Al-Noor Logistics was calculated at 1.5% of the "
            "monthly contract value per week, which does not match the rate stated in the contract.",
        ),
        (
            "Finding 2",
            "Two incident reports were filed without a linked root-cause analysis.",
        ),
    ],
}

SAFETY_POLICY_OLD = {
    "file": "safety-policy-2023-04-conveyors.txt",
    "body": """NORTHWIND INDUSTRIAL GROUP
Safety Policy SP-04: Conveyor Maintenance
Issued 4 April 2023. Superseded 1 March 2025.

Bearings on all conveyors shall be inspected every 18 months. Any conveyor showing
vibration above 4.5 mm/s shall be stopped immediately and inspected.

This policy was superseded by SP-04 revision 2 (March 2025), which reduced the
inspection interval to 12 months and the vibration threshold to 3.5 mm/s.
""",
}

SAFETY_POLICY_NEW = {
    "file": "safety-policy-2025-03-conveyors.txt",
    "body": """NORTHWIND INDUSTRIAL GROUP
Safety Policy SP-04 revision 2: Conveyor Maintenance
Issued 1 March 2025. Current.

Bearings on all conveyors shall be inspected every 12 months. Any conveyor showing
vibration above 3.5 mm/s shall be stopped immediately and inspected by a qualified
technician.

Records of every inspection shall be retained for five years and made available to
the safety committee on request.
""",
}

TECHNICAL_MANUAL = {
    "file": "manual-cv304-conveyor.pdf",
    "body": [
        (
            "1. Overview",
            "The CV-304 is a belt conveyor with a 12 metre span, rated for 40 tonnes per hour. It "
            "entered service in March 2021 on Line 3.",
        ),
        (
            "4. Maintenance schedule",
            "Drive bearings shall be replaced every 12 months or 8,000 operating hours, whichever "
            "comes first. Belt tension shall be checked monthly.",
        ),
        (
            "5. Vibration limits",
            "Normal operation is below 2.8 mm/s. Operation between 2.8 and 3.5 mm/s requires "
            "monitoring. Above 3.5 mm/s the conveyor must be stopped.",
        ),
    ],
}

FINANCIALS = {
    "file": "financial-summary-2025-q3.xlsx",
    "sheets": {
        "Q3 Summary": [
            ["Category", "Budget (EGP)", "Actual (EGP)", "Variance (EGP)"],
            ["Logistics", 1212500, 1264300, 51800],
            ["Packaging", 318750, 310500, -8250],
            ["Maintenance", 450000, 512750, 62750],
            ["Safety training", 120000, 96000, -24000],
        ],
        "Supplier Spend": [
            ["Supplier", "Spend (EGP)", "Share of total"],
            ["Al-Noor Logistics", 1264300, 0.58],
            ["Horizon Packaging", 310500, 0.14],
            ["Other suppliers", 612150, 0.28],
        ],
    },
}

COMPLIANCE_CSV = """certificate,holder,issued,expires,status
GIT-2211,Al-Noor Logistics,2024-10-01,2025-09-30,expired
ISO-9001-114,Horizon Packaging,2024-04-12,2027-04-11,current
ISO-45001-077,Northwind Industrial Group,2023-11-05,2026-11-04,current
SC-3302,Delta Bearings Supply,2025-01-20,2026-01-19,current
"""


def _write_pdf(path: pathlib.Path, title: str, sections: list[tuple[str, str]]) -> None:
    document = pymupdf.open()
    page = document.new_page()
    y = 72.0
    page.insert_text((72, y), COMPANY, fontsize=9, fontname="helv")
    y += 24
    page.insert_text((72, y), title, fontsize=15, fontname="hebo")
    y += 28
    for heading, body in sections:
        if y > 700:
            page = document.new_page()
            y = 72.0
        page.insert_text((72, y), heading, fontsize=11, fontname="hebo")
        y += 16
        for line in _wrap(body, 88):
            if y > 730:
                page = document.new_page()
                y = 72.0
            page.insert_text((72, y), line, fontsize=10, fontname="helv")
            y += 13
        y += 12
    document.set_metadata({"title": title, "author": COMPANY})
    document.save(path)
    document.close()


def _font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """A real text font, so the scan looks like a scanned printed page.

    The default PIL bitmap font is about eleven pixels tall, which produces a scan
    no OCR engine can read reliably - and a synthetic document that is harder than
    a real one proves nothing. Falls back to the bitmap font only if no TrueType
    font is available.
    """
    for candidate in (
        "/usr/share/fonts/truetype/crosextra/Carlito-Regular.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    ):
        if pathlib.Path(candidate).exists():
            return ImageFont.truetype(candidate, size)
    return ImageFont.load_default()


def _write_scanned_pdf(path: pathlib.Path, title: str, body: str) -> None:
    """A PDF with no text layer at all: a 300 dpi image of a printed page."""
    width, height = 2480, 3508  # A4 at 300 dpi
    image = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(image)
    body_font = _font(42)  # ~11 pt at 300 dpi
    title_font = _font(58)

    draw.text((220, 260), COMPANY, font=body_font, fill="black")
    draw.text((220, 340), title, font=title_font, fill="black")
    y = 480
    for line in _wrap(body, 62):
        draw.text((220, y), line, font=body_font, fill="black")
        y += 62

    # JPEG at 300 dpi is what a real scan looks like and keeps the file small;
    # a PNG of the same page is tens of megabytes.
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=88)
    buffer.seek(0)

    document = pymupdf.open()
    page = document.new_page(width=595, height=842)
    page.insert_image(pymupdf.Rect(0, 0, 595, 842), stream=buffer.getvalue())
    document.save(path)
    document.close()


def _write_docx(path: pathlib.Path, title: str, sections: list[tuple[str, str]]) -> None:
    document = DocxDocument()
    document.add_heading(title, level=0)
    for heading, body in sections:
        document.add_heading(heading, level=1)
        document.add_paragraph(body)
    document.save(path)


def _write_xlsx(path: pathlib.Path, sheets: dict[str, list[list[object]]]) -> None:
    workbook = Workbook()
    default = workbook.active
    if default is not None:
        workbook.remove(default)
    for name, rows in sheets.items():
        sheet = workbook.create_sheet(title=name)
        for row in rows:
            sheet.append(row)
    workbook.save(path)


def _wrap(text: str, width: int) -> list[str]:
    words, lines, current = text.split(), [], ""
    for word in words:
        if len(current) + len(word) + 1 > width:
            lines.append(current)
            current = word
        else:
            current = f"{current} {word}".strip()
    if current:
        lines.append(current)
    return lines


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", default="sample_data/corpus")
    args = parser.parse_args()

    output = pathlib.Path(args.output)
    output.mkdir(parents=True, exist_ok=True)

    for contract in CONTRACTS:
        _write_pdf(
            output / contract["file"],
            f"Contract {contract['reference']} - {contract['supplier']}",
            contract["sections"],
        )

    for incident in INCIDENTS:
        _write_pdf(
            output / incident["file"],
            f"Incident report {incident['reference']}",
            [
                (
                    "Incident details",
                    f"Reference {incident['reference']}. Date {incident['date']}. Severity "
                    f"{incident['severity']}. Project {incident['project']}. Equipment "
                    f"{incident['equipment']}.",
                ),
                ("Description", incident["body"]),
                (
                    "Actions",
                    "A corrective action plan was opened and assigned to the plant engineering "
                    "team for completion within 30 days.",
                ),
            ],
        )

    for supplier in SUPPLIERS:
        _write_docx(output / supplier["file"], f"Supplier performance report - {supplier['supplier']}", supplier["body"])

    _write_pdf(output / AUDIT_NOTE["file"], "Audit report - procurement Q4 2025", AUDIT_NOTE["body"])
    _write_pdf(output / TECHNICAL_MANUAL["file"], "Technical manual - CV-304 belt conveyor", TECHNICAL_MANUAL["body"])

    (output / SAFETY_POLICY_OLD["file"]).write_text(SAFETY_POLICY_OLD["body"], encoding="utf-8")
    (output / ARABIC_LETTER["file"]).write_text(ARABIC_LETTER["body"], encoding="utf-8")
    (output / SAFETY_POLICY_NEW["file"]).write_text(SAFETY_POLICY_NEW["body"], encoding="utf-8")
    (output / "compliance-certificates-2025.csv").write_text(COMPLIANCE_CSV, encoding="utf-8")
    _write_xlsx(output / FINANCIALS["file"], FINANCIALS["sheets"])

    _write_scanned_pdf(
        output / "incident-report-2025-040-scanned.pdf",
        "Incident report INC-2025-040",
        "On 2 December 2025 a pallet fell from racking in bay 4 during unloading. No injuries "
        "were reported. The rack was found to have a missing safety pin. Horizon Packaging was "
        "the supplier of the cartons involved.",
    )

    files = sorted(path.name for path in output.iterdir() if path.is_file())
    print(f"Wrote {len(files)} files to {output}")
    for name in files:
        print(f"  {name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
