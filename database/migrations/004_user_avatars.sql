BEGIN;
ALTER TABLE public.users ADD COLUMN IF NOT EXISTS avatar_jpeg bytea
    CONSTRAINT users_avatar_size CHECK (octet_length(avatar_jpeg) BETWEEN 1 AND 1048576);
COMMIT;
