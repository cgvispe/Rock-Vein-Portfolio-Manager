"""Escribe y lee libros de Excel sencillos sin dependencias: textos, fechas, números y fórmulas.

Los textos van siempre como texto, así que un nombre que empiece por «=» no se ejecuta.
"""

import io
import re
import zipfile
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from xml.sax.saxutils import escape, quoteattr

from defusedxml.ElementTree import fromstring

MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PACKAGE = "http://schemas.openxmlformats.org/package/2006"
HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
# Caracteres que XML no admite y que harían ilegible el libro entero.
INVALID = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")

PLAIN, TITLE, HEADER, MONEY, QUANTITY, RATE, DAY, TOTAL, WRAP = range(9)
STYLES = (
    f'{HEAD}<styleSheet xmlns="{MAIN}"><numFmts count="4">'
    '<numFmt numFmtId="164" formatCode="#,##0.00"/><numFmt numFmtId="165" formatCode="#,##0.####"/>'
    '<numFmt numFmtId="166" formatCode="0.0000##"/><numFmt numFmtId="167" formatCode="dd/mm/yyyy"/>'
    '</numFmts><fonts count="3"><font><sz val="11"/><name val="Calibri"/></font>'
    '<font><b/><sz val="15"/><name val="Calibri"/></font>'
    '<font><b/><sz val="11"/><name val="Calibri"/></font></fonts>'
    '<fills count="3"><fill><patternFill patternType="none"/></fill>'
    '<fill><patternFill patternType="gray125"/></fill><fill><patternFill patternType="solid">'
    '<fgColor rgb="FFE7ECEE"/></patternFill></fill></fills>'
    '<borders count="1"><border/></borders><cellStyleXfs count="1"><xf/></cellStyleXfs>'
    '<cellXfs count="9"><xf/><xf fontId="1" applyFont="1"/>'
    '<xf fontId="2" fillId="2" applyFont="1" applyFill="1" applyAlignment="1">'
    '<alignment vertical="top" wrapText="1"/></xf>'
    '<xf numFmtId="164" applyNumberFormat="1"/><xf numFmtId="165" applyNumberFormat="1"/>'
    '<xf numFmtId="166" applyNumberFormat="1"/><xf numFmtId="167" applyNumberFormat="1"/>'
    '<xf numFmtId="164" fontId="2" applyNumberFormat="1" applyFont="1"/>'
    '<xf applyAlignment="1"><alignment vertical="top" wrapText="1"/></xf></cellXfs></styleSheet>'
)


@dataclass
class Formula:
    text: str
    value: Decimal  # para los visores que no recalculan


@dataclass
class Cell:
    value: str | int | Decimal | date | Formula | None
    style: int = PLAIN


@dataclass
class Sheet:
    name: str
    widths: list[int]
    rows: list[list[Cell]] = field(default_factory=list)
    frozen: int = 0  # filas fijas al desplazarse


