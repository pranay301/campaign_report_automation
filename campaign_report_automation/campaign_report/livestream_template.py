from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from typing import Any
from zipfile import ZIP_DEFLATED, ZipFile

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt, RGBColor

from .config import ReportConfig
from .docx_layout import center_table_on_page
from .formatting import compact_number, money, money_compact, percent
from .narratives import benchmark_rows, benchmark_sentence, build_narratives
from .validation import to_float


def generate_livestream_template_docx(
    report_data: dict[str, Any],
    config: ReportConfig,
    output_path: str | Path,
    template_path: str | Path,
    narratives: dict[str, Any] | None = None,
) -> Path:
    """Fill the approved TikTok livestream report template in place."""
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    doc = Document(str(template_path))
    paragraphs = list(doc.paragraphs)
    tables = list(doc.tables)
    if len(tables) == 6 and len(paragraphs) >= 88 and "Campaign Overview" in paragraphs[2].text:
        summary_table = tables.pop(0)
        # This template has a separate overview heading; the remaining slots
        # retain the original layout's order.
        paragraphs.pop(2)
    elif len(tables) == 5 and len(paragraphs) >= 87:
        summary_table = doc.add_table(rows=1, cols=1)
        paragraphs[1]._p.addnext(summary_table._tbl)
    else:
        raise ValueError("TikTok livestream template must contain the expected summary and five data tables")

    overview = report_data["Campaign Overview"]
    performance = report_data["Campaign Performance"]
    creators = report_data["Influencers-wise Performance"]
    demographics = report_data["TikTok Influencer GMV Sales & Customer Demographics"]
    currency = overview["Currency"]
    total_gmv = performance.get("Total GMV", 0)
    narratives = narratives or build_narratives(report_data, config)

    from .report_docx import fill_summary_table

    _replace_paragraph(paragraphs[1], "Summary:")
    for run in paragraphs[1].runs:
        _set_text_node_font(run._r.find(qn("w:t")), "Poppins", 14)
    fill_summary_table(summary_table, [_summary_text(overview, performance)])
    overview_values = [
        ("Goal", overview.get("Goal") or "N/A"),
        ("Platform", overview.get("Platform") or "N/A"),
        ("Total Budget", money_compact(overview.get("Total Budget", 0), currency)),
        ("Formats", overview.get("Formats") or "N/A"),
        ("Unique Influencers Activated", overview.get("Unique Influencers Activated", 0)),
        ("Pieces of Content Submitted", overview.get("Pieces of Content Submitted", 0)),
    ]
    for paragraph, (label, value) in zip(paragraphs[2:8], overview_values):
        _replace_labeled_paragraph(paragraph, label, str(value))

    _fill_kpi_table(
        tables[0],
        [
            (money(performance["Cost Per Reach (CPR)"], currency, 3), "Cost per Reach (CPR)"),
            (money(performance["Cost Per Engagement (CPE)"], currency, 3), "Cost per Engagement (CPE)"),
            (compact_number(performance.get("Total Live Impressions", 0)), "Total Live Impressions"),
            (compact_number(performance["Total Engagement"]), "Total Engagement"),
            (compact_number(performance["Total Reach"]), "Total Reach"),
            (money_compact(performance["Amount Spent"], currency), "Amount Spent"),
        ],
        campaign_metrics=True,
    )

    status = _performance_status(performance, total_gmv, config)
    _replace_paragraph(paragraphs[11], f"TikTok Livestream ({status})")
    duration = overview.get("Average Livestream Duration")
    duration_text = f"{to_float(duration):g} hr" if duration not in (None, "", 0) else "N/A"
    _fill_kpi_table(
        tables[1],
        [
            (money_compact(performance["Amount Spent"], currency), "Amount Spent"),
            (percent(performance["Engagement Rate By Reach"]), "Engagement Rate By Reach"),
            (duration_text, "Avg. Livestream Duration"),
            (percent(performance["Engagement Rate By Follower"]), "Engagement Rate By Followers"),
            (compact_number(performance["Total Reach"]), "Total Reach"),
            (str(overview["Pieces of Content Submitted"]), "Total Livestream"),
        ],
        platform_breakdown=True,
    )

    insights = narratives["why_performed_well"]
    _replace_paragraph(paragraphs[12], f"Why {overview['Name']} Performed Well:")
    _style_why_paragraph(paragraphs[12], bold=True, color="175CFF")
    for idx, (heading, body) in enumerate(insights, start=1):
        heading_paragraph = paragraphs[11 + idx * 2]
        body_paragraph = paragraphs[12 + idx * 2]
        _replace_paragraph(heading_paragraph, f"{idx}. {heading}")
        _style_why_paragraph(heading_paragraph, bold=True)
        _replace_paragraph(body_paragraph, body)
        _style_why_paragraph(body_paragraph, bold=False)
    for paragraph in paragraphs[13 + len(insights) * 2 : 31]:
        _replace_paragraph(paragraph, "")

    _fill_creator_table(tables[2], creators)
    _fill_demographics_table(tables[3], demographics, currency)
    center_table_on_page(
        tables[2],
        doc.sections[0],
        [1.05, 0.65, 0.69, 0.66, 0.70, 0.52, 0.64, 0.75, 0.80],
    )
    center_table_on_page(
        tables[3],
        doc.sections[0],
        [0.76, 0.59, 0.81, 0.55, 0.59, 0.57, 0.49, 0.76, 0.60, 0.71],
    )
    _replace_paragraph(paragraphs[32], "Influencers' Performance")
    _replace_paragraph(paragraphs[33], "TikTok Influencer GMV Sales & Customer Demographics")

    _replace_paragraph(paragraphs[35], "Influencers' Performance")
    creator_definitions = [
        ("URL", "Link to social media account"),
        ("Fw", "Followers"),
        ("Reach", "Total Views"),
        ("Like", "Total Likes"),
        ("Comment", "Total Comments"),
        ("Shar", "Total Shares"),
        ("Impre", "Total Live Impressions"),
        ("ERR(%)", "Engagement Rate By Reach"),
        ("ERF(%)", "Engagement Rate By Followers"),
    ]
    for paragraph, (label, body) in zip(paragraphs[36:45], creator_definitions):
        _replace_labeled_paragraph(paragraph, label, body)

    _replace_paragraph(paragraphs[45], "TikTok Influencer GMV Sales & Customer Demographics")

    demographic_definitions = [
        ("URL", "Link to social media account"),
        ("Age", "Customer age group"),
        ("Gen", "Customer gender"),
        ("Cntry", "Customer country"),
        ("Fw", "Customers who are existing followers"),
        ("NFw", "Customers who are non-followers"),
        ("It Sold", "Total items sold"),
        ("Avg. Sell", f"Average selling price of items ({currency})"),
        ("SKU Or.", "Total SKU orders"),
        ("GMV", f"Total GMV ({currency})"),
    ]
    for paragraph, (label, body) in zip(paragraphs[46:56], demographic_definitions):
        _replace_labeled_paragraph(paragraph, label, body)

    livestream_benchmarks = {
        "err": config.livestream_benchmark_err,
        "erf": config.livestream_benchmark_erf,
        "cpe": config.livestream_benchmark_cpe,
        "cpr": config.livestream_benchmark_cpr,
    }
    livestream_benchmark_rows = benchmark_rows(performance, currency, config, livestream_benchmarks)
    livestream_benchmark_rows[0][0] = "Viewers Engagement Rate"
    livestream_benchmark_rows[1][0] = "Followers Engagement Rate"
    livestream_benchmark_rows[2][1] = money(performance["Cost Per Engagement (CPE)"], currency, 3)
    livestream_benchmark_rows[2][3] = _cost_benchmark_analysis(
        "CPE", performance["Cost Per Engagement (CPE)"], config.livestream_benchmark_cpe, currency
    )
    livestream_benchmark_rows[3][1] = money(performance["Cost Per Reach (CPR)"], currency, 3)
    livestream_benchmark_rows[3][3] = _cost_benchmark_analysis(
        "CPR", performance["Cost Per Reach (CPR)"], config.livestream_benchmark_cpr, currency
    )
    _fill_benchmark_table(tables[4], livestream_benchmark_rows)

    takeaways = narratives["key_takeaways"]
    for index, (paragraph, (heading, body)) in enumerate(
        zip(paragraphs[60:66], takeaways), start=1
    ):
        _replace_two_lines(paragraph, f"{index}. {heading}", body)

    best_points = narratives["recommendations"]["what_worked"]
    from .report_docx import set_labeled_bullet, set_plain_bullet
    for paragraph, point in zip(paragraphs[69:74], best_points):
        set_labeled_bullet(paragraph, point)
    for paragraph in paragraphs[69 + len(best_points) : 75]:
        _replace_paragraph(paragraph, "")

    next_steps = narratives["next_steps"]
    _replace_paragraph(paragraphs[76], next_steps["lead"])
    _replace_paragraph(paragraphs[77], next_steps["allocation"])
    set_plain_bullet(paragraphs[78], next_steps["projected_reach"])
    set_plain_bullet(paragraphs[79], next_steps["projected_engagement"])
    _replace_labeled_paragraph(paragraphs[80], "In short", next_steps["in_short"])
    _style_labeled_paragraph(paragraphs[80], size=11)

    definitions = narratives["metric_definitions"]
    for paragraph, (label, body) in zip(paragraphs[82:87], definitions):
        set_labeled_bullet(paragraph, f"{label}: {body}", size=10)

    doc.save(str(output_path))
    _restore_preserved_parts(output_path, Path(template_path))
    return output_path


