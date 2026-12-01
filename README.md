# Problemas Jalisco API

ASP.NET Core 10 / C# 14 Web API for the Expo mobile app. Uses PostgreSQL through Npgsql, BCrypt passwords, and HS256 JWTs. Controllers, concrete repositories, and focused services are retained; no EF Core, generic repository, or application-layer framework is introduced.

## Configuration and startup

Use environment variables or .NET user secrets. Never put real signing keys, passwords, or connection strings in committed files. `Properties/launchSettings.json` remains ignored and is not used by Docker or `dotnet <assembly>`.

| Setting | Purpose |
| --- | --- |
| `JWT_KEY` or `Jwt__Key` | HS256 signing key, at least 32 UTF-8 bytes. If both are set, they must match. |
| `Jwt__Issuer`, `Jwt__Audience` | Required token issuer and audience (existing appsettings values remain supported). |
| `ConnectionStrings__DefaultConnection` | Optional standard Npgsql connection string. Takes precedence over the legacy DB variables. |
| `DB_HOST`, `DB_USERNAME`, `DB_PASSWORD`, `DB_DATABASE`, `DB_PORT` | Existing database configuration remains supported. Port must be 1–65535. |
| `Geocoding__BaseUrl` | Default `https://nominatim.openstreetmap.org/`; must be HTTPS and end with `/`. Development permits HTTP loopback for tests. |
| `Geocoding__UserAgent` | Application identity, default `ProblemasJaliscoAPI/1.0`. Configure a contact URL/email for your deployment. |
| `RateLimiting__AuthPermitLimit` | Default 20 combined login/register requests per remote IP per minute. |
| `RateLimiting__WritePermitLimit` | Default 30 report/comment writes per authenticated user per minute. |
| `Cors__AllowedOrigins__0`, etc. | Explicit browser origins, without trailing slashes. No wildcard/credential policy. Native Expo requests do not require CORS. |

Configuration is validated at startup without printing values. Creating a data source does not open a database connection; database availability is checked when used. Tokens retain the existing `user_id`, `user_email`, `username` claims, seven-day expiration, and framework-default five-minute clock skew. Set the shared signing key to the same key previously used for issuance to retain valid existing tokens. A deliberate key rotation invalidates old tokens.

```sh
dotnet restore JaliscoProblemsAPI.sln
dotnet build JaliscoProblemsAPI.sln --no-restore
dotnet test JaliscoProblemsAPI.sln --no-restore
dotnet run --project JaliscoProblemsAPI.csproj --no-launch-profile --urls http://localhost:5140
```

Set secrets and environment before startup; the commands above contain no credentials. The mobile client uses `EXPO_PUBLIC_API_URL` to locate this API. Development exposes Swagger UI at `/swagger`, its document at `/swagger/v1/swagger.json`, and the existing built-in document at `/openapi/v1.json`. Swagger marks authenticated operations and supports the Bearer authorization control.

## Contracts and compatibility

| Method | Route | Authentication | Successful response |
| --- | --- | --- | --- |
| POST | `/auth/register` | Public | 200 `{ message }` |
| POST | `/auth/login` | Public | 200 `{ message, token, user: { id, username, email } }` |
| GET | `/locations/search?query=...` | Bearer | 200 `{ message, locations }`, up to five candidates |
| GET | `/reports` | Public | 200 `{ message, reports }`, newest ID first |
| GET | `/reports/search?query=...` | Public | 200 `{ message, reports }` |
| GET | `/reports/{report_id}` | Public | 200 `{ message, report }` |
| POST | `/reports/create` | Bearer | 200 `{ message, report_id }` |
| GET | `/reports/{report_id}/comments` | Public | 200 `{ message, comments, interactions, has_more, next_after_id }`, oldest ID first |
| POST | `/reports/{report_id}/comments` | Bearer | 200 `{ message, comment, interactions }` |
| PUT / DELETE | `/reports/{report_id}/like` | Bearer | 200 `{ message, interactions }` |
| DELETE | `/reports/{report_id}/comments/{comment_id}` | Bearer, comment owner | 200 `{ message, comment_id, interactions }` |

Report/comment JSON keeps all existing snake_case fields, including `ubication`, `created_at`, `user_id`, `report_id`, and `user_comment`. Ownership always comes from the validated JWT; a submitted user ID is ignored. Viewing reports and commenting on other people's reports remain supported. Only the authenticated author can delete a comment. Likes belong to the authenticated user; repeated like/unlike requests are safe.

