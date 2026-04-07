from __future__ import annotations

import logging
import shutil
from datetime import datetime
from pathlib import Path
from typing import Dict, List

import pandas as pd

from validator import detect_extractor


def _setup_logger(logs_dir: Path) -> logging.Logger:
    logs_dir.mkdir(exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_file = logs_dir / f"orquestador_{timestamp}.log"

    logger = logging.getLogger("orquestador_facturas")
    logger.setLevel(logging.INFO)
    logger.handlers.clear()

    formatter = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")

    file_handler = logging.FileHandler(log_file, encoding="utf-8")
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)

    stream_handler = logging.StreamHandler()
    stream_handler.setFormatter(formatter)
    logger.addHandler(stream_handler)

    logger.info("Log inicializado en %s", log_file)
    return logger


def process_all_pdfs() -> None:
    """Orquestador principal: detecta extractor por PDF y genera un Excel consolidado."""
    procesar_dir = Path("procesar")
    leido_dir = Path("Leido")
    errores_dir = Path("Errores")
    reportes_dir = Path("Reportes")
    logs_dir = Path("logs")

    for dir_path in (procesar_dir, leido_dir, errores_dir, reportes_dir, logs_dir):
        dir_path.mkdir(exist_ok=True)

    logger = _setup_logger(logs_dir)

    pdf_files = sorted([path for path in procesar_dir.iterdir() if path.is_file() and path.suffix.lower() == ".pdf"])
    if not pdf_files:
        logger.warning("No se encontraron PDFs en la carpeta 'procesar/'.")
        return

    logger.info("Se encontraron %s PDF(s) para procesar", len(pdf_files))

    all_rows: List[Dict[str, object]] = []
    headers_list: List[Dict[str, object]] = []
    success_count = 0
    no_extractor_count = 0
    error_count = 0

    for pdf_path in pdf_files:
        logger.info("Procesando: %s", pdf_path.name)
        extractor_class = detect_extractor(pdf_path)

        if not extractor_class:
            no_extractor_count += 1
            logger.warning("No se encontro extractor para este PDF: %s", pdf_path.name)
            _safe_move(pdf_path, errores_dir / pdf_path.name)
            continue

        try:
            extractor = extractor_class(pdf_path)
            header, items = extractor.process()
            header.setdefault("provider", extractor.get_provider_name())
            header.setdefault("file_name", pdf_path.name)

            # Compatibilidad hacia atras por si algun extractor usa source_file.
            if "source_file" in header and "file_name" not in header:
                header["file_name"] = header.get("source_file", pdf_path.name)
            header.pop("source_file", None)

            headers_list.append(header)
            invoice_number = header.get("invoice_number", "")
            for item in items:
                detail_row = {
                    "invoice_number": invoice_number,
                    "page_number": item.get("page_number", ""),
                    "sales_order_item": item.get("sales_order_item", ""),
                    "article_nr": item.get("article_nr", ""),
                    "ean": item.get("ean", ""),
                    "description": item.get("description", ""),
                    "quantity": item.get("quantity", 0),
                    "unit_price": item.get("unit_price", 0.0),
                    "item_amount": item.get("item_amount", 0.0),
                }
                all_rows.append(detail_row)

            success_count += 1
            logger.info("[OK] %s: %s item(s) extraidos", extractor.get_provider_name(), len(items))
            _safe_move(pdf_path, leido_dir / pdf_path.name)
        except Exception as exc:
            error_count += 1
            logger.exception("Error procesando %s: %s", pdf_path.name, exc)
            _safe_move(pdf_path, errores_dir / pdf_path.name)

    if not headers_list and not all_rows:
        logger.warning("No se genero ningun archivo: no hubo datos extraidos.")
        logger.warning(
            "Resumen ejecucion -> exitos: %s | sin extractor: %s | con error: %s",
            success_count,
            no_extractor_count,
            error_count,
        )
        return

    output_file = reportes_dir / f"Facturas_{datetime.now():%d%m%Y_%H%M%S}.xlsx"

    with pd.ExcelWriter(output_file, engine="openpyxl") as writer:
        df_headers = pd.DataFrame(headers_list)
        df_headers.to_excel(writer, sheet_name="Encabezados", index=False)

        df_details = pd.DataFrame(all_rows)
        df_details.to_excel(writer, sheet_name="Detalle", index=False)

    logger.info("Excel generado: %s", output_file)
    logger.info("Encabezados: %s factura(s)", len(headers_list))
    logger.info("Detalle: %s fila(s)", len(all_rows))
    logger.info(
        "Resumen ejecucion -> exitos: %s | sin extractor: %s | con error: %s",
        success_count,
        no_extractor_count,
        error_count,
    )


def _safe_move(source: Path, destination: Path) -> None:
    if destination.exists():
        destination.unlink()
    shutil.move(str(source), str(destination))


if __name__ == "__main__":
    process_all_pdfs()
