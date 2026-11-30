BEGIN;
ALTER TABLE public.reports ADD COLUMN IF NOT EXISTS moderation_hidden boolean NOT NULL DEFAULT false;
ALTER TABLE public.reports ADD COLUMN IF NOT EXISTS moderation_version integer NOT NULL DEFAULT 0;

CREATE TABLE IF NOT EXISTS public.report_moderators (
    user_id integer PRIMARY KEY REFERENCES public.users(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS public.report_flags (
    report_id integer NOT NULL REFERENCES public.reports(id) ON DELETE CASCADE,
    user_id integer NOT NULL REFERENCES public.users(id) ON DELETE CASCADE,
    reason text NOT NULL CHECK (reason IN ('spam', 'duplicate', 'personal_data', 'offensive', 'other')),
    note varchar(500),
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    reviewed_at timestamptz,
    PRIMARY KEY (report_id, user_id)
);
CREATE INDEX IF NOT EXISTS report_flags_pending_idx ON public.report_flags (report_id) WHERE reviewed_at IS NULL;

CREATE TABLE IF NOT EXISTS public.report_moderation_history (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    report_id integer NOT NULL,
    moderator_id integer REFERENCES public.users(id) ON DELETE SET NULL,
    decision text NOT NULL CHECK (decision IN ('dismiss', 'hide', 'restore')),
    reason varchar(500) NOT NULL CHECK (length(btrim(reason)) > 0),
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS report_moderation_history_report_idx ON public.report_moderation_history (report_id, id DESC);
COMMIT;
