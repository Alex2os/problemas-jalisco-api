BEGIN;
ALTER TABLE public.users ADD COLUMN IF NOT EXISTS avatar_preset smallint
    CONSTRAINT users_avatar_preset_positive CHECK (avatar_preset > 0);
COMMIT;
