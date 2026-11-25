from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import Any

from docx import Document
from docx.enum.table import WD_ALIGN_VERTICAL
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

from .config import ReportConfig
from .docx_layout import center_table_on_page
from .formatting import compact_number, metric_status, money, money_compact, percent
from .narratives import build_narratives
from .validation import to_float

BLUE = "175CFF"
NAVY = "10243D"
LIGHT_BLUE = "DDEAF7"
PALE_BLUE = "CFE2F3"
PALE_LAVENDER = "DDD5ED"
MID_BLUE = "3E9AF2"
CYAN = "67C7DB"
GRAY_BLUE = "8FA1B5"
LIGHT_GRAY = "DCE2EA"
WHITE = "FFFFFF"
BLACK = "000000"
TEMPLATE_FILENAME = "templet_for_Campaing_report.docx"
LIVESTREAM_TEMPLATE_FILENAME = "tiktok_livestream_campaign _templete.docx"
TEMPLATES_DIR = Path(__file__).resolve().parents[1] / "templates"


def generate_docx(
    report_data: dict[str, Any],
    config: ReportConfig,
    output_path: str | Path,
    template_path: str | Path | None = None,
    *,
    use_ai_narratives: bool = True,
    require_ai_narratives: bool = False,
    narrative_generator: Any | None = None,
) -> Path:
    is_livestream = report_data.get("Campaign Overview", {}).get("Campaign Type") == "TikTok Livestream"
    if template_path is None:
        if is_livestream:
            livestream_template = TEMPLATES_DIR / LIVESTREAM_TEMPLATE_FILENAME
        else:
            livestream_template = None
        default_template = livestream_template or TEMPLATES_DIR / TEMPLATE_FILENAME
        template_path = default_template if default_template.exists() else None
    elif not Path(template_path).exists():
        raise FileNotFoundError(f"Template path not found: {template_path}")

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    narratives = build_narratives(
        report_data,
        config,
        use_ai=use_ai_narratives,
        require_ai=require_ai_narratives,
        narrative_generator=narrative_generator,
    )

    if is_livestream and template_path and Path(template_path).name == LIVESTREAM_TEMPLATE_FILENAME:
        from .livestream_template import generate_livestream_template_docx

        return generate_livestream_template_docx(
            report_data,
            config,
            output_path,
            template_path,
            narratives=narratives,
        )

    doc = Document(str(template_path)) if template_path else Document()
    section = doc.sections[0]
    if template_path is None:
        section.page_width = Inches(8.5)
        section.page_height = Inches(11)
        section.left_margin = Inches(1.0)
        section.right_margin = Inches(1.0)
        section.top_margin = Inches(0.75)
        section.bottom_margin = Inches(0.65)
        section.header_distance = Inches(0.15)
        section.footer_distance = Inches(0.1)

    configure_styles(doc)
    if template_path is None:
        add_header_footer(section)
    is_organic_campaign = report_data["Campaign Overview"].get("Campaign Type") == "Organic Campaign"
    is_cross_post_campaign = (
        report_data["Campaign Overview"].get("Campaign Type")
        == "Cross-Posted & Sub post Campaign"
    )
    add_title(doc, "Organic Campaign Report" if is_organic_campaign else "Campaign Report")
    add_summary(doc, narratives["summary"])
    add_overview(doc, report_data["Campaign Overview"])
    add_rule(doc)
    add_heading(doc, "Performance Metrics:")
    add_campaign_kpis(doc, report_data["Campaign Performance"], report_data["Campaign Overview"]["Currency"])
    add_heading(doc, "Platform Performance Breakdown:")
    if is_cross_post_campaign:
        add_cross_post_breakdown(doc, report_data)
    else:
        add_platform_breakdown(doc, report_data, config)
    add_why_section(doc, report_data["Campaign Overview"]["Name"], narratives["why_performed_well"])
    if report_data["Campaign Overview"].get("Campaign Type") == "TikTok Livestream":
        add_livestream_gmv_table(doc, report_data.get("TikTok Influencer GMV Sales & Customer Demographics", []))
    if is_cross_post_campaign:
        add_cross_post_influencer_table(doc, report_data["Influencers-wise Performance"])
    else:
        add_influencer_table(
            doc,
            report_data["Influencers-wise Performance"],
            is_livestream=is_livestream,
        )
    add_metric_legend(doc, is_livestream=is_livestream)
    doc.add_page_break()
    add_benchmark_table(doc, narratives["benchmark_rows"])
    add_takeaways(doc, narratives["key_takeaways"])
    if report_data["Campaign Overview"].get("Campaign Type") != "TikTok Livestream":
        add_recommendations(doc, narratives["recommendations"])
        add_next_steps(doc, narratives["next_steps"])
    add_metric_definitions(doc, narratives["metric_definitions"])

    doc.save(str(output_path))
    return output_path


