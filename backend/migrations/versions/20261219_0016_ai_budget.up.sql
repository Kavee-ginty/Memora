-- Aggregate cost only. No principals, prompts or response bodies.
CREATE TABLE public.ai_budget_days (
    day date PRIMARY KEY,
    used bigint NOT NULL CHECK (used >= 0)
);
CREATE TABLE public.ai_budget_reservations (
    id uuid PRIMARY KEY,
    day date NOT NULL REFERENCES public.ai_budget_days(day),
    reserved bigint NOT NULL CHECK (reserved > 0),
    actual bigint CHECK (actual >= 0)
);
REVOKE ALL ON public.ai_budget_days, public.ai_budget_reservations
    FROM PUBLIC, memora_api, memora_worker;

CREATE FUNCTION public.memora_reserve_ai(p_id uuid, cost bigint, ceiling bigint)
RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, pg_temp AS $$
DECLARE
    today date := (statement_timestamp() AT TIME ZONE 'UTC')::date;
    prior bigint;
BEGIN
    IF p_id IS NULL OR cost IS NULL OR ceiling IS NULL OR cost <= 0 OR cost > ceiling THEN
        RETURN false;
    END IF;
    INSERT INTO public.ai_budget_days VALUES (today, 0) ON CONFLICT DO NOTHING;
    PERFORM 1 FROM public.ai_budget_days WHERE day = today FOR UPDATE;
    SELECT reserved INTO prior FROM public.ai_budget_reservations
        WHERE id = p_id AND day = today AND actual IS NULL;
    IF FOUND THEN RETURN prior = cost; END IF;
    IF EXISTS (SELECT FROM public.ai_budget_reservations WHERE id = p_id) THEN
        RETURN false;
    END IF;
    UPDATE public.ai_budget_days SET used = used + cost
        WHERE day = today AND used <= ceiling - cost;
    IF NOT FOUND THEN RETURN false; END IF;
    INSERT INTO public.ai_budget_reservations(id, day, reserved) VALUES (p_id, today, cost);
    RETURN true;
END;
$$;

CREATE FUNCTION public.memora_reconcile_ai(p_id uuid, cost bigint)
RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, pg_temp AS $$
DECLARE
    r public.ai_budget_reservations%ROWTYPE;
BEGIN
    IF cost IS NULL OR cost < 0 THEN RETURN false; END IF;
    SELECT * INTO r FROM public.ai_budget_reservations WHERE id = p_id FOR UPDATE;
    IF NOT FOUND THEN RETURN false; END IF;
    IF r.actual IS NOT NULL THEN RETURN r.actual = cost; END IF;
    UPDATE public.ai_budget_days SET used = used - r.reserved + cost WHERE day = r.day;
    UPDATE public.ai_budget_reservations SET actual = cost WHERE id = p_id;
    RETURN true;
END;
$$;
REVOKE ALL ON FUNCTION public.memora_reserve_ai(uuid,bigint,bigint),
    public.memora_reconcile_ai(uuid,bigint) FROM PUBLIC, memora_api;
GRANT EXECUTE ON FUNCTION public.memora_reserve_ai(uuid,bigint,bigint),
    public.memora_reconcile_ai(uuid,bigint) TO memora_worker;
