"""Provider usage normalization only; no scientific fixtures or model requests."""
from __future__ import annotations
from typing import Any
from src.agents.dye_demo.component_ablation.standardized_support import scrub

TOKEN_FIELDS = ("input_tokens", "output_tokens", "reasoning_tokens", "total_tokens", "cached_tokens", "uncached_tokens", "tool_use_prompt_tokens")


def normalized_usage(reply: Any) -> dict:
    sdk = getattr(reply, "usage_metadata", None) or {}
    metadata = getattr(reply, "response_metadata", None) or {}
    raw = metadata.get("usage_metadata") or metadata.get("usageMetadata") or metadata.get("token_usage") or {}
    def count(*values):
        return next((int(v) for v in values if isinstance(v,(int,float)) and not isinstance(v,bool) and v>=0),None)
    def field(snake,camel):return count(raw.get(snake),raw.get(camel))
    candidate=field('candidates_token_count','candidatesTokenCount')
    prompt=field('prompt_token_count','promptTokenCount')
    thoughts=field('thoughts_token_count','thoughtsTokenCount')
    if thoughts is None:thoughts=count((sdk.get('output_token_details') or {}).get('reasoning'),sdk.get('reasoning_tokens'))
    cached=count(field('cached_content_token_count','cachedContentTokenCount'),(sdk.get('input_token_details') or {}).get('cache_read'),sdk.get('cached_tokens'))
    incoming=count(prompt,sdk.get('input_tokens'),raw.get('prompt_tokens'))
    outgoing=count(candidate,sdk.get('output_tokens'),raw.get('completion_tokens'))
    total=count(field('total_token_count','totalTokenCount'),sdk.get('total_tokens'),raw.get('total_tokens'))
    tool_tokens=field('tool_use_prompt_token_count','toolUsePromptTokenCount')
    # Cached input is already included in the prompt. Preserve totals rather than
    # summing potentially overlapping SDK output/reasoning categories.
    result=dict(input_tokens=incoming,output_tokens=outgoing,reasoning_tokens=thoughts,total_tokens=total,
                cached_tokens=cached,uncached_tokens=incoming-cached if incoming is not None and cached is not None and cached<=incoming else None,
                tool_use_prompt_tokens=tool_tokens,
                output_semantics='provider_candidate_tokens' if candidate is not None else 'sdk_output_overlap_unverified',
                raw_provider_usage=scrub(raw),raw_sdk_usage=scrub(sdk),finish_reason=metadata.get('finish_reason'),
                provider_model=metadata.get('model_name') or metadata.get('model_version'),
                reasoning_text_available=False)
    if all(v is not None for v in (prompt,candidate,thoughts,total)):
        result['reported_total_minus_known_categories']=total-prompt-candidate-thoughts-(tool_tokens if tool_tokens is not None else 0)
        result['reconciliation_scope']='Prompt + candidates + thoughts + tool-use prompt when reported; absent tool-use count is not asserted to be measured zero.'
    else:result['reported_total_minus_known_categories']=None
    return result


def aggregate_usage(responses: list[dict]) -> dict:
    return {key:sum(r[key] for r in responses) if responses and all(r.get(key) is not None for r in responses) else None for key in TOKEN_FIELDS}