Optional `limit=1..200` and `beforeId=<positive ID>` provide keyset pagination for reports and search. Optional `limit=1..200` and `afterId=<positive ID>` paginate comments. Omit pagination to retain the existing full response used by the mobile map. Search matches location (`ubication`), report type (`type`) or description (`description`), case-insensitively using PostgreSQL `ILIKE` wildcard semantics; values remain parameterized. Pagination applies after filtering; null descriptions still allow location/type matches.

Errors use ProblemDetails/ValidationProblemDetails with the existing top-level `message` extension so the mobile client can still display them. Validation includes `errors`; unexpected failures include a trace ID rather than exception details. Success status codes and envelopes are retained. Intentional corrections:

- Missing reports, including comment access on missing reports, return 404 instead of an empty report or successful empty list. Invalid positive-ID/query bounds return 400.
- Registration limits usernames to 20 characters, matching the supplied database schema, rather than accepting 21–30 and failing during insertion.
- New registration passwords are limited to 72 UTF-8 bytes because BCrypt otherwise ignores trailing bytes. The existing 8-character minimum remains. Login still accepts the original maximum of 100 characters to avoid locking out legacy accounts; existing hashes are not changed. Existing accounts with oversized BCrypt passwords need a planned reset/migration.
- Duplicate email/username inserts return 409 even when concurrent requests race. Credential errors remain generic 401 responses.
- Rate limits can return 429 with `Retry-After`. A geocoder failure/timeout returns 503 without inserting a partial report. Geocoder results are bounded to the existing 255-character location column, without splitting Unicode characters.
- Nullable legacy descriptions are returned as empty text. A missing stored timestamp is returned as `null`; the updated mobile client displays “Fecha no disponible”. No timezone is invented for existing timestamps.

## Reliability and external calls

A DI-owned singleton `NpgsqlDataSource` manages pooling. Repositories acquire resources per command, use async readers/commands, dispose them deterministically, and propagate request cancellation. Database operations do not hold an open connection while waiting for reverse geocoding. Inserts are single statements protected by existing unique/foreign-key constraints; no new transaction abstraction is needed.