def _summary_text(overview: dict[str, Any], performance: dict[str, Any]) -> str:
    return (
        "The TikTok Livestream campaign delivered impressive results, achieving a "
        f"Total Reach of {compact_number(performance['Total Reach'])} "
        "and an outstanding "
        f"Total GMV Sale {overview['Currency']} {to_float(performance.get('Total GMV', 0)):,.0f}"
        " - a clear indicator of strong audience engagement and connection."
    )


def _set_text_node_font(text_node: Any, font_name: str, font_size_pt: int) -> None:
    run = text_node.getparent()
    run_properties = run.find(qn("w:rPr"))
    if run_properties is None:
        run_properties = OxmlElement("w:rPr")
        run.insert(0, run_properties)
    fonts = run_properties.find(qn("w:rFonts"))
    if fonts is None:
        fonts = OxmlElement("w:rFonts")
        run_properties.insert(0, fonts)
    for attribute in ("ascii", "hAnsi", "eastAsia", "cs"):
        fonts.set(qn(f"w:{attribute}"), font_name)
    half_points = str(font_size_pt * 2)
    for tag in ("w:sz", "w:szCs"):
        size = run_properties.find(qn(tag))
        if size is None:
            size = OxmlElement(tag)
            run_properties.append(size)
        size.set(qn("w:val"), half_points)