def export_pdf(docx_path: str | Path, output_dir: str | Path | None = None) -> Path | None:
    docx_path = Path(docx_path)
    output_dir = Path(output_dir) if output_dir else docx_path.parent
    soffice = shutil.which("soffice") or "/Applications/LibreOffice.app/Contents/MacOS/soffice"
    if not Path(soffice).exists() and shutil.which("soffice") is None:
        return None
    cmd = [soffice, "--headless", "--convert-to", "pdf", "--outdir", str(output_dir), str(docx_path)]
    try:
        subprocess.run(cmd, check=True, capture_output=True, text=True)
    except (subprocess.CalledProcessError, FileNotFoundError):
        return None
    pdf_path = output_dir / f"{docx_path.stem}.pdf"
    return pdf_path if pdf_path.exists() else None


def configure_styles(doc: Document) -> None:
    normal = doc.styles["Normal"]
    normal.font.name = "Poppins"
    normal.font.size = Pt(11)
    normal.font.color.rgb = RGBColor(0, 0, 0)
    normal.paragraph_format.space_after = Pt(6)
    normal.paragraph_format.line_spacing = 1.15


def add_header_footer(section: Any) -> None:
    header = section.header
    paragraph = header.paragraphs[0]
    paragraph.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    paragraph.paragraph_format.space_after = Pt(0)
    run = paragraph.add_run("atisfyreach")
    run.bold = True
    run.font.name = "Poppins"
    run.font.size = Pt(16)
    run.font.color.rgb = RGBColor(255, 255, 255)
    shade_paragraph(paragraph, BLUE)

    footer = section.footer
    paragraph = footer.paragraphs[0]
    paragraph.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    paragraph.paragraph_format.space_before = Pt(0)
    paragraph.paragraph_format.space_after = Pt(0)
    run = paragraph.add_run("Powered by @tisfy")
    run.bold = True
    run.font.name = "Poppins"
    run.font.size = Pt(9)
    run.font.color.rgb = RGBColor(255, 255, 255)
    shade_paragraph(paragraph, BLACK)


def add_title(doc: Document, text: str) -> None:
    p = doc.add_paragraph(text, style="Heading 3")
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(20)
    run = p.runs[0]
    run.bold = True
    run.font.name = "Poppins"
    run.font.size = Pt(28)
    run.font.color.rgb = RGBColor.from_string(BLUE)


def add_heading(doc: Document, text: str, size: int = 14) -> None:
    p = doc.add_paragraph(text, style="Heading 3")
    p.paragraph_format.space_before = Pt(14)
    p.paragraph_format.space_after = Pt(8)
    run = p.runs[0]
    run.bold = True
    run.font.name = "Poppins"
    run.font.size = Pt(size)
    run.font.color.rgb = RGBColor.from_string(BLUE)


def add_summary(doc: Document, lines: list[str]) -> None:
    add_heading(doc, "Summary:", 14)
    table = doc.add_table(rows=1, cols=1)
    fill_summary_table(table, lines)


def fill_summary_table(table: Any, lines: list[str]) -> None:
    """Apply the shared summary callout style for every campaign type."""
    set_table_width(table, Inches(6.2))
    cell = table.cell(0, 0)
    for tag in ("w:shd", "w:tcMar"):
        for existing in list(cell._tc.get_or_add_tcPr().findall(qn(tag))):
            cell._tc.tcPr.remove(existing)
    set_cell_background(cell, BLUE)
    set_cell_margins(cell, top=220, bottom=220, left=260, right=260)
    clear_cell(cell)
    for index, line in enumerate(lines):
        p = cell.paragraphs[0] if index == 0 else cell.add_paragraph()
        p.paragraph_format.space_after = Pt(4)
        p.paragraph_format.left_indent = Inches(0)
        p.paragraph_format.first_line_indent = Inches(0)
        p.alignment = WD_ALIGN_PARAGRAPH.LEFT
        run = p.add_run(line.strip())
        run.font.name = "Poppins"
        run.font.size = Pt(11)
        run.font.color.rgb = RGBColor(255, 255, 255)


