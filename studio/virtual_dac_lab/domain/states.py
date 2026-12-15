"""Canonical lifecycle labels shared by documentation and Lab reports."""
SOURCE_STATES = (
    "SOURCE_REGISTERED", "DIGITIZED_UNVERIFIED", "VISUAL_AUDIT_REQUIRED",
    "DIGITIZATION_VALIDATED", "MODEL_CREATED", "MODEL_VALIDATED",
    "COMPONENT_APPROVED", "REJECTED",
)
JOB_STATES = ("queued", "running", "cancelling", "completed", "cancelled", "failed")
CANDIDATE_STATES = ("MODEL_DRAFT", "MODEL_VALIDATED", "NUMERIC_CANDIDATE_ONLY", "REJECTED")
