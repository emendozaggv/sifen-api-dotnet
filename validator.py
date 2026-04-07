from pathlib import Path
from typing import Optional, Type

from scripts.base_extractor import BaseExtractor
from scripts.grandvision_extractor import GrandVisionExtractor
from scripts.marcolin_extractor import MarcolinExtractor


EXTRACTORS = [
    GrandVisionExtractor,
    MarcolinExtractor,
]


def detect_extractor(pdf_path: Path) -> Optional[Type[BaseExtractor]]:
    """Detecta que extractor puede procesar el PDF."""
    for extractor_class in EXTRACTORS:
        extractor = extractor_class(pdf_path)
        if extractor.can_handle():
            return extractor_class
    return None