def add_overview(doc: Document, overview: dict[str, Any]) -> None:
    add_heading(doc, "Campaign Overview:", 14)
    rows = [
        ("Goal", overview.get("Goal")),
        ("Platform", overview.get("Platform")),
        ("Total Budget", money_compact(overview.get("Total Budget", 0), overview.get("Currency", "SGD"))),
    ]
    if overview.get("Campaign Type") == "Organic Campaign":
        rows.extend(
            [
                ("Organic Budget", money_compact(overview.get("Organic Budget", 0), overview.get("Currency", "SGD"))),
                ("Boosting Budget", money_compact(overview.get("Boosting Budget", 0), overview.get("Currency", "SGD"))),
            ]
        )
    rows.extend(
        [
            ("Formats", overview.get("Formats")),
            ("Unique Influencers Activated", overview.get("Unique Influencers Activated")),
        (
            "Pieces of Content Submitted",
            overview.get("Pieces of Content Display", overview.get("Pieces of Content Submitted")),
        ),
        ]
    )
    for label, value in rows:
        p = doc.add_paragraph(style=None)
        p.paragraph_format.left_indent = Inches(0.25)
        p.paragraph_format.space_after = Pt(0)
        p.style = doc.styles["Normal"]
        p.add_run("•  ").font.size = Pt(14)
        label_run = p.add_run(f"{label}: ")
        label_run.bold = True
        label_run.font.name = "Poppins"
        label_run.font.size = Pt(11)
        value_run = p.add_run(str(value or "N/A"))
        value_run.bold = False
        value_run.font.name = "Poppins"
        value_run.font.size = Pt(11)

    if overview.get("Campaign Type") == "Organic Campaign":
        note = doc.add_paragraph()
        note.paragraph_format.left_indent = Inches(0.25)
        note.paragraph_format.space_before = Pt(8)
        note.paragraph_format.space_after = Pt(4)
        note_run = note.add_run("Note: ")
        note_run.bold = True
        note_run.font.name = "Poppins"
        note_run.font.size = Pt(10)
        body_run = note.add_run(
            "The Boosting Campaign Performance report will be shared after the boosting activity is complete. "
            "This report only covers organic results."
        )
        body_run.italic = True
        body_run.font.name = "Poppins"
        body_run.font.size = Pt(10)


def add_rule(doc: Document) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(10)
    p.paragraph_format.space_after = Pt(10)
    p_pr = p._p.get_or_add_pPr()
    borders = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    bottom.set(qn("w:val"), "single")
    bottom.set(qn("w:sz"), "8")
    bottom.set(qn("w:space"), "1")
    bottom.set(qn("w:color"), BLACK)
    borders.append(bottom)
    p_pr.append(borders)


def add_campaign_kpis(doc: Document, performance: dict[str, Any], currency: str) -> None:
    cells = [
        (money(performance["Cost Per Reach (CPR)"], currency, 2), "Cost per Reach (CPR)", BLUE),
        (money(performance["Cost Per Engagement (CPE)"], currency, 2), "Cost per Engagement (CPE)", MID_BLUE),
        (percent(performance["Engagement Rate By Reach"]), "Avg. Influencers' Engagement\nRate By Reach", CYAN),
        (percent(performance["Engagement Rate By Follower"]), "Avg. Influencers' Engagement\nRate By Follower", NAVY),
        (compact_number(performance["Total Reach"]), "Total Reach", GRAY_BLUE),
        (money_compact(performance["Amount Spent"], currency), "Amount Spent", LIGHT_GRAY),
    ]
    add_kpi_grid(doc, cells, text_black_last=True)


def add_platform_breakdown(doc: Document, report_data: dict[str, Any], config: ReportConfig) -> None:
    currency = report_data["Campaign Overview"]["Currency"]
    for platform, formats in report_data["Format-wise Performance"].items():
        for promo_format, metrics in formats.items():
            status = metric_status(
                metrics["Total Reach"],
                metrics["Cost Per Engagement (CPE)"],
                metrics["Engagement Rate By Reach"],
                config.high_reach_threshold,
                config.efficient_cpe_threshold,
                config.strong_err_threshold,
            )
            p = doc.add_paragraph()
            p.paragraph_format.space_before = Pt(8)
            p.paragraph_format.space_after = Pt(6)
            run = p.add_run(f"{platform} {promo_format} ({status})")
            run.bold = True
            run.font.name = "Poppins"
            run.font.size = Pt(11)
            color = PALE_BLUE if platform.lower() == "instagram" else PALE_LAVENDER
            cells = [
                (money(metrics["Budget"], currency, 0), "Amount Spent", color),
                (money(metrics["Cost Per Engagement (CPE)"], currency, 2), "Cost per Engagement (CPE)", color),
                (percent(metrics["Engagement Rate By Reach"]), "Avg. Influencers' Engagement\nRate By Reach", color),
                (money(metrics["Cost Per Reach (CPR)"], currency, 2), "Cost per Reach (CPR)", color),
                (compact_number(metrics["Total Reach"]), "Total Reach", color),
                (str(metrics["Content Posted"]), f"{promo_format} Posted", color),
            ]
            add_kpi_grid(doc, cells, border_color=BLACK, force_black=True)