The geocoder uses `IHttpClientFactory`, a five-second outbound timeout, invariant coordinate formatting, a bounded 1,024-entry/24-hour success cache, and a singleton gate spacing requests at least one second apart. Waiting for a busy gate is capped at three seconds. Request cancellation is propagated and failures do not produce a bogus location. The public [Nominatim policy](https://operations.osmfoundation.org/policies/nominatim/) requires application-wide rate limits, caching, and attribution. These controls are process-local: multiple replicas require coordinated throttling or a different/self-hosted provider. Do not treat this as sufficient for unrestricted public-service use.

HTTPS redirection is retained. Deploy behind correctly configured TLS termination; configure trusted proxy addresses and forwarded headers in the deployment before relying on remote-IP limits or HTTPS scheme forwarding. This change does not blindly trust `X-Forwarded-For`. Rate limits are process-local and should be reviewed for proxy/NAT traffic.

Docker publishes only the API project and runs under the .NET image's non-root app user. Tests, build outputs, Git history, environment files, and launch secrets are excluded from the build context. No database schema or stored data is changed by application startup or this refactor.

## Testing

The xUnit project adds only test dependencies (test SDK, xUnit, runner). It covers JWT/configuration compatibility, password verification, UTF-8/column validation, coordinate bounds, JSON contracts, ProblemDetails, geocoder caching/throttling, Unicode, upstream failures, timeouts, and cancellation.

Additional real HTTP/database regressions use Python's standard library:

```sh
python3 tests/integration.py
```

Run after building Debug output, as an unprivileged Unix user with PostgreSQL server/client tools (`pg_config`, `initdb`, `pg_ctl`, `psql`). The script creates a private cluster under `/tmp` with Unix-socket-only access, imports the existing schema there, starts the API with synthetic credentials/explicit local connection settings, and uses a loopback fake geocoder. Cleanup stops those processes and removes only its own temporary directory. It never uses your configured database or calls the public geocoder. The tests include real unique/FK constraints, response contracts, auth spoofing/invalid JWTs, pagination, small-pool concurrency, rate limits, CORS, and sanitized database failures.

## Remaining work, in priority order

1. Confirm deployment secret/proxy/TLS settings, add persistent monitoring, and plan revocation/refresh and reset handling for legacy oversized passwords. No token-lifetime or hashing migration is applied automatically.
2. Before adding replicas, coordinate geocoding limits/cache and rate limits or move to a suitable provider. The mobile About screen includes OpenStreetMap attribution; verify attribution visibility and provider requirements for your final distribution.
3. Profile production queries before changing schema. The comments lookup is a candidate for `(report_id, id)` indexing; substring location search may eventually benefit from an explicitly reviewed trigram index. No indexes/extensions/migrations were applied.
4. Plan viewport fetching/pagination in the mobile map before changing the backward-compatible unbounded default. Large datasets can still produce large responses when callers omit pagination.
5. Plan timestamp-with-time-zone and case-insensitive account normalization migrations only after checking existing data/timezone/collisions. The current schema and matching semantics are preserved.
6. `bin/` and `obj/` are ignored now, but already tracked artifacts remain tracked. Review and remove them from Git separately without deleting developer work.

Implementation follows [Npgsql data-source/disposal guidance](https://www.npgsql.org/doc/basic-usage.html) and [ASP.NET Core error handling](https://learn.microsoft.com/en-us/aspnet/core/fundamentals/error-handling?view=aspnetcore-10.0).

## Persistent likes and comments

Existing PostgreSQL `likes` and `comments` tables in `jalisco-problemas_schema.sql` are reused without migrations or data changes. The composite likes primary key prevents duplicate likes, including concurrent requests. Comments retain the existing 100-character limit and support creation, reading, and owner-only deletion; editing is not introduced.

Reports add `like_count`, `comment_count`, and `liked_by_me`. Public reads accept optional Bearer authentication and disable HTTP caching of personalized responses. Comment responses add server-computed `can_delete`; paginated reads provide `has_more` and `next_after_id`. All interaction responses provide authoritative counts. Existing routes, fields, success codes, and unpaginated reads remain compatible.

Backend feature files: `Controllers/Reports.cs`, `Data/Repositories/ReportRepository.cs`, `Models/ReportWithUsername.cs`, `Models/CommentWithUsername.cs`, new `Models/ReportInteractions.cs`, `Infrastructure/ApiExceptionHandler.cs`, and `Program.cs`. Regression coverage is in `tests/integration.py` and `tests/JaliscoProblemsAPI.Tests/ContractTests.cs` (see the tests directory for the actual project layout).

The integration suite additionally verifies concurrent/idempotent likes, ownership, comment pagination/deletion, database persistence across API restart, and the sibling mobile application's actual API services against this private database. Set `JALISCO_TEST_API_DLL` to test an alternate build output and `JALISCO_TEST_FRONTEND_DIR` if the mobile repo is elsewhere. The mobile service test simulates reopening with fresh module/cache state while retaining the real API token. It does not render a native screen.

Deploy both updated projects using the existing connection string/JWT settings and mobile `EXPO_PUBLIC_API_URL`. No production database provisioning or migration is performed by these tests.

## Report photos and status

Reports now support up to three persistent photos and owner-managed `reported`, `still_present`, and `resolved` states with versioned history. **Deploy the additive SQL migration and configure a persistent photo directory before running the updated API in production.** See [rollout, endpoint contracts, storage limits, files and tests](docs/report-photos-status.md). No migration has been run against your configured application database.

## Copy/paste database setup

Open **schema.sql**, copy the entire file into your PostgreSQL query editor (for example Neon SQL Editor or pgAdmin), and run it as the database owner. It creates a new database's tables or upgrades this project's existing tables, preserving data. It is safe to run again against the expected project schema. No terminal commands, credentials or hosted role names need to be edited. The old `jalisco-problemas_schema.sql` filename contains the same query-editor-compatible SQL.

This configures database tables only; the API still requires its connection/JWT settings and a durable `PhotoStorage__RootPath` in production.

## Photo storage reliability

In Development, an unset, empty or whitespace-only `PhotoStorage:RootPath` uses `App_Data/report-photos` under the content root. Other environments still require an explicit absolute path. Failed photo writes check database references before deleting files; these checks use a separate five-second cleanup deadline, independent of request cancellation. Files are retained when a database commit cannot be confirmed.

## Recommended reports (Para ti)

`GET /reports/recommended` adds optional location/category relevance with guest fallback and bounded pages. Existing report endpoints are unchanged. See [ranking, parameters, response fields and pagination limitations](docs/recommendations.md).

## Report location address preview

Authenticated `GET /locations/reverse?latitude=...&longitude=...` resolves a manually selected report location without device GPS access. It reuses report creation geocoding and adds a separate per-user limit (default 30/minute, `RateLimiting__GeocodingPermitLimit`). See [contract, no-coverage behavior, provider limits and frontend integration](docs/location-preview.md). No database migration is required.

## Required report titles

Apply `database/migrations/002_report_titles.sql` after 001 and **before starting this API version**. The complete `schema.sql` and `jalisco-problemas_schema.sql` include the same change. All scripts are repeatable. Existing reports keep NULL titles; no description-derived or fabricated titles are backfilled. A database trigger requires a nonblank single-line title on every new insert and explicit title change, while preserving status/photo/comment operations on legacy reports. The column is `varchar(80)`.

Both JSON `POST /reports/create` and multipart `POST /reports/create-with-photos` now require `title`: nonblank, one line, at most 80 UTF-16 code units. Invalid/missing/null/blank/oversized titles return 400 with Spanish validation messages before geocoding/uploading. Surrounding whitespace is trimmed before storage. Descriptions remain independent and optional. This intentionally changes creation requirements: old clients must be updated to submit a title.

All report responses include nullable `title` (NULL only for legacy reports), including list, search, recommendations, details and writes returning a report. Search includes stored titles with existing parameterized ILIKE semantics; ranking and pagination remain unchanged. Existing authorization is preserved. No generated titles or title-edit endpoint is introduced. Frontend request/draft support is updated separately; the title-entry UI is the next stage. Until that UI exists, publishing without a title is rejected. Application startup never applies migrations automatically.

## Report category: Semáforos

The official catalog now includes `semaforos` (`Semáforos`) for traffic lights that are off, damaged or malfunctioning. It is accepted by both JSON and multipart report creation and returned unchanged across report reads/search/recommendations. There are eight active categories. No database migration is needed: the existing `type varchar(20)` column supports the new ID without an enum or category constraint. Existing reports under `otro` are not reclassified. Restart the API and refresh the frontend catalog after deployment.

## Report location search

Authenticated `GET /locations/search?query=...` searches an address or place and returns up to five candidates for the report location step. It shares the existing geocoder's cache, outbound gate, timeout and per-user rate policy. No database migration is required. The frontend integration is a separate next stage. See [contract, provider restrictions, errors and tests](docs/location-search.md).

### Eliminar un reporte propio

`DELETE /reports/{report_id}` requiere JWT de un usuario existente y aplica el límite de escrituras.
La autoría se obtiene exclusivamente del token; no acepta un ID de usuario del cliente.
Devuelve `200 { "message": "Reporte eliminado.", "report_id": 123 }`, `400` para IDs inválidos,
`401` sin autenticación válida, `403` si el reporte pertenece a otro usuario, `404` si no existe
(incluido repetir una eliminación) o `429` al superar el límite.
Los errores conservan ProblemDetails y `message` en español.

La eliminación es permanente: reporte, apoyos, comentarios de todos los usuarios, historial de estados
y registros de fotos se eliminan en una sola transacción con bloqueo del reporte. No requiere migración.
Los archivos se borran después del commit confirmado; un fallo del sistema de archivos se registra y
puede dejar archivos huérfanos inaccesibles que requieren limpieza operativa. Un commit incierto conserva
los archivos. No reintentar automáticamente tras perder la respuesta; consultar primero el reporte.

## Reportes guardados (privados)

Aplicar `database/migrations/003_saved_reports.sql` después de 001 y 002 **antes de desplegar la API**.
Los dos scripts completos de esquema también incluyen esta tabla. La migración es aditiva y repetible.
No se ha aplicado a la base de datos de la aplicación; las pruebas usan PostgreSQL desechable.

Todos estos endpoints requieren JWT de un usuario existente, derivado exclusivamente del token:

- `PUT /reports/{report_id}/saved`: guardar cualquier reporte existente, propio o ajeno.
- `DELETE /reports/{report_id}/saved`: quitarlo de tus guardados.
- `GET /reports/saved?limit=20&beforeId=123`: lista privada, ordenada por ID del reporte descendente
  (no por fecha de guardado), con `limit` entre 1 y 200 y cursor `beforeId` positivo opcional.
  Respuesta `200 { message, reports, has_more, next_before_id }`; sin resultados devuelve `[]` y cursor null.

Las escrituras son idempotentes, aplican el límite de escrituras y devuelven
`200 { message, report_id, saved_by_me }`. Errores: `400` parámetros inválidos, `401` usuario inválido,
`404` reporte inexistente y `429` límite excedido. Conservan ProblemDetails y mensajes en español.
Todas las respuestas de reportes agregan `saved_by_me` (false para invitados) y mantienen `no-store`.
No hay conteos públicos ni acceso a los guardados de otra persona mediante un ID enviado por el cliente.
Guardar no altera apoyos, estados ni recomendaciones. La clave compuesta evita duplicados concurrentes;
el borrado del reporte elimina sus guardados por FK en la misma transacción. La paginación no representa
una instantánea: cambios en la colección pueden afectar páginas posteriores.

## Fotos de perfil

Antes de desplegar la API, puedes copiar y ejecutar el archivo [schema.sql](schema.sql) completo en el editor SQL. Si administras cambios por versión, aplica `004_user_avatars.sql` y `005_avatar_presets.sql` en ese orden después de 003. Los usuarios nuevos reciben un ajolote al registrarse. Las cuentas existentes conservan su foto y reciben un ajolote estable si carecen de foto propia. Los respaldos de PostgreSQL incluyen los avatares y no se requiere una ruta de almacenamiento adicional.

- `GET /users/me` consulta el perfil autenticado. Responde con `{ message, user: { id, username, email, avatar_url, avatar_preset, has_custom_avatar } }`. `avatar_url` es la ruta pública relativa. `avatar_preset` identifica el ajolote que se usa si no hay foto propia.
- `PUT /users/me/avatar` agrega o reemplaza la foto del usuario autenticado. Envía un solo archivo JPEG o PNG en el campo multipart `avatar`. El archivo puede pesar hasta 5 MiB, medir hasta 6000 píxeles por lado y contener hasta 12 megapíxeles. La API valida y reencodea como JPEG de hasta 512 píxeles por lado y 1 MiB. Responde con el perfil actualizado.
- `DELETE /users/me/avatar` elimina la foto propia y responde con el perfil actualizado. Repetir la solicitud conserva el ajolote de la cuenta.
- `GET /users/{id}/avatar` devuelve el JPEG público del avatar actual, o 404 si el usuario no existe.

Las escrituras usan la identidad del JWT y el límite existente de escritura. El reemplazo de la imagen es una actualización atómica en PostgreSQL y la última escritura confirmada prevalece. El JPEG regenerado conserva la proporción y elimina metadatos del archivo original. Tanto el perfil como la imagen se sirven con `Cache-Control: no-store`. El contrato de login se conserva. Tras una respuesta de escritura incierta, consulta de nuevo `GET /users/me` y la imagen antes de reintentar.

Los comentarios nuevos y las lecturas de comentarios incluyen `avatar_url` con esa misma ruta pública. Al cambiar o quitar la foto se actualiza su disponibilidad también en los comentarios ya publicados.

`GET /users/avatar-presets` lista los ocho ajolotes con `id` y `url`. `GET /users/avatar-presets/{id}` sirve la imagen correspondiente. `PUT /users/me/avatar/preset/{id}` requiere JWT y selecciona un ajolote del catálogo, reemplazando la foto propia si existe. Los JPEG originales numerados se copian al publicar la API.


### Cuenta y seguridad

Aplica el archivo completo `schema.sql` antes de desplegar estos cambios. Los accesos previos siguen vigentes hasta que cambie la contraseña o se elimine la cuenta.

- `PATCH /users/me` recibe `username` (5 a 20 caracteres) y devuelve el perfil. Responde 409 si el nombre ya está en uso.
- `PUT /users/me/password` recibe `current_password` y `new_password`. Devuelve 204 y revoca los tokens anteriores de la cuenta.
- `DELETE /users/me` recibe `current_password`. Devuelve 204 al confirmar el borrado de la cuenta y sus reportes, fotos de perfil y de reportes, comentarios, apoyos, guardados y denuncias. Conserva los reportes ajenos y sus moderaciones con el actor eliminado desvinculado. Las fotos quedan inaccesibles al confirmar la transacción y se borran físicamente desde una cola persistente que reintenta en caso de error. Las instancias deben usar el mismo directorio de fotos persistente.
- Las tres operaciones requieren JWT válido y están limitadas por las políticas de escritura o autenticación. Una contraseña actual incorrecta devuelve 400. Las respuestas de cuenta usan `no-store`.


### Edición de la descripción

`PATCH /reports/{id}/description` requiere JWT de la persona autora. Recibe `description` y `expected_description` (texto previo tal como se leyó). Ambos campos admiten hasta 255 caracteres, incluido texto vacío. Devuelve el detalle actualizado y HTTP 409 si la descripción cambió desde la lectura. El texto vacío permite quitar la descripción. Usa la política de escritura existente.