def _apply_textbox_bullet(text_node: Any) -> None:
    textbox_paragraph = text_node.getparent().getparent()
    paragraph_properties = textbox_paragraph.find(qn("w:pPr"))
    if paragraph_properties is None:
        paragraph_properties = OxmlElement("w:pPr")
        textbox_paragraph.insert(0, paragraph_properties)
    number_properties = paragraph_properties.find(qn("w:numPr"))
    if number_properties is None:
        number_properties = OxmlElement("w:numPr")
        paragraph_properties.append(number_properties)
    for tag, value in (("w:ilvl", "0"), ("w:numId", "1")):
        element = number_properties.find(qn(tag))
        if element is None:
            element = OxmlElement(tag)
            number_properties.append(element)
        element.set(qn("w:val"), value)


def _performance_status(performance: dict[str, Any], total_gmv: float, config: ReportConfig) -> str:
    labels: list[str] = []
    if performance["Cost Per Engagement (CPE)"] <= config.livestream_benchmark_cpe[1]:
        labels.append("Efficient Spend")
    if performance["Engagement Rate By Reach"] >= config.livestream_benchmark_err[0]:
        labels.append("High Engagement")
    if total_gmv > performance["Amount Spent"]:
        labels.append("Strong GMV Sales")
    return " with ".join(labels) if labels else "Measured Performance"


