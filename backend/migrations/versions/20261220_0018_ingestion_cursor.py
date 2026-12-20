"""Clear ingestion workflow cursors with their owning update."""

from alembic import op

revision = "20261220_0018"
down_revision = "20261220_0017"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE FUNCTION public.memora_clear_ingestion_cursor() RETURNS trigger
        LANGUAGE plpgsql SECURITY INVOKER SET search_path = public, pg_temp AS $$
        BEGIN
            IF TG_OP = 'DELETE' OR NEW.status IN ('expired', 'deleted') THEN
                UPDATE public.background_jobs
                SET payload = payload - 'workflow',
                    status = CASE WHEN status IN ('leased','queued','retry_wait')
                                  THEN 'cancelled' ELSE status END,
                    lease_owner = NULL, lease_expires_at = NULL,
                    updated_at = now(), row_version = row_version + 1
                WHERE job_type = 'ingestion.extract' AND resource_type = 'learning_update'
                  AND owner_user_id = OLD.user_id AND resource_id = OLD.id
                  AND (payload ? 'workflow' OR status IN ('leased','queued','retry_wait'));
            END IF;
            RETURN NULL;
        END $$;
    """)
    op.execute("REVOKE ALL ON FUNCTION public.memora_clear_ingestion_cursor() FROM PUBLIC")
    op.execute("""
        CREATE TRIGGER clear_ingestion_cursor AFTER DELETE OR UPDATE OF status
        ON public.learning_updates FOR EACH ROW
        EXECUTE FUNCTION public.memora_clear_ingestion_cursor()
    """)


def downgrade() -> None:
    op.execute("DROP TRIGGER clear_ingestion_cursor ON public.learning_updates")
    op.execute("DROP FUNCTION public.memora_clear_ingestion_cursor()")