def add_cross_post_breakdown(doc: Document, report_data: dict[str, Any]) -> None:
    performance = report_data.get("Post-type Performance", {})
    for post_type, label, color in (
        ("cross-post", "Cross-Post", PALE_BLUE),
        ("sub", "Sub-Post", PALE_LAVENDER),
    ):
        metrics = performance.get(post_type)
        if not metrics:
            continue
        descriptor = " ".join(
            part for part in (metrics.get("Platforms"), metrics.get("Formats")) if part
        )
        p = doc.add_paragraph()
        p.paragraph_format.space_before = Pt(8)
        p.paragraph_format.space_after = Pt(6)
        run = p.add_run(f"{descriptor} ({label})")
        run.bold = True
        run.font.name = "Poppins"
        run.font.size = Pt(11)
        cells = [
            (percent(metrics["Engagement Rate By Follower"]), "Avg. Influencers' Engagement Rate By Follower"),
            (percent(metrics["Engagement Rate By Reach"]), "Avg. Influencers' Engagement Rate By Reach"),
            (str(metrics["Content Posted"]), f"{label} Posts"),
            (compact_number(metrics["Total Reach"]), "Total Reach"),
        ]
        table = doc.add_table(rows=2, cols=2)
        table.autofit = False
        set_table_width(table, Inches(6.5))
        for row in table.rows:
            row.height = Inches(0.85)
        for idx, (value, cell_label) in enumerate(cells):
            cell = table.cell(idx // 2, idx % 2)
            set_cell_background(cell, color)
            set_cell_borders(cell, BLACK)
            set_cell_margins(cell, top=120, bottom=100, left=80, right=80)
            cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
            clear_cell(cell)
            paragraph = cell.paragraphs[0]
            paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
            value_run = paragraph.add_run(value)
            value_run.bold = True
            value_run.font.name = "Poppins"
            value_run.font.size = Pt(16)
            value_run.font.color.rgb = RGBColor.from_string(BLACK)
            paragraph.add_run("\n")
            label_run = paragraph.add_run(cell_label)
            label_run.font.name = "Poppins"
            label_run.font.size = Pt(9)
            label_run.font.color.rgb = RGBColor.from_string(BLACK)
        doc.add_paragraph()


def add_kpi_grid(
    doc: Document,
    cells: list[tuple[str, str, str]],
    border_color: str = WHITE,
    text_black_last: bool = False,
    force_black: bool = False,
) -> None:
    table = doc.add_table(rows=2, cols=3)
    table.autofit = False
    set_table_width(table, Inches(6.5))
    for row in table.rows:
        row.height = Inches(0.85)
    for idx, (value, label, fill) in enumerate(cells):
        cell = table.cell(idx // 3, idx % 3)
        set_cell_background(cell, fill)
        set_cell_borders(cell, border_color)
        set_cell_margins(cell, top=120, bottom=100, left=80, right=80)
        cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
        clear_cell(cell)
        p = cell.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        color = BLACK if force_black or (text_black_last and idx == 5) else WHITE
        write_kpi_text(p, value, label, color)
    doc.add_paragraph()


def write_kpi_text(paragraph: Any, value: str, label: str, color: str) -> None:
    """Use identical metric and label typography across campaign types."""
    paragraph.clear()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    for text, size, bold in ((value, 16, True), (label, 9, False)):
        if paragraph.runs:
            paragraph.add_run("\n")
        run = paragraph.add_run(text)
        run.font.name = "Poppins"
        run.font.size = Pt(size)
        run.bold = bold
        run.font.color.rgb = RGBColor.from_string(color)


def add_why_section(doc: Document, campaign_name: str, insights: list[tuple[str, str]]) -> None:
    add_heading(doc, f"Why The {campaign_name} Campaign Performed Well:", 11)
    for idx, (heading, body) in enumerate(insights, start=1):
        p = doc.add_paragraph()
        p.paragraph_format.space_before = Pt(8)
        p.paragraph_format.space_after = Pt(2)
        run = p.add_run(f"{idx}. {heading}")
        run.bold = True
        run.font.name = "Poppins"
        run.font.size = Pt(11)
        body_p = doc.add_paragraph()
        body_p.paragraph_format.space_after = Pt(5)
        body_run = body_p.add_run(body)
        body_run.font.name = "Poppins"
        body_run.font.size = Pt(11)


def add_livestream_gmv_table(doc: Document, rows: list[dict[str, Any]]) -> None:
    if not rows:
        return
    add_heading(doc, "TikTok Influencer GMV Sales & Customer Demographics", 14)
    headers = ["URL", "Age", "Gen", "Cntry", "Fw (%)", "NFw (%)", "It Sold", "Avg. Sell", "SKU Or.", "GMV"]
    table = doc.add_table(rows=1, cols=len(headers))
    table.autofit = False
    widths = [1.2, 0.7, 0.7, 0.8, 0.85, 0.85, 0.85, 1.0, 0.85, 1.0]
    center_table_on_page(table, doc.sections[0], widths)
    for idx, header in enumerate(headers):
        cell = table.rows[0].cells[idx]
        set_cell_background(cell, NAVY)
        set_cell_borders(cell, BLACK, size=4)
        set_cell_margins(cell, top=90, bottom=90, left=60, right=60)
        set_cell_text(cell, header, bold=True, color=WHITE, size=9, align=WD_ALIGN_PARAGRAPH.CENTER)
    for row_idx, row_data in enumerate(rows, start=1):
        row = table.add_row()
        profile_url = str(row_data.get("profile_url") or row_data.get("jobUrl") or "")
        post_label = f"Post {row_idx}" if profile_url else "NA"
        country = str(row_data.get("country") or "SG")
        age_group = str(row_data.get("customer_age_group") or "-")
        gender = str(row_data.get("customer_gender") or "-")
        fw_percentage = round(to_float(row_data.get("followers_percentage", 0)), 2)
        nfw_percentage = round(to_float(row_data.get("non_followers_percentage", 0)), 2)
        items_sold = int(to_float(row_data.get("items_sold", 0)))
        avg_price = round(to_float(row_data.get("average_selling_price", 0)), 2)
        order_count = int(to_float(row_data.get("customer_order_count", 0)))
        total_gmv = int(to_float(row_data.get("total_gmv", 0)))
        
        values = [
            post_label,
            age_group,
            gender,
            country,
            f"{fw_percentage}%",
            f"{nfw_percentage}%",
            items_sold,
            f"${avg_price}",
            order_count,
            f"${total_gmv}",
        ]
        for col_idx, value in enumerate(values):
            cell = row.cells[col_idx]
            if row_idx % 2 == 1:
                set_cell_background(cell, LIGHT_BLUE)
            set_cell_borders(cell, BLACK, size=4)
            set_cell_margins(cell, top=70, bottom=70, left=50, right=50)
            if col_idx == 0 and profile_url:
                clear_cell(cell)
                p = cell.paragraphs[0]
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                add_hyperlink(p, profile_url, post_label)
            else:
                set_cell_text(cell, str(value), size=9, align=WD_ALIGN_PARAGRAPH.CENTER)
    center_table_on_page(table, doc.sections[0], widths)
    doc.add_paragraph()


def add_influencer_table(
    doc: Document,
    rows: list[dict[str, Any]],
    *,
    is_livestream: bool = False,
) -> None:
    if not rows:
        return
    add_heading(doc, "Influencers' Performance", 14)
    headers = ["URL", "Fw", "Reach"]
    if is_livestream:
        headers.extend(["Like", "Comment", "Shar"])
    headers.extend(["Eng", "ERR(%)", "ERF(%)"])
    table = doc.add_table(rows=1, cols=len(headers))
    table.autofit = False
    widths = (
        [1.2, 0.85, 0.9, 0.85, 0.95, 0.85, 0.85, 0.85, 0.85]
        if is_livestream
        else [1.5, 1.0, 1.0, 1.0, 1.0, 1.0]
    )
    center_table_on_page(table, doc.sections[0], widths)
    for idx, header in enumerate(headers):
        cell = table.rows[0].cells[idx]
        set_cell_background(cell, NAVY)
        set_cell_borders(cell, BLACK, size=4)
        set_cell_margins(cell, top=100, bottom=100, left=80, right=80)
        set_cell_text(cell, header, bold=True, color=WHITE, size=10, align=WD_ALIGN_PARAGRAPH.CENTER)
    for row_idx, row_data in enumerate(rows, start=1):
        row = table.add_row()
        profile_url = str(row_data.get("profile_url") or row_data.get("jobUrl") or "")
        post_label = f"Post {row_idx}" if profile_url else "NA"
        followers = int(to_float(row_data.get("followers", 0)))
        views = int(to_float(row_data.get("views", 0)))
        likes = int(to_float(row_data.get("likes", 0)))
        comments = int(to_float(row_data.get("comments", 0)))
        shares = int(to_float(row_data.get("shares", 0)))
        total_engagement = int(to_float(row_data.get("total_engagement", 0)))
        err_percentage = round(to_float(row_data.get("engagement_rate_by_views", 0)), 2)
        erf_percentage = round(to_float(row_data.get("engagement_rate_by_followers", 0)), 2)
        
        values = [post_label, followers, views]
        if is_livestream:
            values.extend([likes, comments, shares])
        values.extend(
            [
                total_engagement,
                str(err_percentage),
                str(erf_percentage),
            ]
        )
        for col_idx, value in enumerate(values):
            cell = row.cells[col_idx]
            if row_idx % 2 == 1:
                set_cell_background(cell, LIGHT_BLUE)
            set_cell_borders(cell, BLACK, size=4)
            set_cell_margins(cell, top=70, bottom=70, left=60, right=60)
            if col_idx == 0 and profile_url:
                clear_cell(cell)
                p = cell.paragraphs[0]
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                add_hyperlink(p, profile_url, post_label)
            else:
                set_cell_text(cell, str(value), size=10, align=WD_ALIGN_PARAGRAPH.CENTER)
    center_table_on_page(table, doc.sections[0], widths)
    doc.add_paragraph()


def add_cross_post_influencer_table(doc: Document, rows: list[dict[str, Any]]) -> None:
    if not rows:
        return
    add_heading(doc, "Influencers' Performance", 14)
    headers = ["URL", "Fw", "Reach", "Eng", "ERR(%)", "ERF(%)"]
    widths = [1.5, 1.0, 1.0, 1.0, 1.0, 1.0]
    table = doc.add_table(rows=1, cols=len(headers))
    table.autofit = False
    center_table_on_page(table, doc.sections[0], widths)
    for idx, header in enumerate(headers):
        cell = table.rows[0].cells[idx]
        set_cell_background(cell, NAVY)
        set_cell_borders(cell, BLACK, size=4)
        set_cell_margins(cell, top=100, bottom=100, left=80, right=80)
        set_cell_text(cell, header, bold=True, color=WHITE, size=10, align=WD_ALIGN_PARAGRAPH.CENTER)

    counters = {"cross-post": 0, "sub": 0}
    for row_idx, row_data in enumerate(rows, start=1):
        post_type = str(row_data.get("postType") or "").lower()
        if post_type in counters:
            counters[post_type] += 1
        fallback_label = (
            f"Cross-Post {counters['cross-post']}"
            if post_type == "cross-post"
            else f"Sub-Post {counters['sub']}"
            if post_type == "sub"
            else f"Post {row_idx}"
        )
        link_url = str(row_data.get("jobUrl") or "")
        label = fallback_label if link_url else "NA"
        values = [
            label,
            f"{int(to_float(row_data.get('followers', 0))):,}",
            f"{int(to_float(row_data.get('views', 0))):,}",
            f"{int(to_float(row_data.get('engagement', 0))):,}",
            f"{to_float(row_data.get('engagementRateByViews', 0)):.2f}",
            f"{to_float(row_data.get('engagementRateByFollowers', 0)):.2f}",
        ]
        row = table.add_row()
        for col_idx, value in enumerate(values):
            cell = row.cells[col_idx]
            if row_idx % 2 == 1:
                set_cell_background(cell, LIGHT_BLUE)
            set_cell_borders(cell, BLACK, size=4)
            set_cell_margins(cell, top=70, bottom=70, left=60, right=60)
            if col_idx == 0 and link_url:
                clear_cell(cell)
                paragraph = cell.paragraphs[0]
                paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
                add_hyperlink(paragraph, link_url, label)
            else:
                set_cell_text(cell, str(value), size=10, align=WD_ALIGN_PARAGRAPH.CENTER)
    center_table_on_page(table, doc.sections[0], widths)
    doc.add_paragraph()


def add_metric_legend(doc: Document, *, is_livestream: bool = False) -> None:
    add_heading(doc, "Metrics:", 14)
    items = [
        ("URL", "Link to social media post"),
        ("Fw", "Followers"),
        ("Reach", "Total Views"),
    ]
    if is_livestream:
        items.extend(
            [
                ("Like", "Total Likes"),
                ("Comment", "Total Comments"),
                ("Share", "Total Shares"),
            ]
        )
    items.extend(
        [
            ("Eng", "Total Engagement"),
            ("ERR(%)", "Engagement Rate By Reach"),
            ("ERF(%)", "Engagement Rate By Followers"),
        ]
    )
    for idx, (label, body) in enumerate(items, start=1):
        p = doc.add_paragraph()
        p.paragraph_format.left_indent = Inches(0.25)
        p.add_run(f"{idx}.   ")
        label_run = p.add_run(f"{label}: ")
        label_run.bold = True
        label_run.font.name = "Poppins"
        p.add_run(body)


def add_benchmark_table(doc: Document, rows: list[list[str]]) -> None:
    add_heading(doc, "Performance vs. Benchmarks", 14)
    headers = ["Metric", "Campaign\nPerformance", "Industry\nBenchmark", "Analysis"]
    table = doc.add_table(rows=1, cols=4)
    table.autofit = False
    widths = [1.4, 1.3, 1.3, 2.45]
    for idx, header in enumerate(headers):
        cell = table.rows[0].cells[idx]
        table.columns[idx].width = Inches(widths[idx])
        set_cell_background(cell, NAVY)
        set_cell_borders(cell, BLACK, size=4)
        set_cell_margins(cell, top=90, bottom=90, left=80, right=80)
        set_cell_text(cell, header, bold=True, color=WHITE, size=11)
    for row_values in rows:
        cells = table.add_row().cells
        for idx, value in enumerate(row_values):
            set_cell_borders(cells[idx], BLACK, size=4)
            set_cell_margins(cells[idx], top=90, bottom=90, left=80, right=80)
            set_cell_text(cells[idx], value, bold=(idx == 0 or idx == 2), size=11)
    doc.add_paragraph()


def add_takeaways(doc: Document, takeaways: list[tuple[str, str]]) -> None:
    add_heading(doc, "Key Takeaways & Insights", 14)
    for idx, (heading, body) in enumerate(takeaways, start=1):
        p = doc.add_paragraph()
        p.paragraph_format.space_before = Pt(8)
        run = p.add_run(f"{idx}. {heading}")
        run.bold = True
        run.font.name = "Poppins"
        run.font.size = Pt(11)
        body_p = doc.add_paragraph()
        body_p.add_run(body).font.name = "Poppins"


def add_recommendations(doc: Document, recommendations: dict[str, Any]) -> None:
    add_heading(doc, "Recommendations for the Next Campaign", 14)
    p = doc.add_paragraph()
    run = p.add_run("What You Did Best:")
    run.bold = True
    run.font.name = "Poppins"
    run.font.size = Pt(11)
    for item in recommendations["what_worked"]:
        p = doc.add_paragraph()
        set_labeled_bullet(p, item)
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(14)
    p.add_run("To build on this success and improve repeatability, here are strategic recommendations for the next campaign:")
    add_recommendations_table(doc, recommendations["table"])


def add_recommendations_table(doc: Document, rows: list[list[str]]) -> None:
    headers = ["Strategy Pillar", "Recommendations", "Reasoning"]
    table = doc.add_table(rows=1, cols=3)
    table.autofit = False
    widths = [1.8, 2.35, 2.35]
    for idx, header in enumerate(headers):
        cell = table.rows[0].cells[idx]
        table.columns[idx].width = Inches(widths[idx])
        set_cell_background(cell, NAVY)
        set_cell_borders(cell, BLACK, size=4)
        set_cell_text(cell, header, bold=True, color=WHITE, size=11, align=WD_ALIGN_PARAGRAPH.CENTER)
        set_cell_margins(cell, top=80, bottom=80, left=80, right=80)
    for row_values in rows:
        cells = table.add_row().cells
        for idx, value in enumerate(row_values):
            set_cell_borders(cells[idx], BLACK, size=4)
            set_cell_text(cells[idx], value, size=11)
            set_cell_margins(cells[idx], top=80, bottom=80, left=80, right=80)
    doc.add_paragraph()


def add_next_steps(doc: Document, next_steps: dict[str, str]) -> None:
    add_heading(doc, "Summary of next steps", 14)
    for key in ("lead", "allocation"):
        p = doc.add_paragraph()
        p.add_run(next_steps[key])
    add_bullet(doc, next_steps["projected_reach"])
    add_bullet(doc, next_steps["projected_engagement"])
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(8)
    bold = p.add_run("In short: ")
    bold.bold = True
    p.add_run(next_steps["in_short"])


def add_metric_definitions(doc: Document, definitions: list[tuple[str, str]]) -> None:
    add_heading(doc, "Reference & Metrics Definitions", 14)
    for term, definition in definitions:
        p = doc.add_paragraph()
        set_labeled_bullet(p, f"{term}: {definition}", size=10)


def set_labeled_bullet(paragraph: Any, text: str, *, size: int = 11) -> None:
    """Write a bullet with a bold label and regular explanation."""
    paragraph.clear()
    paragraph.paragraph_format.left_indent = Inches(0.3)
    heading, separator, explanation = str(text).partition(":")
    bullet_run = paragraph.add_run("•  ")
    bullet_run.font.name = "Poppins"
    bullet_run.font.size = Pt(size)
    heading_run = paragraph.add_run(heading.strip() + (":" if separator else ""))
    heading_run.bold = True
    heading_run.font.name = "Poppins"
    heading_run.font.size = Pt(size)
    if explanation.strip():
        explanation_run = paragraph.add_run(" " + explanation.strip())
        explanation_run.bold = False
        explanation_run.font.name = "Poppins"
        explanation_run.font.size = Pt(size)


def add_bullet(doc: Document, text: str) -> None:
    p = doc.add_paragraph()
    set_plain_bullet(p, text)


def set_plain_bullet(paragraph: Any, text: str, *, size: int = 11) -> None:
    """Write a regular-weight bullet in an existing paragraph."""
    paragraph.clear()
    paragraph.paragraph_format.left_indent = Inches(0.3)
    bullet_run = paragraph.add_run("•  ")
    bullet_run.font.name = "Poppins"
    bullet_run.font.size = Pt(size)
    text_run = paragraph.add_run(text)
    text_run.bold = False
    text_run.font.name = "Poppins"
    text_run.font.size = Pt(size)


def set_cell_text(cell: Any, text: str, bold: bool = False, color: str = BLACK, size: int = 10, align: Any = WD_ALIGN_PARAGRAPH.LEFT) -> None:
    clear_cell(cell)
    p = cell.paragraphs[0]
    p.alignment = align
    p.paragraph_format.space_after = Pt(0)
    run = p.add_run(text)
    run.bold = bold
    run.font.name = "Poppins"
    run.font.size = Pt(size)
    run.font.color.rgb = RGBColor.from_string(color)
    cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER


def clear_cell(cell: Any) -> None:
    for p in cell.paragraphs:
        p.clear()


def set_cell_background(cell: Any, fill: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:fill"), fill)
    tc_pr.append(shd)


def set_cell_margins(cell: Any, top: int = 80, bottom: int = 80, left: int = 80, right: int = 80) -> None:
    tc = cell._tc
    tc_pr = tc.get_or_add_tcPr()
    tc_mar = tc_pr.first_child_found_in("w:tcMar")
    if tc_mar is None:
        tc_mar = OxmlElement("w:tcMar")
        tc_pr.append(tc_mar)
    for margin_name, value in {"top": top, "bottom": bottom, "left": left, "right": right}.items():
        node = tc_mar.find(qn(f"w:{margin_name}"))
        if node is None:
            node = OxmlElement(f"w:{margin_name}")
            tc_mar.append(node)
        node.set(qn("w:w"), str(value))
        node.set(qn("w:type"), "dxa")


def set_cell_borders(cell: Any, color: str, size: int = 8) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    borders = tc_pr.first_child_found_in("w:tcBorders")
    if borders is None:
        borders = OxmlElement("w:tcBorders")
        tc_pr.append(borders)
    for edge in ("top", "left", "bottom", "right"):
        tag = f"w:{edge}"
        element = borders.find(qn(tag))
        if element is None:
            element = OxmlElement(tag)
            borders.append(element)
        element.set(qn("w:val"), "single")
        element.set(qn("w:sz"), str(size))
        element.set(qn("w:space"), "0")
        element.set(qn("w:color"), color)


def set_table_width(table: Any, width: Any) -> None:
    column_width = int(width / len(table.columns))
    for col in table.columns:
        col.width = column_width
    tbl = table._tbl
    tbl_pr = tbl.tblPr
    tbl_w = tbl_pr.find(qn("w:tblW"))
    if tbl_w is None:
        tbl_w = OxmlElement("w:tblW")
        tbl_pr.append(tbl_w)
    tbl_w.set(qn("w:type"), "dxa")
    tbl_w.set(qn("w:w"), str(int(width.twips)))


def shade_paragraph(paragraph: Any, fill: str) -> None:
    p_pr = paragraph._p.get_or_add_pPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:fill"), fill)
    p_pr.append(shd)


def add_hyperlink(paragraph: Any, url: str, text: str) -> None:
    part = paragraph.part
    r_id = part.relate_to(
        url,
        "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink",
        is_external=True,
    )
    hyperlink = OxmlElement("w:hyperlink")
    hyperlink.set(qn("r:id"), r_id)
    new_run = OxmlElement("w:r")
    r_pr = OxmlElement("w:rPr")
    color = OxmlElement("w:color")
    color.set(qn("w:val"), BLUE)
    r_pr.append(color)
    underline = OxmlElement("w:u")
    underline.set(qn("w:val"), "single")
    r_pr.append(underline)
    new_run.append(r_pr)
    text_elem = OxmlElement("w:t")
    text_elem.text = text
    new_run.append(text_elem)
    hyperlink.append(new_run)
    paragraph._p.append(hyperlink)