def _why_insights(
    overview: dict[str, Any], performance: dict[str, Any], demographics: list[dict[str, Any]], currency: str
) -> list[tuple[str, str]]:
    total_gmv = performance.get("Total GMV", 0)
    total_items = int(performance.get("Total Items Sold", 0))
    total_orders = int(performance.get("Total SKU Orders", 0))
    avg_non_follower = _average([to_float(row.get("non_followers_percentage")) for row in demographics])
    avg_follower = _average([to_float(row.get("followers_percentage")) for row in demographics])
    return [
        ("Livestreams Delivered Scaled Visibility", f"The campaign generated {compact_number(performance['Total Reach'])} reach across {overview['Pieces of Content Submitted']} livestreams."),
        ("Viewer Interaction Was Measurable", f"Creators produced {compact_number(performance['Total Engagement'])} likes, comments, and shares, with an average ERR of {percent(performance['Engagement Rate By Reach'])}."),
        ("Creator Audiences Responded", f"Average ERF reached {percent(performance['Engagement Rate By Follower'])}, showing interaction relative to the creators' follower bases."),
        ("GMV Demonstrated Commercial Contribution", f"Tracked livestream sales generated {money_compact(total_gmv, currency)} in GMV from {total_items} items sold and {total_orders} SKU orders."),
        ("Reach Was Delivered Cost Efficiently", f"Cost per reach was {money(performance['Cost Per Reach (CPR)'], currency, 3)} across the reporting period."),
        ("Engagement Was Delivered Cost Efficiently", f"Cost per engagement was {money(performance['Cost Per Engagement (CPE)'], currency, 3)}."),
        ("New Customers Contributed to Sales", f"Non-followers represented an average {avg_non_follower:.1f}% of the reported customer mix across creators."),
        ("Existing Followers Also Converted", f"Existing followers represented an average {avg_follower:.1f}% of the reported customer mix."),
        ("Multiple Creators Reduced Concentration", f"Results were distributed across {overview['Unique Influencers Activated']} activated creators, creating a broader base for future testing."),
    ]


def _key_takeaways(
    overview: dict[str, Any], performance: dict[str, Any], demographics: list[dict[str, Any]], currency: str
) -> list[tuple[str, str]]:
    total_gmv = performance.get("Total GMV", 0)
    return [
        ("1. TikTok LIVE Drove Trackable Sales", f"The campaign generated {money_compact(total_gmv, currency)} in GMV, {int(performance.get('Total Items Sold', 0))} items sold, and {int(performance.get('Total SKU Orders', 0))} SKU orders."),
        ("2. Engagement Reflected Active Viewing", f"The campaign recorded {compact_number(performance['Total Engagement'])} engagements and an average ERR of {percent(performance['Engagement Rate By Reach'])}."),
        ("3. Livestream Reach Scaled Across Creators", f"A total of {overview['Unique Influencers Activated']} creators delivered {compact_number(performance['Total Reach'])} reach."),
        ("4. Creator Performance Was Diversified", "The creator table shows distinct reach, engagement, impression, and sales contributions that can guide future selection."),
        ("5. Existing and New Customers Both Contributed", "Follower and non-follower customer mix indicates that the campaign supported both retention and acquisition."),
        ("6. Cost Efficiency Can Be Benchmarked", f"CPR was {money(performance['Cost Per Reach (CPR)'], currency, 3)} and CPE was {money(performance['Cost Per Engagement (CPE)'], currency, 3)}."),
    ]


