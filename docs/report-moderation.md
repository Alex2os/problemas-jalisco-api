# Moderación de reportes

Antes de desplegar, aplica `database/migrations/006_report_moderation.sql` después de 005 o ejecuta el esquema completo. La migración deja visibles los reportes existentes y crea la lista privada de moderadores vacía. Para habilitar la bandeja, una persona con acceso administrativo a la base asigna el ID de una cuenta existente mediante `INSERT INTO public.report_moderators(user_id) VALUES (<id>) ON CONFLICT DO NOTHING`. Para revocar, elimina esa fila. La API comprueba el permiso en PostgreSQL en cada operación. El registro y los JWT conservan su contrato.

| Método y ruta | Contrato |
| --- | --- |
| POST `/reports/{id}/flags` | JWT. JSON con `reason` y `note` opcional de hasta 500 caracteres. Motivos permitidos: `spam`, `duplicate`, `personal_data`, `offensive`, `other`. Devuelve 200 al recibir la primera denuncia o un reintento por la misma cuenta. |
| GET `/moderation/access` | JWT. Devuelve `{ can_moderate }`. |
| GET `/moderation/reports?beforeId=123` | Moderadores. Hasta 25 reportes ocultos o con denuncias pendientes, ordenados por ID descendente. Devuelve `{ reports, next_before_id }`. |
| GET `/moderation/reports/{id}` | Moderadores. Devuelve `{ report, hidden, version, flags, decisions }`. Muestra hasta 100 denuncias, pendientes primero, y las 20 decisiones más recientes. La identidad de quien denunció queda en la base para deduplicar. |
| GET `/moderation/reports/{id}/photos/{photoId}` | Moderadores. Sirve la foto JPEG incluso si el reporte está oculto. |
| PUT `/moderation/reports/{id}/decision` | Moderadores. JSON con `decision` (`dismiss`, `hide`, `restore`), `reason` de 1–500 caracteres y `expected_version` de la lectura previa. Devuelve 409 si cambió el caso. |

Denunciar no oculta el contenido. Los reportes ocultos salen del mapa, búsqueda, recomendaciones, guardados y listas públicas. El detalle, fotos, comentarios e historial públicos dejan de servirlos. Restaurar recupera su visibilidad y los datos asociados. La decisión y su auditoría se guardan en la misma transacción. El estado cívico y su historial son independientes. Los reportes que ya se habían compartido pueden seguir teniendo copias fuera del servicio.
