# Sistema de Extracción de Facturas PDF

Arquitectura escalable para procesar múltiples formatos de proveedores y generar reportes en Excel.

## Instalación

```bash
pip install -r requirements.txt
```

## Estructura

```text
proyecto/
├── procesar/                    # PDFs de entrada
├── Leido/                       # PDFs procesados correctamente
├── Errores/                     # PDFs que no pudieron procesarse
├── Reportes/                    # Archivos Excel de salida
├── logs/                        # Logs de ejecucion del orquestador
├── scripts/
│   ├── __init__.py
│   ├── base_extractor.py
│   ├── grandvision_extractor.py
│   └── marcolin_extractor.py
├── validator.py
├── main.py
├── old/                         # Scripts legacy fuera del flujo principal
├── requirements.txt
└── README.md
```

## Uso

1. Colocar PDFs en `procesar/`.
2. Ejecutar:

```bash
python main.py
```

3. Revisar archivo Excel generado en `Reportes/`.
4. Revisar logs en `logs/` (incluye PDFs sin extractor o con error).

## Salida

Se genera un Excel `Facturas_DDMMYYYY_HHMMSS.xlsx` con dos hojas:

- `Encabezados`: una fila por factura.
- `Detalle`: una fila por ítem, incluyendo `page_number`.

## Agregar nuevos proveedores

1. Crear un nuevo extractor en `scripts/` heredando de `BaseExtractor`.
2. Implementar `can_handle`, `extract_header`, `extract_items`, `get_provider_name`.
3. Registrar la clase en `validator.py` dentro de `EXTRACTORS`.