def _what_you_did_best(
    overview: dict[str, Any], performance: dict[str, Any], currency: str
) -> list[tuple[str, str]]:
    return [
        ("Built a Measurable TikTok LIVE Program", f"Captured performance across {overview['Pieces of Content Submitted']} livestreams and {overview['Unique Influencers Activated']} creators."),
        ("Connected Media Metrics to Sales", f"Reported {money_compact(performance.get('Total GMV', 0), currency)} in GMV alongside reach and engagement."),
        ("Tracked Creator-Level Performance", "Maintained comparable creator data for followers, reach, interactions, impressions, ERR, and ERF."),
        ("Measured Customer Mix", "Separated existing-follower and non-follower customers to show retention and acquisition contribution."),
        ("Captured Commerce Outcomes", f"Tracked {int(performance.get('Total Items Sold', 0))} items sold and {int(performance.get('Total SKU Orders', 0))} SKU orders."),
        ("Established a Repeatable Baseline", "Created a benchmarkable foundation for creator selection, budget allocation, and future livestream tests."),
    ]


def _next_steps(
    overview: dict[str, Any], performance: dict[str, Any], config: ReportConfig, currency: str
) -> list[str]:
    reach_low = int(performance["Total Reach"] * config.projection_reach_multiplier[0])
    reach_high = int(performance["Total Reach"] * config.projection_reach_multiplier[1])
    engagement_low = int(performance["Total Engagement"] * config.projection_engagement_multiplier[0])
    engagement_high = int(performance["Total Engagement"] * config.projection_engagement_multiplier[1])
    return [
        f"Evaluate a next-campaign budget of {money_compact(config.next_budget_min, currency)} to {money_compact(config.next_budget_max, currency)} against the same creator-quality and measurement controls.",
        "Prioritize creators with the strongest combined GMV, reach, engagement, and non-follower conversion performance; keep a smaller test allocation for new creators.",
        f"Configured reach scenario: {compact_number(reach_low)}-{compact_number(reach_high)} total reach if the current performance relationship scales.",
        f"Configured engagement scenario: {compact_number(engagement_low)}-{compact_number(engagement_high)} total engagements if engagement quality holds.",
        "Treat projections as planning scenarios, monitor the first livestreams closely, and reallocate budget only after early results confirm efficiency.",
    ]


def _fill_kpi_table(
    table: Any, values: list[tuple[str, str]], *, campaign_metrics: bool = False,
    platform_breakdown: bool = False,
) -> None:
    from .report_docx import (
        BLUE, MID_BLUE, CYAN, NAVY, GRAY_BLUE, LIGHT_GRAY, BLACK, WHITE, PALE_LAVENDER,
        set_cell_background, write_kpi_text,
    )

    fills = (BLUE, MID_BLUE, CYAN, NAVY, GRAY_BLUE, LIGHT_GRAY)
    for index, (cell, (value, label)) in enumerate(zip(
        (cell for row in table.rows for cell in row.cells), values
    )):
        if campaign_metrics or platform_breakdown:
            properties = cell._tc.get_or_add_tcPr()
            for shading in list(properties.findall(qn("w:shd"))):
                properties.remove(shading)
            set_cell_background(cell, PALE_LAVENDER if platform_breakdown else fills[index])
            color = BLACK if platform_breakdown or index == 5 else WHITE
            write_kpi_text(cell.paragraphs[0], value, label, color)
            _remove_extra_cell_paragraphs(cell)
        else:
            _replace_cell_two_lines(cell, value, label)


def _fill_creator_table(table: Any, rows: list[dict[str, Any]]) -> None:
    _resize_table(table, len(rows))
    headers = ["URL", "Fw", "Reach", "Like", "Comnt", "Shar", "Impre", "ERR(%)", "ERF(%)"]
    for cell, header in zip(table.rows[0].cells, headers):
        _replace_cell_text(cell, header)
    for row_idx, (row, data) in enumerate(zip(table.rows[1:], rows), start=1):
        engagement = to_float(data.get("total_engagement"))
        profile_url = data.get("profile_url")
        values = [
            f"Post {row_idx}" if profile_url else "NA",
            f"{int(to_float(data.get('followers'))):,}",
            f"{int(to_float(data.get('views'))):,}",
            f"{int(to_float(data.get('likes'))):,}",
            f"{int(to_float(data.get('comments'))):,}",
            f"{int(to_float(data.get('shares'))):,}",
            f"{int(to_float(data.get('live_impressions'))):,}",
            f"{to_float(data.get('engagement_rate_by_views')):.2f}",
            f"{to_float(data.get('engagement_rate_by_followers')):.2f}",
        ]
        _fill_data_row(row, values, profile_url)


