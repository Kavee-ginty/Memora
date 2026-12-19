-- Refuse to discard usage history. Roll forward after the first reservation.
LOCK TABLE public.ai_budget_days IN ACCESS EXCLUSIVE MODE;
DO $$ BEGIN
    IF EXISTS (SELECT FROM public.ai_budget_days) THEN
        RAISE EXCEPTION 'Budget history exists. Use a forward migration.';
    END IF;
END $$;
DROP FUNCTION public.memora_reconcile_ai(uuid,bigint);
DROP FUNCTION public.memora_reserve_ai(uuid,bigint,bigint);
DROP TABLE public.ai_budget_reservations;
DROP TABLE public.ai_budget_days;
