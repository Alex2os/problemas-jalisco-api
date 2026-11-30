# Historial del mapa

`GET /reports/timeline?from=2026-08-01&to=2026-10-29&category=baches` es público. Las fechas son inclusivas en America/Mexico_City, formato YYYY-MM-DD. Admite hasta 90 días, sin fechas futuras. La categoría opcional usa el catálogo activo y reconoce reportes históricos bajo sus categorías actuales.

Devuelve `start_at`, `end_exclusive` (UTC) y `reports`, ordenados por creación e ID. Cada reporte tiene `id`, `latitude`, `longitude`, `category`, `created_at`, `tracked_from`, `initially_resolved`, `resolved_at` y `changes`. `resolved_at` indica la resolución observada en el rango si el último cambio dejó el reporte resuelto, o es nulo. El estado inicial precede al inicio del rango o corresponde al primer estado registrado si el seguimiento empieza durante el rango. Cada cambio tiene `at`, `resolved` y `version`, ordenados por fecha y versión. Solo se incluyen cambios que cruzan entre abierto y resuelto. Un reporte está abierto en T cuando `tracked_from <= T` y el último estado aplicable está abierto.

Los ocultos, los reportes sin fecha de creación ni estado verificable y los ya resueltos antes del rango que no reabren en él quedan fuera. En reportes antiguos con una entrada de backfill, el seguimiento empieza en la fecha de esa entrada y su estado representa una observación inicial, no una reparación fechada. Las fechas de creación sin zona se interpretan con la zona de la sesión PostgreSQL.

Devuelve 400 para entradas inválidas, 422 cuando la selección supera 4 000 reportes o 24 000 filas de historial y 429 por concurrencia. La API no devuelve resultados parciales. No requiere cambios de esquema.

Para una base de demostración se puede usar `psql -v demo_user_id=<id> -f tests/timeline_demo.sql` con una cuenta existente. El script crea seis reportes ficticios en los últimos 82 días. Una zona desaparece y vuelve por reapertura, mientras otra permanece activa al final.