def _fill_demographics_table(table: Any, rows: list[dict[str, Any]], currency: str) -> None:
    _resize_table(table, len(rows))
    headers = ["URL", "Age", "Gen", "Cntry", "Fw", "NFw", "It Sold", f"Avg. Sell ({currency})", "SKU Or.", f"GMV ({currency})"]
    for cell, header in zip(table.rows[0].cells, headers):
        _replace_cell_text(cell, header)
    for row_idx, (row, data) in enumerate(zip(table.rows[1:], rows), start=1):
        profile_url = data.get("profile_url")
        values = [
            f"Post {row_idx}" if profile_url else "NA",
            str(data.get("customer_age_group") or "-"),
            str(data.get("customer_gender") or "-"),
            str(data.get("country") or "-"),
            f"{to_float(data.get('followers_percentage')):.0f}%",
            f"{to_float(data.get('non_followers_percentage')):.0f}%",
            f"{int(to_float(data.get('items_sold'))):,}",
            f"{to_float(data.get('average_selling_price')):,.2f}",
            f"{int(to_float(data.get('customer_order_count'))):,}",
            f"{to_float(data.get('total_gmv')):,.0f}",
        ]
        _fill_data_row(row, values, profile_url)


def _fill_benchmark_table(table: Any, rows: list[list[str]]) -> None:
    for row, values in zip(table.rows[1:], rows):
        for cell, value in zip(row.cells, values):
            _replace_cell_text(cell, str(value))


def _resize_table(table: Any, body_row_count: int) -> None:
    samples = [deepcopy(row._tr) for row in table.rows[1:]]
    if not samples:
        raise ValueError("Livestream template table has no sample body row")
    for row in list(table.rows[1:]):
        table._tbl.remove(row._tr)
    for idx in range(body_row_count):
        table._tbl.append(deepcopy(samples[idx % len(samples)]))


def _fill_data_row(row: Any, values: list[str], profile_url: Any) -> None:
    for index, (cell, value) in enumerate(zip(row.cells, values)):
        _replace_cell_text(cell, value)
        paragraph = cell.paragraphs[0]
        if index == 0 and profile_url:
            _clear_paragraph_runs(paragraph)
            _add_hyperlink(paragraph, str(profile_url), value)


def _replace_cell_text(cell: Any, text: str) -> None:
    paragraph = cell.paragraphs[0]
    _replace_paragraph(paragraph, text)
    _remove_extra_cell_paragraphs(cell)


def _replace_cell_two_lines(cell: Any, first: str, second: str) -> None:
    paragraph = cell.paragraphs[0]
    _replace_two_lines(paragraph, first, second)
    _remove_extra_cell_paragraphs(cell)


def _remove_extra_cell_paragraphs(cell: Any) -> None:
    for paragraph in list(cell.paragraphs[1:]):
        cell._tc.remove(paragraph._p)


def _replace_last_text_node(paragraph: Any, value: str) -> None:
    nodes = paragraph._p.xpath(".//w:t")
    if not nodes:
        _replace_paragraph(paragraph, value)
    else:
        nodes[-1].text = value


def _replace_paragraph(paragraph: Any, text: str) -> None:
    rpr = _first_run_properties(paragraph)
    _clear_paragraph_runs(paragraph)
    run = paragraph.add_run(str(text))
    if rpr is not None:
        run._r.insert(0, deepcopy(rpr))


def _style_why_paragraph(paragraph: Any, *, bold: bool, color: str = "000000") -> None:
    """Match the standard campaign Why-section typography."""
    for run in paragraph.runs:
        run.font.name = "Poppins"
        run.font.size = Pt(11)
        run.font.color.rgb = RGBColor.from_string(color)
        run.bold = bold