def column(index: int) -> str:
    return chr(65 + index) if index < 26 else column(index // 26 - 1) + column(index % 26)


def _cell(ref: str, cell: Cell) -> str:
    value = cell.value
    head = f'<c r="{ref}" s="{cell.style}"'
    if value is None:
        return f"{head}/>"
    if isinstance(value, Formula):
        return f"{head}><f>{escape(value.text)}</f><v>{value.value:f}</v></c>"
    if isinstance(value, date):
        return f"{head}><v>{(value - date(1899, 12, 30)).days}</v></c>"
    if isinstance(value, (int, Decimal)):
        return f"{head}><v>{value:f}</v></c>"
    text = escape(INVALID.sub("", value))
    return f'{head} t="inlineStr"><is><t xml:space="preserve">{text}</t></is></c>'


def _sheet(sheet: Sheet) -> str:
    view = ""
    if sheet.frozen:
        view = (
            f'<sheetViews><sheetView workbookViewId="0"><pane ySplit="{sheet.frozen}" '
            f'topLeftCell="A{sheet.frozen + 1}" activePane="bottomLeft" state="frozen"/>'
            "</sheetView></sheetViews>"
        )
    columns = "".join(
        f'<col min="{i}" max="{i}" width="{w}" customWidth="1"/>'
        for i, w in enumerate(sheet.widths, 1)
    )
    rows = "".join(
        f'<row r="{n}">'
        + "".join(_cell(f"{column(i)}{n}", c) for i, c in enumerate(row))
        + "</row>"
        for n, row in enumerate(sheet.rows, 1)
    )
    return (
        f'{HEAD}<worksheet xmlns="{MAIN}"><sheetPr><pageSetUpPr fitToPage="1"/></sheetPr>{view}'
        f"<cols>{columns}</cols><sheetData>{rows}</sheetData>"
        '<pageSetup paperSize="9" orientation="landscape" fitToWidth="1" fitToHeight="0"/>'
        "</worksheet>"
    )


def write(sheets: list[Sheet]) -> bytes:
    numbers = range(1, len(sheets) + 1)
    kind = "application/vnd.openxmlformats-officedocument.spreadsheetml"
    files = {
        "[Content_Types].xml": f'{HEAD}<Types xmlns="{PACKAGE}/content-types">'
        '<Default Extension="rels" '
        'ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        f'<Override PartName="/xl/workbook.xml" ContentType="{kind}.sheet.main+xml"/>'
        f'<Override PartName="/xl/styles.xml" ContentType="{kind}.styles+xml"/>'
        + "".join(
            f'<Override PartName="/xl/worksheets/sheet{n}.xml" ContentType="{kind}.worksheet+xml"/>'
            for n in numbers
        ) + "</Types>",
        "_rels/.rels": f'{HEAD}<Relationships xmlns="{PACKAGE}/relationships">'
        f'<Relationship Id="rId1" Type="{REL}/officeDocument" Target="xl/workbook.xml"/>'
        "</Relationships>",
        "xl/workbook.xml": f'{HEAD}<workbook xmlns="{MAIN}" xmlns:r="{REL}"><sheets>'
        + "".join(
            f'<sheet name={quoteattr(s.name)} sheetId="{n}" r:id="rId{n}"/>'
            for n, s in zip(numbers, sheets, strict=True)
        ) + '</sheets><calcPr fullCalcOnLoad="1"/></workbook>',
        "xl/_rels/workbook.xml.rels": f'{HEAD}<Relationships xmlns="{PACKAGE}/relationships">'
        + "".join(
            f'<Relationship Id="rId{n}" Type="{REL}/worksheet" Target="worksheets/sheet{n}.xml"/>'
            for n in numbers
        ) + f'<Relationship Id="rId{len(sheets) + 1}" Type="{REL}/styles" Target="styles.xml"/>'
        "</Relationships>",
        "xl/styles.xml": STYLES,
    }
    for n, sheet in zip(numbers, sheets, strict=True):
        files[f"xl/worksheets/sheet{n}.xml"] = _sheet(sheet)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as book:
        for name, text in files.items():
            book.writestr(name, text)
    return out.getvalue()


def rows(content: bytes, sheet: str) -> list[dict[str, str]]:
    """Lee una hoja: por cada fila, el texto de cada columna con dato. Las fórmulas, su valor."""
    with zipfile.ZipFile(io.BytesIO(content)) as book:
        shared = [
            "".join(t.text or "" for t in item.iter(f"{{{MAIN}}}t"))
            for item in fromstring(book.read("xl/sharedStrings.xml"))
        ]
        found = next(
            s for s in fromstring(book.read("xl/workbook.xml")).iter(f"{{{MAIN}}}sheet")
            if s.get("name") == sheet
        )
        target = next(
            r.get("Target", "") for r in fromstring(book.read("xl/_rels/workbook.xml.rels"))
            if r.get("Id") == found.get(f"{{{REL}}}id")
        )
        path = target.lstrip("/") if target.startswith("/") else f"xl/{target}"
        out = []
        for row in fromstring(book.read(path)).iter(f"{{{MAIN}}}row"):
            cells = {}
            for cell in row:
                value = cell.find(f"{{{MAIN}}}v")
                if value is not None and value.text:
                    column = cell.get("r", "").rstrip("0123456789")
                    text = shared[int(value.text)] if cell.get("t") == "s" else value.text
                    cells[column] = text
            out.append(cells)
        return out
