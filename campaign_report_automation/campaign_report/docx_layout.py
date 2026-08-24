from __future__ import annotations

from typing import Any, Sequence

from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Twips


EMU_PER_TWIP = 635


def usable_page_width_twips(section: Any) -> int:
    """Return the width between the section's left and right page margins."""
    return int(
        (section.page_width - section.left_margin - section.right_margin)
        / EMU_PER_TWIP
    )


def center_table_on_page(
    table: Any,
    section: Any,
    column_weights: Sequence[float] | None = None,
) -> list[int]:
    """Center a fixed-width table and fit it exactly between the page margins."""
    if not table.columns:
        return []
    if column_weights is None:
        column_weights = [float(column.width or 1) for column in table.columns]
    if len(column_weights) != len(table.columns):
        raise ValueError("Column weight count must match the table column count.")
    if any(weight <= 0 for weight in column_weights):
        raise ValueError("Table column weights must be positive.")

    total_width = usable_page_width_twips(section)
    weight_total = sum(column_weights)
    widths = [round(total_width * weight / weight_total) for weight in column_weights]
    widths[-1] += total_width - sum(widths)

    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    table.allow_autofit = False
    tbl_pr = table._tbl.tblPr
    _set_width_element(tbl_pr, "w:tblW", total_width)
    _set_width_element(tbl_pr, "w:tblInd", 0)

    layout = tbl_pr.find(qn("w:tblLayout"))
    if layout is None:
        layout = OxmlElement("w:tblLayout")
        tbl_pr.append(layout)
    layout.set(qn("w:type"), "fixed")

    grid_columns = table._tbl.xpath("./w:tblGrid/w:gridCol")
    for index, width in enumerate(widths):
        table.columns[index].width = Twips(width)
        if index < len(grid_columns):
            grid_columns[index].set(qn("w:w"), str(width))
        for cell in table.columns[index].cells:
            _set_width_element(cell._tc.get_or_add_tcPr(), "w:tcW", width)
    return widths


def _set_width_element(parent: Any, tag: str, width: int) -> None:
    element = parent.find(qn(tag))
    if element is None:
        element = OxmlElement(tag)
        parent.append(element)
    element.set(qn("w:type"), "dxa")
    element.set(qn("w:w"), str(width))