def _style_labeled_paragraph(paragraph: Any, *, size: int) -> None:
    """Keep a bold label and regular explanation in a template paragraph."""
    for index, run in enumerate(paragraph.runs):
        run.font.name = "Poppins"
        run.font.size = Pt(size)
        run.font.color.rgb = RGBColor.from_string("000000")
        run.bold = index == 0


def _replace_two_lines(paragraph: Any, first: str, second: str) -> None:
    first_rpr = _run_properties(paragraph, 0)
    second_rpr = _run_properties(paragraph, -1)
    _clear_paragraph_runs(paragraph)
    first_run = paragraph.add_run(str(first))
    if first_rpr is not None:
        first_run._r.insert(0, deepcopy(first_rpr))
    first_run.add_break()
    second_run = paragraph.add_run(str(second))
    if second_rpr is not None:
        second_run._r.insert(0, deepcopy(second_rpr))


def _replace_labeled_paragraph(paragraph: Any, label: str, body: str) -> None:
    first_rpr = _run_properties(paragraph, 0)
    second_rpr = _run_properties(paragraph, -1)
    _clear_paragraph_runs(paragraph)
    label_run = paragraph.add_run(f"{label}: ")
    if first_rpr is not None:
        label_run._r.insert(0, deepcopy(first_rpr))
    label_run.bold = True
    label_run.font.name = "Poppins"
    body_run = paragraph.add_run(str(body))
    if second_rpr is not None:
        body_run._r.insert(0, deepcopy(second_rpr))
    body_run.bold = False
    body_run.font.name = "Poppins"


def _clear_paragraph_runs(paragraph: Any) -> None:
    for child in list(paragraph._p):
        if child.tag != qn("w:pPr"):
            paragraph._p.remove(child)


def _first_run_properties(paragraph: Any) -> Any:
    return _run_properties(paragraph, 0)


def _run_properties(paragraph: Any, index: int) -> Any:
    runs = paragraph.runs
    if not runs:
        return None
    run = runs[index]
    return run._r.rPr


def _add_hyperlink(paragraph: Any, url: str, text: str) -> None:
    part = paragraph.part
    relationship_id = part.relate_to(
        url,
        "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink",
        is_external=True,
    )
    hyperlink = OxmlElement("w:hyperlink")
    hyperlink.set(qn("r:id"), relationship_id)
    run = OxmlElement("w:r")
    run_properties = OxmlElement("w:rPr")
    color = OxmlElement("w:color")
    color.set(qn("w:val"), "0563C1")
    underline = OxmlElement("w:u")
    underline.set(qn("w:val"), "single")
    run_properties.extend([color, underline])
    run.append(run_properties)
    text_node = OxmlElement("w:t")
    text_node.text = text
    run.append(text_node)
    hyperlink.append(run)
    paragraph._p.append(hyperlink)


def _average(values: list[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def _cost_benchmark_analysis(
    label: str, value: float, benchmark: tuple[float, float], currency: str
) -> str:
    return benchmark_sentence(
        label,
        value,
        benchmark,
        higher_is_better=False,
        currency=currency,
        places=3,
    )


def _restore_preserved_parts(output_path: Path, template_path: Path) -> None:
    """Restore header/media parts that the template contract marks preserve-only."""
    preserve = {
        "word/header1.xml",
        "word/_rels/header1.xml.rels",
        "word/media/image1.png",
        "word/media/image2.png",
    }
    temp_path = output_path.with_suffix(".preserve-parts.tmp.docx")
    with ZipFile(template_path) as source, ZipFile(output_path) as generated, ZipFile(
        temp_path, "w", ZIP_DEFLATED
    ) as rebuilt:
        for item in generated.infolist():
            payload = source.read(item.filename) if item.filename in preserve else generated.read(item.filename)
            rebuilt.writestr(item, payload)
    temp_path.replace(output_path)
