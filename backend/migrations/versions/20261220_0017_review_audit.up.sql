-- Audit only the transition and its database principal. Never copy content.
CREATE FUNCTION public.memora_audit_review() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path = pg_catalog, pg_temp AS $$
DECLARE
    event_id uuid := gen_random_uuid();
    attributed_reviewer uuid;
    state text;
BEGIN
    CASE TG_TABLE_NAME
        WHEN 'questions' THEN
            attributed_reviewer := NEW.reviewer_principal;
            state := NEW.status;
        WHEN 'concept_versions' THEN
            attributed_reviewer := NEW.reviewed_by;
            state := NEW.content_status;
        WHEN 'knowledge_claims' THEN
            attributed_reviewer := NEW.reviewed_by;
            state := NEW.status;
        WHEN 'question_versions' THEN state := NEW.validation_status;
        WHEN 'grading_results' THEN state := NEW.grader_type;
        ELSE state := NEW.status;
    END CASE;
    INSERT INTO public.audit_events(actor_type,actor_id,action,resource_type,resource_id,
        authorization_context,outcome,request_id,correlation_id,safe_metadata)
    VALUES ('reviewer',session_user,'review.recorded',TG_TABLE_NAME,NEW.id,
        jsonb_strip_nulls(jsonb_build_object('schema_version','1','role',current_user,
            'attributed_reviewer',attributed_reviewer)),
        'succeeded',event_id,event_id,
        jsonb_build_object('schema_version','1','state',state,'operation',TG_OP));
    RETURN NEW;
END;
$$;
REVOKE ALL ON FUNCTION public.memora_audit_review() FROM PUBLIC;

CREATE TRIGGER audit_review_insert AFTER INSERT ON public.questions
FOR EACH ROW WHEN (NEW.status <> 'draft' OR NEW.reviewer_principal IS NOT NULL)
EXECUTE FUNCTION public.memora_audit_review();

CREATE TRIGGER audit_review_update AFTER UPDATE ON public.questions
FOR EACH ROW WHEN (OLD.status IS DISTINCT FROM NEW.status
      OR OLD.reviewer_principal IS DISTINCT FROM NEW.reviewer_principal)
EXECUTE FUNCTION public.memora_audit_review();

CREATE TRIGGER audit_review_insert AFTER INSERT ON public.question_versions
FOR EACH ROW WHEN (NEW.validation_status <> 'draft')
EXECUTE FUNCTION public.memora_audit_review();

CREATE TRIGGER audit_review_update AFTER UPDATE ON public.question_versions
FOR EACH ROW WHEN (OLD.validation_status IS DISTINCT FROM NEW.validation_status)
EXECUTE FUNCTION public.memora_audit_review();

CREATE TRIGGER audit_review_insert AFTER INSERT ON public.concept_versions
FOR EACH ROW WHEN (NEW.content_status <> 'draft' OR NEW.reviewed_by IS NOT NULL OR NEW.reviewed_at IS NOT NULL)
EXECUTE FUNCTION public.memora_audit_review();

CREATE TRIGGER audit_review_update AFTER UPDATE ON public.concept_versions
FOR EACH ROW WHEN (OLD.content_status IS DISTINCT FROM NEW.content_status
      OR OLD.reviewed_by IS DISTINCT FROM NEW.reviewed_by
      OR OLD.reviewed_at IS DISTINCT FROM NEW.reviewed_at)
EXECUTE FUNCTION public.memora_audit_review();

CREATE TRIGGER audit_review_insert AFTER INSERT ON public.knowledge_claims
FOR EACH ROW WHEN (NEW.status <> 'draft' OR NEW.reviewed_by IS NOT NULL OR NEW.reviewed_at IS NOT NULL)
EXECUTE FUNCTION public.memora_audit_review();

CREATE TRIGGER audit_review_update AFTER UPDATE ON public.knowledge_claims
FOR EACH ROW WHEN (OLD.status IS DISTINCT FROM NEW.status
      OR OLD.reviewed_by IS DISTINCT FROM NEW.reviewed_by
      OR OLD.reviewed_at IS DISTINCT FROM NEW.reviewed_at)
EXECUTE FUNCTION public.memora_audit_review();

CREATE TRIGGER audit_review_insert AFTER INSERT ON public.concept_edges
FOR EACH ROW WHEN (NEW.status <> 'candidate')
EXECUTE FUNCTION public.memora_audit_review();

CREATE TRIGGER audit_review_update AFTER UPDATE ON public.concept_edges
FOR EACH ROW WHEN (OLD.status IS DISTINCT FROM NEW.status)
EXECUTE FUNCTION public.memora_audit_review();

CREATE TRIGGER audit_review_insert AFTER INSERT ON public.curriculum_versions
FOR EACH ROW WHEN (NEW.status <> 'draft')
EXECUTE FUNCTION public.memora_audit_review();

CREATE TRIGGER audit_review_update AFTER UPDATE ON public.curriculum_versions
FOR EACH ROW WHEN (OLD.status IS DISTINCT FROM NEW.status)
EXECUTE FUNCTION public.memora_audit_review();

CREATE TRIGGER audit_review_insert AFTER INSERT ON public.question_reports
FOR EACH ROW WHEN (NEW.status <> 'submitted' OR NEW.resolution_code IS NOT NULL OR NEW.resolved_at IS NOT NULL)
EXECUTE FUNCTION public.memora_audit_review();

CREATE TRIGGER audit_review_update AFTER UPDATE ON public.question_reports
FOR EACH ROW WHEN (OLD.status IS DISTINCT FROM NEW.status
      OR OLD.resolution_code IS DISTINCT FROM NEW.resolution_code
      OR OLD.resolved_at IS DISTINCT FROM NEW.resolved_at)
EXECUTE FUNCTION public.memora_audit_review();

CREATE TRIGGER audit_review_insert AFTER INSERT ON public.grading_results
FOR EACH ROW WHEN (NEW.grader_type IN ('human_review','invalidation'))
EXECUTE FUNCTION public.memora_audit_review();
