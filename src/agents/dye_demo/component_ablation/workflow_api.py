"""Select a versioned workflow interface once, before isolated study workers start."""
import os

if os.getenv("ABLATION_REQUEST_SET") == "synthesis_v4":
    from .v4_workflow import (
        V4ScientificPlan as V3ScientificPlan, V4FinalAnswer as V3FinalAnswer,
        V4CompiledPlan as V3CompiledPlan, is_v4_config as is_v3_config,
        apply_v4_plan_dict as apply_v3_plan_dict, compile_v4_plan as compile_v3_plan,
        read_v4_text_plan as read_v3_text_plan, v4_plan_evidence as v3_plan_evidence,
        parse_v4_final_answer as parse_v3_final_answer,
        canonical_v4_science_projection as canonical_v3_science_projection,
    )
else:
    from .v3_workflow import (
        V3ScientificPlan, V3FinalAnswer, V3CompiledPlan, is_v3_config,
        apply_v3_plan_dict, compile_v3_plan, read_v3_text_plan, v3_plan_evidence,
        parse_v3_final_answer, canonical_v3_science_projection,
    )

from .v3_workflow import calculate_v3_dilution_volumes, extract_v3_session_metrics
