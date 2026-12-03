
-- Restore Telegram tables with restricted token access.
-- Token creation and consumption are handled by secure RPC functions.

-- 1. Create Telegram linking tokens.
CREATE TABLE IF NOT EXISTS public.telegram_link_tokens (
    user_id uuid PRIMARY KEY REFERENCES auth.users(id) ON DELETE CASCADE,
    token uuid NOT NULL UNIQUE DEFAULT gen_random_uuid(),
    expires_at timestamptz NOT NULL DEFAULT now() + interval '1 day',
    created_at timestamptz NOT NULL DEFAULT now()
);

-- 2. Create Telegram subscriptions.
CREATE TABLE IF NOT EXISTS public.telegram_subscriptions (
    user_id uuid PRIMARY KEY REFERENCES auth.users(id) ON DELETE CASCADE,
    chat_id bigint NOT NULL UNIQUE,
    enabled boolean NOT NULL DEFAULT true,
    linked_at timestamptz NOT NULL DEFAULT now(),
    last_checked_at timestamptz NOT NULL DEFAULT now(),
    last_sent_at timestamptz
);

-- 3. Enable row-level security.
ALTER TABLE public.telegram_link_tokens ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.telegram_subscriptions ENABLE ROW LEVEL SECURITY;

-- 4. Restrict direct access to linking tokens.
REVOKE ALL ON TABLE public.telegram_link_tokens
FROM PUBLIC, anon, authenticated, service_role;

-- 5. Configure subscription permissions.
REVOKE ALL ON TABLE public.telegram_subscriptions
FROM PUBLIC, anon;

-- Candidates can inspect and disconnect their own subscription.
GRANT SELECT, DELETE
ON TABLE public.telegram_subscriptions
TO authenticated;

-- Backend worker can manage subscriptions.
GRANT SELECT, INSERT, UPDATE
ON TABLE public.telegram_subscriptions
TO service_role;

-- 6. Configure candidate subscription policies.
DROP POLICY IF EXISTS "users read their Telegram subscription"
ON public.telegram_subscriptions;

DROP POLICY IF EXISTS "users disconnect their Telegram subscription"
ON public.telegram_subscriptions;

CREATE POLICY "users read their Telegram subscription"
ON public.telegram_subscriptions
FOR SELECT
TO authenticated
USING (auth.uid() = user_id);

CREATE POLICY "users disconnect their Telegram subscription"
ON public.telegram_subscriptions
FOR DELETE
TO authenticated
USING (auth.uid() = user_id);

-- 7. Create or refresh a link token for the authenticated user.
-- ON CONFLICT handles simultaneous requests for the same user.
CREATE OR REPLACE FUNCTION public.create_telegram_link_token()
RETURNS uuid
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    v_user_id uuid;
    v_token uuid;
BEGIN
    v_user_id := auth.uid();

    IF v_user_id IS NULL THEN
        RAISE EXCEPTION 'Authentication required';
    END IF;

    INSERT INTO public.telegram_link_tokens (
        user_id,
        token,
        expires_at,
        created_at
    )
    VALUES (
        v_user_id,
        gen_random_uuid(),
        now() + interval '1 day',
        now()
    )
    ON CONFLICT (user_id)
    DO UPDATE SET
        token = gen_random_uuid(),
        expires_at = now() + interval '1 day',
        created_at = now()
    RETURNING token INTO v_token;

    RETURN v_token;
END;
$$;

-- Only authenticated users can create their own link token.
REVOKE ALL ON FUNCTION public.create_telegram_link_token()
FROM PUBLIC, anon;

GRANT EXECUTE ON FUNCTION public.create_telegram_link_token()
TO authenticated;

-- 8. Atomically consume a valid token and create its subscription.
CREATE OR REPLACE FUNCTION public.consume_telegram_link_token(
    p_token uuid,
    p_chat_id bigint
)
RETURNS boolean
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    v_user_id uuid;
BEGIN
    IF p_token IS NULL OR p_chat_id IS NULL THEN
        RETURN false;
    END IF;

    DELETE FROM public.telegram_link_tokens
    WHERE token = p_token
      AND expires_at > now()
    RETURNING user_id INTO v_user_id;

    IF v_user_id IS NULL THEN
        RETURN false;
    END IF;

    INSERT INTO public.telegram_subscriptions (
        user_id,
        chat_id,
        enabled,
        linked_at,
        last_checked_at
    )
    VALUES (
        v_user_id,
        p_chat_id,
        true,
        now(),
        now()
    )
    ON CONFLICT (user_id)
    DO UPDATE SET
        chat_id = EXCLUDED.chat_id,
        enabled = true,
        linked_at = now(),
        last_checked_at = now();

    RETURN true;
END;
$$;

-- Only the trusted backend service can consume link tokens.
REVOKE ALL ON FUNCTION public.consume_telegram_link_token(uuid, bigint)
FROM PUBLIC, anon, authenticated;

GRANT EXECUTE ON FUNCTION public.consume_telegram_link_token(uuid, bigint)
TO service_role;
