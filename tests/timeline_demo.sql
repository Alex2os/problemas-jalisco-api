-- Datos ficticios para una base de demostración. Ejecutar con psql -v demo_user_id=<id existente>.
BEGIN;

WITH examples(suffix, latitude, longitude, category, age_days) AS (
    VALUES ('Bache norte 1',20.6950,-103.3720,'baches',82),
           ('Bache norte 2',20.6954,-103.3724,'baches',69),
           ('Bache norte 3',20.6957,-103.3717,'baches',56),
           ('Fuga sur 1',20.6600,-103.3710,'agua',48),
           ('Fuga sur 2',20.6605,-103.3712,'agua',34),
           ('Fuga sur 3',20.6607,-103.3715,'agua',19)
)
INSERT INTO reports (title, latitude, longitude, ubication, type, user_id, created_at, status_updated_at)
SELECT '[Demo historial] ' || e.suffix, e.latitude, e.longitude, 'Ubicación ficticia de demostración',
       e.category, :'demo_user_id'::int, CURRENT_TIMESTAMP - make_interval(days => e.age_days),
       CURRENT_TIMESTAMP - make_interval(days => e.age_days)
FROM examples e
WHERE NOT EXISTS (
    SELECT 1 FROM reports r WHERE r.user_id = :'demo_user_id'::int AND r.title = '[Demo historial] ' || e.suffix
);

UPDATE reports SET status = 'resolved', status_version = 1, status_updated_at = created_at::timestamptz + INTERVAL '43 days'
WHERE user_id = :'demo_user_id'::int AND title = '[Demo historial] Bache norte 1' AND status_version = 0;

UPDATE reports SET status = 'still_present', status_version = 2, status_updated_at = created_at::timestamptz + INTERVAL '58 days'
WHERE user_id = :'demo_user_id'::int AND title = '[Demo historial] Bache norte 1' AND status_version = 1;

UPDATE reports SET status = 'resolved', status_version = 3, status_updated_at = created_at::timestamptz + INTERVAL '73 days'
WHERE user_id = :'demo_user_id'::int AND title = '[Demo historial] Bache norte 1' AND status_version = 2;

COMMIT;
