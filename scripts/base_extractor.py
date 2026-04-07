from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path
from typing import Dict, List, Tuple

import pdfplumber


class BaseExtractor(ABC):
    """Clase base para todos los extractores de facturas."""

    def __init__(self, pdf_path: Path):
        self.pdf_path = pdf_path
        self.raw_text = ""
        self.header_data: Dict[str, object] = {}
        self.items: List[Dict[str, object]] = []

    @abstractmethod
    def can_handle(self) -> bool:
        """Determina si este extractor puede procesar el PDF."""

    @abstractmethod
    def extract_header(self) -> Dict[str, object]:
        """Extrae los datos de cabecera de la factura."""

    @abstractmethod
    def extract_items(self) -> List[Dict[str, object]]:
        """Extrae las lineas de detalle de la factura."""

    @abstractmethod
    def get_provider_name(self) -> str:
        """Retorna el nombre del proveedor."""

    def process(self) -> Tuple[Dict[str, object], List[Dict[str, object]]]:
        """Procesa el PDF completo y retorna (header, items)."""
        self.load_text()
        self.header_data = self.extract_header()
        self.items = self.extract_items()
        return self.header_data, self.items

    def load_text(self) -> None:
        """Carga el texto del PDF usando la pagina principal cuando sea posible."""
        self.raw_text = ""
        with pdfplumber.open(self.pdf_path) as pdf:
            for page in pdf.pages:
                text = page.extract_text() or ""
                if text and self._is_main_page(text):
                    self.raw_text = text
                    break

            if not self.raw_text:
                chunks: List[str] = []
                for page in pdf.pages:
                    text = page.extract_text() or ""
                    if text:
                        chunks.append(text)
                self.raw_text = "\n".join(chunks)

    def _is_main_page(self, text: str) -> bool:
        """Determina si una pagina es principal; se puede sobrescribir por extractor."""
        upper = text.upper()
        return "COMMERCIAL INVOICE" in upper or "FACTURA" in upper
