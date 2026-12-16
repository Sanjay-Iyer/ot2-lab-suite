"""Small data helpers without agent/evaluator coupling."""
import json
from pathlib import Path
import hashlib


def json_text(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)


def fingerprint(value):
    return hashlib.sha256(json_text(value).encode()).hexdigest()


def write(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    from ..component_ablation.llm_debug import sanitize, data
    path.write_text(json.dumps(sanitize(data(value)), ensure_ascii=False, indent=2, default=str), encoding='utf-8')


def load(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def quiet_known_schema_warning():
    """Suppress only this acknowledged adapter warning in V5 parent/worker processes."""
    import logging
    class KnownSchemaWarning(logging.Filter):
        def filter(self, record):
            return record.getMessage() != "Key 'additionalProperties' is not supported in schema, ignoring"
    for name in ('langchain_google_vertexai.functions_utils', 'langchain_google_vertexai._functions_utils',
                 'langchain_google_genai._function_utils'):
        logger = logging.getLogger(name)
        if not any(type(f).__name__ == 'KnownSchemaWarning' for f in logger.filters):
            logger.addFilter(KnownSchemaWarning())


def model_client(timeout, max_output_tokens):
    """Keep the existing provider/route; apply V5 generation and request budgets."""
    from src.core.config import Config
    client = Config.get_llm(temperature=0, max_retries=0, timeout=timeout)
    fields = getattr(type(client), 'model_fields', {})
    # ChatVertexAI releases differ in timeout naming. Do not migrate the SDK or
    # change V1–V4 configuration; set the installed client's actual V5 fields.
    for name in ('timeout', 'request_timeout'):
        if name in fields:
            setattr(client, name, timeout)
            if name=='timeout' and isinstance(getattr(client, 'model_kwargs', None), dict):
                client.model_kwargs.pop('request_timeout', None)
            break
    if 'max_output_tokens' in fields:
        client.max_output_tokens = max_output_tokens
    elif 'max_tokens' in fields:
        client.max_tokens = max_output_tokens
    else:
        raise ValueError('Installed model client has no supported output-token budget field.')
    return client
