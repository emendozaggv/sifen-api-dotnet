from __future__ import annotations

import re
from pathlib import Path
from typing import Dict, List, Tuple

import pdfplumber

from .base_extractor import BaseExtractor


class MarcolinExtractor(BaseExtractor):
    """Extractor para facturas Marcolin dentro del flujo generico multi-proveedor."""

    def __init__(self, pdf_path: Path):
        super().__init__(pdf_path)

    def get_provider_name(self) -> str:
        return "Marcolin"

    def can_handle(self) -> bool:
        try:
            with pdfplumber.open(self.pdf_path) as pdf:
                text = "\n".join((page.extract_text() or "") for page in pdf.pages[:2])
            normalized_name = self.pdf_path.name.upper()
            return bool(re.search(r"\bMARCOLIN\b", text, re.IGNORECASE)) or normalized_name.startswith("INV#")
        except Exception:
            return False

    def extract_header(self) -> Dict[str, object]:
        all_text = self._load_all_text()
        invoice_number, invoice_date = self._extract_invoice_and_date(all_text)
        summary_rows = self._extract_commodity_summary(all_text)
        items = self.extract_items()
        validation_status, validation_message = self._validate_integrity(items, summary_rows)

        return {
            "provider": self.get_provider_name(),
            "file_name": self.pdf_path.name,
            "invoice_number": invoice_number,
            "invoice_date": invoice_date,
            "buyer_name": "",
            "seller_name": "Marcolin SpA",
            "ship_to_branch": self._extract_shipto_branch(all_text),
            "total_payable": self._extract_total_amount_eur(all_text),
            "references": self._extract_references(all_text),
            "validation_status": validation_status,
            "validation_message": validation_message,
        }

    def extract_items(self) -> List[Dict[str, object]]:
        items: List[Dict[str, object]] = []
        seen = set()

        with pdfplumber.open(self.pdf_path) as pdf:
            for page in pdf.pages:
                page_text = page.extract_text() or ""
                if not page_text.strip():
                    continue

                invoice_number, _ = self._extract_invoice_and_date(page_text)
                page_number = self._extract_page_number(page_text)

                for line in page_text.splitlines():
                    stripped = self._normalize_spaces(line)
                    if not stripped or re.search(r"Packaging\s+fees\s*:", stripped, re.IGNORECASE):
                        continue

                    match = self._item_pattern().match(stripped)
                    if not match:
                        continue

                    item = {
                        "page_number": page_number,
                        "sales_order_item": "",
                        "article_nr": match.group(1),
                        "ean": "",
                        "description": self._normalize_spaces(match.group(2)),
                        "quantity": int(self._parse_euro_number(match.group(4))),
                        "unit_price": self._parse_euro_number(match.group(5)),
                        "item_amount": self._parse_euro_number(match.group(6)),
                        "origin_country": match.group(3),
                        "invoice_number": invoice_number,
                    }

                    key = (
                        item["invoice_number"],
                        item["page_number"],
                        item["article_nr"],
                        item["description"],
                        item["quantity"],
                        item["item_amount"],
                    )
                    if key in seen:
                        continue
                    seen.add(key)
                    items.append(item)

        return items

    def extract_tariff_summary(self) -> List[Dict[str, object]]:
        return self._extract_commodity_summary(self._load_all_text())

    def extract_packaging_fee_total(self) -> float:
        return self._extract_packaging_fee(self._load_all_text())

    def _load_all_text(self) -> str:
        parts: List[str] = []
        with pdfplumber.open(self.pdf_path) as pdf:
            for page in pdf.pages:
                text = page.extract_text() or ""
                if text:
                    parts.append(text)
        return "\n".join(parts)

    @staticmethod
    def _normalize_spaces(text: str) -> str:
        return re.sub(r"\s+", " ", text).strip()

    @staticmethod
    def _parse_euro_number(raw: str) -> float:
        if raw is None:
            return 0.0
        text = str(raw).strip()
        if not text:
            return 0.0

        cleaned = re.sub(r"[^0-9,.-]", "", text)
        if not cleaned:
            return 0.0

        if "," in cleaned and "." in cleaned:
            cleaned = cleaned.replace(".", "").replace(",", ".")
        elif "," in cleaned:
            cleaned = cleaned.replace(",", ".")

        try:
            return float(cleaned)
        except ValueError:
            return 0.0

    @staticmethod
    def _extract_invoice_and_date(text: str) -> Tuple[str, str]:
        match = re.search(r"Invoice\s+(\d+)\s+([0-9]{2}\.[0-9]{2}\.[0-9]{4})\s+(\d+\s*/\s*\d+)", text, re.IGNORECASE)
        if not match:
            return "", ""
        return match.group(1), match.group(2)

    @staticmethod
    def _extract_page_number(text: str) -> int:
        match = re.search(r"Invoice\s+\d+\s+[0-9]{2}\.[0-9]{2}\.[0-9]{4}\s+(\d+)\s*/\s*\d+", text, re.IGNORECASE)
        if not match:
            return 0
        try:
            return int(match.group(1))
        except ValueError:
            return 0

    def _extract_shipto_branch(self, text: str) -> str:
        stem = self.pdf_path.stem
        suffix_match = re.search(r"-\s*(.+)$", stem)
        if suffix_match:
            return self._normalize_spaces(suffix_match.group(1))

        ship_to_block = re.search(r"Ship\s+to\s*:\s*(.+?)(?:Bill\s+to\s*:|\n\n|$)", text, re.IGNORECASE | re.DOTALL)
        if not ship_to_block:
            return ""
        lines = [self._normalize_spaces(line) for line in ship_to_block.group(1).splitlines() if self._normalize_spaces(line)]
        if len(lines) >= 2:
            return lines[1].split()[0]
        return lines[0] if lines else ""

    def _extract_total_amount_eur(self, text: str) -> float:
        matches = re.findall(r"Total\s+amount\s*:\s*([0-9\.,]+)\s*EUR", text, re.IGNORECASE)
        if matches:
            return self._parse_euro_number(matches[-1])
        match = re.search(r"Tot\.Fiscal\s+amount\s*:\s*[0-9\.,]+\s+VAT\s+Total\s*:\s*[0-9\.,]+\s+Total\s+amount\s*:\s*([0-9\.,]+)", text, re.IGNORECASE)
        if match:
            return self._parse_euro_number(match.group(1))
        return 0.0

    def _extract_packaging_fee(self, text: str) -> float:
        values = re.findall(r"Packaging\s+fees\s*:\s*([0-9\.,]+)", text, re.IGNORECASE)
        return sum(self._parse_euro_number(value) for value in values)

    def _extract_references(self, text: str) -> str:
        match = re.search(
            r"References\s*:\s*(.+?)(?=\n(?:[A-Z0-9\-]{4,}\s+.+?\s+[A-Z]{2}\s+[0-9]+(?:[\.,][0-9]+)?\s+PC\s+[0-9\.,]+\s+[0-9\.,]+|Packaging\s+fees\s*:|TOTAL\s+BY\s+COMMODITY\s+CODE:)|\Z)",
            text,
            re.IGNORECASE | re.DOTALL,
        )
        if not match:
            return ""
        return self._normalize_spaces(match.group(1))

    def _extract_commodity_summary(self, text: str) -> List[Dict[str, object]]:
        rows: List[Dict[str, object]] = []
        invoice_number, _ = self._extract_invoice_and_date(text)
        block_match = re.search(
            r"TOTAL\s+BY\s+COMMODITY\s+CODE\s*:\s*\n\s*Comm\.code\s+Description\s+Nr\.\s*pieces\s+Value\s*\n(.+?)\n\s*TOTAL\s+BY\s+COUNTRY\s+OF\s+ORIGIN\s*:",
            text,
            re.IGNORECASE | re.DOTALL,
        )
        if not block_match:
            return rows

        for line in block_match.group(1).splitlines():
            stripped = self._normalize_spaces(line)
            if not stripped:
                continue
            match = re.match(r"^(\d+)\s+(.+?)\s+([0-9\.,]+)\s+PC\s+([0-9\.,]+)$", stripped, re.IGNORECASE)
            if not match:
                continue
            rows.append(
                {
                    "invoice_number": invoice_number,
                    "commodity_code": match.group(1),
                    "description": self._normalize_spaces(match.group(2)),
                    "number_pieces": self._parse_euro_number(match.group(3)),
                    "value_eur": self._parse_euro_number(match.group(4)),
                }
            )
        return rows

    def _validate_integrity(self, items: List[Dict[str, object]], summary_rows: List[Dict[str, object]]) -> Tuple[str, str]:
        if not items and not summary_rows:
            return "WARNING", "Sin items ni resumen arancelario para validar."
        if not summary_rows:
            return "WARNING", "No se encontro bloque TOTAL BY COMMODITY CODE."

        items_qty_total = sum(float(item.get("quantity", 0) or 0) for item in items)
        summary_qty_total = sum(float(row.get("number_pieces", 0) or 0) for row in summary_rows)
        if abs(items_qty_total - summary_qty_total) > 0.001:
            return "WARNING", f"Discrepancia cantidades: Items={items_qty_total:.2f} vs Resumen_Arancelario={summary_qty_total:.2f}"
        return "OK", "Consistencia OK entre Items y Resumen_Arancelario."

    @staticmethod
    def _item_pattern() -> re.Pattern[str]:
        return re.compile(
            r"^([A-Z0-9\-]{4,})\s+(.+?)\s+([A-Z]{2})\s+([0-9]+(?:[\.,][0-9]+)?)\s+PC\s+([0-9\.,]+)\s+([0-9\.,]+)$",
            re.IGNORECASE,
        )
