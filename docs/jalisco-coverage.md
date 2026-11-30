# Cobertura de Jalisco

La cobertura de la aplicación usa la clave estatal 14 del Marco Geoestadístico del INEGI, edición de diciembre de 2025. El archivo local conserva el GeoJSON completo del servicio, incluidos los metadatos originales y los polígonos insulares. El Marco Geoestadístico es una referencia cartográfica para el proyecto. INEGI aclara que su producto no establece los límites político-administrativos legales.

- [Fuente INEGI, GeoJSON estatal 14](https://gaia.inegi.org.mx/wscatgeo/v2/geo/mgee/14)
- [Marco Geoestadístico](https://www.inegi.org.mx/programas/mg/)
- [Términos de libre uso de INEGI](https://www.inegi.org.mx/inegi/terminos.html)

La API incorpora `Data/Geography/jalisco-2025.json` como recurso de compilación. La web contiene una copia idéntica en `src/features/report-create/data/jalisco-2025.json`. SHA-256 de ambas copias: `bb9c14aa2f51359882e72613d28b35e20c9e6a897e1e7a6a6638382f212d74e6`. Para actualizar la fuente, verificar la clave, la edición del metadato y el tipo MultiPolygon antes de reemplazar ambos archivos. Comparar sus SHA-256 y repetir las pruebas de borde. El servicio del INEGI se usa para obtener la versión, sin solicitudes durante la operación.

La validación de latitud y longitud usa la geometría [longitud, latitud] y admite puntos interiores y sobre el borde. El buscador de Nominatim usa un rectángulo derivado de la geometría como preselección. La API aplica el polígono a cada candidato y a la publicación con y sin fotos y a la dirección del pin. Los reportes previamente publicados conservan sus coordenadas. No hay cambios de esquema.

Antes de desplegar, revisar el número de reportes previamente publicados que están fuera del contorno usando una copia de datos autorizada. El cliente móvil conserva su filtro local rectangular y la API aplica la nueva regla al recibir sus solicitudes.
