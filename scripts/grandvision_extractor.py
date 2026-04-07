from __future__ import annotations

import re
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import pdfplumber

from .base_extractor import BaseExtractor


class GrandVisionExtractor(BaseExtractor):
    """Extractor para facturas formato GrandVision/Luxottica."""

    def __init__(self, pdf_path: Path):
        super().__init__(pdf_path)

    def get_provider_name(self) -> str:
        return "GrandVision"

    def can_handle(self) -> bool:
        try:
            with pdfplumber.open(self.pdf_path) as pdf:
                text = "\n".join((page.extract_text() or "") for page in pdf.pages[:2])
            normalized = text.upper().replace(" ", "")
            return (
                "COMMERCIALINVOICE" in normalized
                and "COMMERCIALINVOICE#:" in normalized
                and ("LUXOTTICA" in normalized or "BICCODE" in normalized)
            )
        except Exception:
            return False

    def extract_header(self) -> Dict[str, object]:
        first_page_table: Optional[List[List[Optional[str]]]] = None
        full_text_parts: List[str] = []

        with pdfplumber.open(self.pdf_path) as pdf:
            for page in pdf.pages:
                text = page.extract_text() or ""
                if text:
                    full_text_parts.append(text)
                if first_page_table is None:
                    tables = page.extract_tables() or []
                    if tables:
                        first_page_table = tables[0]

        all_text = "\n".join(full_text_parts)
        buyer_name = ""
        buyer_address = ""
        buyer_tax_id = ""
        seller_name = ""
        seller_address = ""

        if first_page_table and len(first_page_table) > 1:
            buyer_cell = first_page_table[1][0] if len(first_page_table[1]) > 0 else ""
            seller_cell = first_page_table[1][7] if len(first_page_table[1]) > 7 else ""
            buyer_name, buyer_address, buyer_tax_id = self._parse_party_cell(str(buyer_cell or ""))
            seller_name, seller_address, _ = self._parse_party_cell(str(seller_cell or ""))

        return {
            "provider": self.get_provider_name(),
            "source_file": self.pdf_path.name,
            "invoice_number": self._extract_pattern(all_text, [r"Commercial\s*Invoice\s*#\s*:?\s*(\d+)"]),
            "invoice_date": self._extract_pattern(all_text, [r"Invoice\s*Date\s*:?\s*([0-9]{2}\.[0-9]{2}\.[0-9]{4})"]),
            "housebank": self._extract_pattern(all_text, [r"House\s*bank\s*:?\s*([A-Za-z\.\s]+)"])
            or self._extract_pattern(all_text, [r"Housebank\s*:?\s*([A-Za-z\.\s]+)"]),
            "bic_code": self._extract_pattern(all_text, [r"BIC\s*Code\s*:?\s*([A-Z0-9]+)"]),
            "iban_code": self._extract_pattern(all_text, [r"IBAN\s*Code\s*:?\s*([A-Z0-9]+)"]),
            "incoterm": self._extract_pattern(all_text, [r"Incoterm\s*:?\s*([A-Za-z\s]+)"]),
            "payment_term": self._extract_pattern(
                all_text,
                [r"(?:Term\s*of\s*Payment|Payment\s*Term)\s*:?\s*([A-Za-z0-9\s]+)"],
            ),
            "buyer_name": buyer_name,
            "buyer_address": buyer_address,
            "buyer_tax_id": buyer_tax_id
            or self._extract_pattern(all_text, [r"VAT\s*/?\s*Tax\s*ID\s*:?\s*([A-Z0-9\-]+)"]),
            "seller_name": seller_name,
            "seller_address": seller_address,
            "fob_value": self._extract_amount_after_label(all_text, r"FOB\s*Value"),
            "transport_value": self._extract_amount_after_label(all_text, r"(?:Transport|Freight)\s*Value"),
            "total_cpt_value": self._extract_amount_after_label(all_text, r"(?:CPT|CFR)\s*/?\s*(?:CFR)?\s*Value"),
            "total_payable": self._extract_amount_after_label(all_text, r"Total\s*Payable\s*Amount")
            or self._extract_amount_after_label(all_text, r"Total\s*Payable"),
            "total_vat": self._extract_amount_after_label(all_text, r"Total\s*VAT\s*Amount")
            or self._extract_amount_after_label(all_text, r"Total\s*VAT"),
            "total_quantity_invoice": int(
                self._parse_euro_number(self._extract_pattern(all_text, [r"Total\s*Qty\s*:?\s*([0-9\.,]+)"]))
                or self._parse_euro_number(
                    self._extract_pattern(all_text, [r"Total\s*Quantity\s*(?:Invoice)?\s*:?\s*([0-9\.,]+)"])
                )
            ),
        }

    def extract_items(self) -> List[Dict[str, object]]:
        items: List[Dict[str, object]] = []
        seen_item_keys = set()
        seen_page_signatures = set()

        with pdfplumber.open(self.pdf_path) as pdf:
            for page_number, page in enumerate(pdf.pages, start=1):
                page_text = page.extract_text() or ""
                if not page_text.strip():
                    continue

                if not self._extract_pattern(page_text, [r"Commercial\s*Invoice\s*#\s*:?\s*(\d+)"]):
                    continue

                signature = self._page_signature_for_dedup(page)
                if signature and signature in seen_page_signatures:
                    continue
                if signature:
                    seen_page_signatures.add(signature)

                for item in self._extract_items_from_tables(page):
                    item["page_number"] = page_number
                    key = (
                        item["page_number"],
                        item["sales_order_item"],
                        item["article_nr"],
                        item["ean"],
                        item["quantity"],
                        item["item_amount"],
                    )
                    if key in seen_item_keys:
                        continue
                    seen_item_keys.add(key)
                    items.append(item)

        return items

    def _is_main_page(self, text: str) -> bool:
        return "COMMERCIAL INVOICE" in text.upper()

    @staticmethod
    def _normalize_spaces(text: str) -> str:
        return re.sub(r"\s+", " ", text).strip()

    def _extract_pattern(self, text: str, patterns: Sequence[str], flags: int = re.IGNORECASE) -> str:
        for pattern in patterns:
            match = re.search(pattern, text, flags)
            if match:
                return self._normalize_spaces(match.group(1))
        return ""

    def _parse_euro_number(self, raw: str) -> float:
        if not raw:
            return 0.0

        cleaned = re.sub(r"[^0-9,.-]", "", raw)
        if not cleaned:
            return 0.0

        if "," in cleaned and "." in cleaned:
            cleaned = cleaned.replace(".", "").replace(",", ".")
        elif "," in cleaned:
            cleaned = cleaned.replace(",", ".")
        elif cleaned.count(".") > 1:
            parts = cleaned.split(".")
            cleaned = "".join(parts[:-1]) + "." + parts[-1]

        try:
            return float(cleaned)
        except ValueError:
            return 0.0

    def _extract_amount_after_label(self, text: str, label_pattern: str) -> float:
        number_pattern = r"([0-9]{1,3}(?:\.[0-9]{3})*,[0-9]{2}|[0-9]+,[0-9]{2}|[0-9]+(?:\.[0-9]+)?)"
        match = re.search(rf"{label_pattern}\s*:?\s*{number_pattern}", text, re.IGNORECASE)
        if not match:
            return 0.0
        return self._parse_euro_number(match.group(1))

    def _parse_party_cell(self, cell_text: str) -> Tuple[str, str, str]:
        lines = [self._normalize_spaces(line) for line in (cell_text or "").splitlines() if self._normalize_spaces(line)]
        if not lines:
            return "", "", ""

        name = lines[0]
        tax_id = ""
        address_lines: List[str] = []

        for line in lines[1:]:
            if re.search(r"country\s*:?", line, re.IGNORECASE):
                continue
            tax_match = re.search(r"VAT\s*/?\s*Tax\s*ID\s*:?\s*([A-Z0-9\-]+)", line, re.IGNORECASE)
            if tax_match:
                tax_id = tax_match.group(1)
                continue
            address_lines.append(line)

        return name, ", ".join(address_lines), tax_id

    def _extract_items_from_tables(self, page: pdfplumber.page.Page) -> List[Dict[str, object]]:
        extracted: List[Dict[str, object]] = []
        seen = set()

        for table in page.extract_tables() or []:
            for row in table:
                if not row:
                    continue

                cells = [self._normalize_spaces(str(cell)) if cell is not None else "" for cell in row]
                if len(cells) < 15:
                    continue

                if not (cells[0].isdigit() and cells[1].isdigit() and cells[2].isdigit() and cells[6].isdigit()):
                    continue

                item = {
                    "sales_order_item": cells[1],
                    "article_nr": cells[2],
                    "ean": cells[6],
                    "description": cells[8],
                    "quantity": int(self._parse_euro_number(cells[10])),
                    "unit_price": self._parse_euro_number(cells[12]),
                    "item_amount": self._parse_euro_number(cells[14]),
                }

                key = (
                    item["sales_order_item"],
                    item["article_nr"],
                    item["ean"],
                    item["quantity"],
                    item["item_amount"],
                )
                if key in seen:
                    continue
                seen.add(key)
                extracted.append(item)

        return extracted

    def _page_signature_for_dedup(self, page: pdfplumber.page.Page) -> str:
        signatures: List[str] = []
        for table in page.extract_tables() or []:
            for row in table:
                if not row:
                    continue
                cells = [self._normalize_spaces(str(cell)) if cell is not None else "" for cell in row]
                if len(cells) < 15:
                    continue
                if cells[0].isdigit() and cells[1].isdigit() and cells[2].isdigit() and cells[6].isdigit():
                    signatures.append("|".join([cells[1], cells[2], cells[6], cells[10], cells[14]]))
        return "||".join(signatures)
