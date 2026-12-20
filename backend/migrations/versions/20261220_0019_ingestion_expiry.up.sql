CREATE OR REPLACE FUNCTION memora_ingestion_context(p_update_id uuid, p_user_id uuid)
RETURNS jsonb
LANGUAGE sql
VOLATILE
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
  SELECT jsonb_build_object(
    'update', jsonb_build_object(
      'id', lu.id, 'user_id', lu.user_id, 'subject_id', lu.subject_id,
      'input_type', lu.input_type, 'status', lu.status,
      'manual_text_ciphertext', encode(lu.manual_text_ciphertext, 'base64'),
      'curriculum_version_id', lu.curriculum_version_id
    ),
    'uploads', COALESCE((
      SELECT jsonb_agg(jsonb_build_object(
        'id', su.id, 'object_key', su.object_key,
        'declared_name', su.declared_name,
        'declared_media_type', su.declared_media_type,
        'byte_size', su.byte_size, 'content_sha256', su.content_sha256,
        'status', su.status
      ) ORDER BY su.created_at, su.declared_name, su.id)
      FROM source_uploads su
      WHERE su.learning_update_id = lu.id AND su.user_id = lu.user_id
        AND su.status IN ('processing','validated','uploaded')
    ), '[]'::jsonb)
  )
  FROM learning_updates lu
  WHERE lu.id = p_update_id AND lu.user_id = p_user_id
    AND (lu.status = 'committed' OR lu.expires_at IS NULL OR lu.expires_at > clock_timestamp())
$$;

CREATE OR REPLACE FUNCTION memora_ingestion_mark_update(
  p_update_id uuid, p_user_id uuid, p_status text, p_failure_code text
)
RETURNS boolean
LANGUAGE sql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
  UPDATE learning_updates
  SET status = p_status, failure_code = p_failure_code,
      updated_at = now(), row_version = row_version + 1
  WHERE id = p_update_id AND user_id = p_user_id AND status = 'processing'
    AND (expires_at IS NULL OR expires_at > clock_timestamp())
  RETURNING true
$$;
