-- Experimental operation coordination; apply only after controls and bundle schemas.
BEGIN;
CREATE TABLE IF NOT EXISTS public.mammoth_learner_operation_fences (
    namespace text NOT NULL,
    user_id text NOT NULL,
    operation_id text NOT NULL,
    fence jsonb NOT NULL CHECK (jsonb_typeof(fence) = 'object'),
    PRIMARY KEY (namespace, user_id, operation_id),
    FOREIGN KEY (namespace, user_id)
        REFERENCES public.mammoth_learner_bundles(namespace, user_id),
    FOREIGN KEY (namespace, user_id, operation_id)
        REFERENCES public.mammoth_learning_operations(namespace, user_id, id) ON DELETE CASCADE
);
ALTER TABLE public.mammoth_learner_operation_fences ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.mammoth_learner_operation_fences FROM PUBLIC, anon, authenticated;
GRANT SELECT, INSERT ON public.mammoth_learner_operation_fences TO service_role;
COMMIT;
