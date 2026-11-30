# Ruta con reportes

`POST /routes/reports` requiere sesión mediante Bearer JWT. El cuerpo JSON contiene `origin` y `destination`, cada uno con `latitude` y `longitude`, `mode` (`car`, `bike` o `walk`) y `alternatives` (booleano opcional, verdadero por defecto). Se exigen dos puntos en el polígono de Jalisco, separados por al menos 10 m. La aplicación admite trayectos de hasta 150 km. El servicio puede pasar por un estado vecino y solo compara con los reportes disponibles en Problemas Jalisco.

La respuesta contiene `message`, `alternatives_limited` y `routes`. Cada ruta tiene `id`, `polyline` con pares [longitud, latitud] en GeoJSON, `duration_s`, `distance_m`, `score`, `summary_by_category` y `reports`. Cada reporte incluye ID, título nullable, categoría, coordenadas, `distance_from_start_m` y `distance_to_route_m`. El mismo reporte cuenta una vez por ruta y los resultados se ordenan por avance desde el origen e ID. Los metros de avance se estiman sobre la polilínea. Las distancias y duraciones totales vienen de ORS.

El backend filtra candidatos abiertos y visibles con un rectángulo parametrizado y aplica una cuadrícula de segmentos para medir distancia al tramo. El margen es 50 m en auto, 35 m en bici y 30 m a pie. Los pesos se suman por ruta.

| Reporte | Auto | Bici | A pie |
| --- | ---: | ---: | ---: |
| Baches | 2 | 4 | 1 |
| Semáforos | 3 | 3 | 1 |
| Agua y drenaje | 1 | 2 | 2 |
| Alumbrado y árboles | 1 | 1 | 2 |
| Otras categorías | 1 | 1 | 1 |

Una ruta válida puede traer cero reportes. La proximidad puede incluir calles paralelas o pasos a desnivel y el puntaje describe los reportes registrados, sin estimar seguridad. El peso de alumbrado es fijo y la aplicación no recibe una hora de salida.

Devuelve 400 para datos inválidos, 401 sin sesión válida, 422 cuando no hay conexión, se excede el alcance o quedan más de 10 000 candidatos, 429 con `Retry-After` al topar un límite y 503 cuando el proveedor está deshabilitado, falla o envía datos inválidos. Se aplica `no-store`. La aplicación no persiste solicitudes, coordenadas de viaje ni respuestas, y no incluye identidad de usuario en la solicitud a ORS. Evita capturar el cuerpo en registros o trazas.

## Proveedor

- Configura `Routing__ApiKey` como secreto del backend. Sin llave, el endpoint devuelve 503 y el resto de la API sigue disponible.
- `Routing__BaseUrl` por defecto es `https://api.heigit.org/openrouteservice/v2/`. ORS recibe un POST a `directions/{profile}/geojson` con `driving-car`, `cycling-regular` o `foot-walking`. [Anuncio oficial de URL](https://ask.openrouteservice.org/t/deprecating-api-openrouteservice-org-in-favour-of-api-heigit-org/7912)
- El comparativo solicita y devuelve hasta dos rutas. ORS limita las alternativas a 100 km. El backend pide una sola ruta para trayectos con más de 100 km en línea recta o si ORS rechaza la consulta de alternativas por límite. Ese segundo intento también consume cuota y comparte el límite total de ocho segundos. [Restricciones](https://openrouteservice.org/restrictions/)
- El endpoint admite seis solicitudes por cuenta por minuto. El presupuesto local del proveedor trae 35 solicitudes por minuto y 1 800 por 24 h por defecto, configurables con `Routing__PerMinute` y `Routing__PerDay`. Usa ventanas móviles y vive en memoria por instancia. Una llave que se comparte entre varias réplicas necesita presupuesto coordinado o cuotas repartidas. Confirma el plan asignado en tu cuenta de HeiGIT. [Preguntas frecuentes de cuotas](https://giscience.github.io/openrouteservice/frequently-asked-questions)
- La web acredita a ORS/HeiGIT y OpenStreetMap. Antes de publicar, revisa los términos vigentes del proveedor para trayectos que puedan revelar una dirección personal. [Términos vigentes](https://account.heigit.org/terms) · [Respuesta de HeiGIT sobre coordenadas y licencia](https://ask.openrouteservice.org/t/free-plan-in-an-app-with-a-paid-tier-license-cc-by-sa-4-0-personal-data-and-attribution-questions/8079)

No requiere cambios de esquema.
