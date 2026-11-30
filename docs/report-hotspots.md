# Zonas críticas

`GET /reports/hotspots?bbox=-103.45,20.62,-103.31,20.76&category=baches` es una lectura pública. `bbox` es obligatorio, en grados decimales y en orden oeste, sur, este, norte. Cada eje admite hasta cuatro grados y la vista debe estar entre ±85° de latitud. `category` es opcional y acepta un identificador activo del catálogo.

Devuelve `{ hotspots: [...] }`. Cada zona incluye `id` (menor ID del grupo), `latitude`, `longitude`, `radius_m` (distancia máxima del centro a un miembro, redondeada hacia arriba), `unresolved_count`, `dominant_category`, `oldest_reported_at` (UTC o nulo), `score` y `points` (ID y coordenadas públicas de sus miembros). Una vista sin grupos devuelve un arreglo vacío. Los IDs se usan para la vista actual y pueden cambiar si cambia el grupo.

Se agrupan reportes visibles en estado `reported` o `still_present` mediante DBSCAN con haversine, radio de vecindad de 300 m y mínimo de tres puntos incluyendo el centro de vecindad. La categoría se filtra antes del cálculo. El puntaje es la suma de un punto por pendiente y un bono lineal por antigüedad de hasta un punto por pendiente a los 30 días. Si falta fecha, solo aporta el punto base. En un empate de categoría se usa orden alfabético por identificador.

La consulta agrega un margen de aproximadamente 667 m alrededor de la vista y devuelve grupos con al menos un punto dentro de ella. Los grupos que se prolongan más allá del margen pueden cambiar al mover el mapa. Devuelve 400 por parámetros inválidos, 422 para más de 4 000 candidatos en la vista ampliada y 429 por concurrencia. Esta ruta usa los campos existentes y comparte sus reglas de visibilidad con el detalle público.
