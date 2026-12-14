"""Explicit image egress gate and bounded JSON transport. Never propagate provider text."""
import hashlib
import json
import os
import re
import time
from dataclasses import dataclass, field
from urllib.parse import urlsplit

import httpx

BEIJING = 'https://dashscope.aliyuncs.com/compatible-mode/v1'


class VisionError(ValueError):
    pass


class FieldError(VisionError):
    """Keep the public code stable. Never propagate provider values in diagnostics."""
    def __init__(self, reason, index, kind):
        from app.trace import FIELD_KINDS
        super().__init__('vision_invalid_fields')
        self.details = {'validation_reason': reason}
        if index is not None:
            self.details['field_index'] = index
        if isinstance(kind, str) and kind in FIELD_KINDS:
            self.details['field_kind'] = kind
        self.add_note(' '.join(f'{k}={v}' for k, v in self.details.items()))


@dataclass(frozen=True)
class Settings:
    provider: str
    model: str
    endpoint: str
    key: str = field(repr=False)
    timeout: float
    retries: int
    temperature: float
    max_tokens: int
    thinking: bool


def settings():
    if os.getenv('AUDIT_ALLOW_IMAGE_EGRESS') != '1' or os.getenv('AUDIT_VISION_MODE') != 'live':
        raise VisionError('image_egress_disabled')
    provider = os.getenv('VISION_PROVIDER', 'openai-compatible')
    bailian = provider == 'bailian'
    base = (os.getenv('VISION_BASE_URL') or (BEIJING if bailian else '')).rstrip('/')
    model = os.getenv('VISION_MODEL') or ('qwen4-max' if bailian else '')
    key = os.getenv('VISION_API_KEY') or (os.getenv('DASHSCOPE_API_KEY') if bailian else None)
    try:
        url = urlsplit(base)
        local = url.hostname in ('127.0.0.1', 'localhost', '::1') and url.scheme == 'http'
        cfg = Settings(provider, model, base + '/chat/completions', key,
                       float(os.getenv('VISION_TIMEOUT_SECONDS', '20')), int(os.getenv('VISION_MAX_RETRIES', '0')),
                       float(os.getenv('VISION_TEMPERATURE', '0')), int(os.getenv('VISION_MAX_TOKENS', '4096')),
                       os.getenv('VISION_ENABLE_THINKING', '0') == '1')
        if (provider not in ('bailian', 'openai-compatible') or not model or not key or not key.strip()
                or not url.hostname or url.username or url.query or url.fragment or (not local and url.scheme != 'https')
                or (bailian and not local and base != BEIJING) or not 0 < cfg.timeout <= 28
                or not 0 <= cfg.retries <= 2 or not 0 <= cfg.temperature <= 2 or not 1 <= cfg.max_tokens <= 32768
                or os.getenv('VISION_ENABLE_THINKING', '0') not in ('0', '1')):
            raise ValueError
    except ValueError:
        raise VisionError('vision_not_configured') from None
    return cfg


def profile():
    cfg = settings()
    return hashlib.sha256(json.dumps([cfg.provider, cfg.model, cfg.endpoint]).encode()).hexdigest()


def provider_error(status, body):
    error = body.get('error', body)
    raw = str(error.get('code') or error.get('type') or '') if isinstance(error, dict) else ''
    # Only retain machine codes, never the message, request id or response body.
    code = raw if re.fullmatch(r'[A-Za-z0-9_.-]{1,64}', raw) and not re.search('sk-|secret|bearer|token', raw, re.I) else None
    if re.search('rate.?limit|throttl', raw, re.I):
        return 'provider_rate_limited', code
    if status == 402 or re.search('quota|balance|arrear|allocation|insufficient|overdue|free.?tier|prepaid', raw, re.I):
        return 'provider_quota_exhausted', code
    if status == 401 or re.search('unauthorized|invalid.?api.?key|authentication', raw, re.I):
        return 'provider_auth_failed', code
    if status == 429:
        return 'provider_rate_limited', code
    if status in (408, 504):
        return 'provider_timeout', code
    if status >= 500:
        return 'provider_unavailable', code
    return 'provider_rejected', code


def usage_fields(usage):
    usage = usage if isinstance(usage, dict) else {}
    def measured(key, detail=None):
        source = usage.get(detail) if detail else usage
        n = source.get(key) if isinstance(source, dict) else None
        return n if type(n) is int and n >= 0 else None
    return dict(input_tokens=measured('prompt_tokens'), output_tokens=measured('completion_tokens'),
                total_tokens=measured('total_tokens'), cache_read_tokens=measured('cached_tokens', 'prompt_tokens_details'),
                reasoning_tokens=measured('reasoning_tokens', 'completion_tokens_details'))


def unique_object(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError('duplicate key')
    return dict(pairs)


def request_json(instruction, content, timeout, validate, record=None, *, schema=None):
    cfg = settings()
    payload = dict(model=cfg.model, response_format={'type': 'json_object'}, stream=False,
                   temperature=cfg.temperature, max_tokens=cfg.max_tokens,
                   messages=[{'role': 'system', 'content': instruction}, {'role': 'user', 'content': content}])
    if cfg.provider == 'bailian':
        payload['enable_thinking'] = cfg.thinking
    if schema and cfg.provider == 'bailian' and cfg.model == 'qwen4-max' and not cfg.thinking:
        payload['response_format'] = dict(type='json_schema', json_schema=dict(
            name='page_evidence', strict=True, schema=schema))
    params = dict(provider=cfg.provider, vision_model=cfg.model, temperature=cfg.temperature,
                  timeout_ms=cfg.timeout*1000, max_tokens=cfg.max_tokens, max_retries=cfg.retries,
                  thinking=cfg.thinking if cfg.provider == 'bailian' else None,
                  prompt_sha256=hashlib.sha256(instruction.encode()).hexdigest())
    params['config_sha256'] = hashlib.sha256(json.dumps(
        [cfg.endpoint, payload["response_format"], {k:v for k,v in params.items() if k != 'prompt_sha256'}], sort_keys=True).encode()).hexdigest()
    deadline = time.monotonic() + min(timeout, 28)
    with httpx.Client(trust_env=False, follow_redirects=False) as client:
        for retry in range(cfg.retries + 1):
            start = time.monotonic()
            if start >= deadline:
                raise VisionError('provider_timeout')
            meta = dict(params, retry_count=retry, **usage_fields(None))
            error = None
            try:
                limit = min(deadline, start + cfg.timeout)
                with client.stream('POST', cfg.endpoint, json=payload, timeout=limit-start,
                                   headers={'Authorization': 'Bearer ' + cfg.key}) as response:
                    status = meta['http_status'] = response.status_code
                    raw = bytearray()
                    for chunk in response.iter_bytes():
                        if time.monotonic() > limit:
                            raise VisionError('provider_timeout')
                        raw.extend(chunk)
                        if len(raw) > 2**20:
                            raise VisionError('vision_invalid_json')
                try:
                    body = json.loads(raw)
                except (ValueError, RecursionError):
                    body = None
                if not isinstance(body, dict):
                    body = {}
                meta.update(usage_fields(body.get('usage')))
                if isinstance(body.get('model'), str):
                    meta['response_model'] = body['model']
                if status != 200 or body.get('error') or (body.get('code') and not body.get('choices')):
                    error, meta['provider_code'] = provider_error(status, body)
                    raise VisionError(error)
                choices = body.get('choices')
                if not isinstance(choices, list) or len(choices) != 1 or not isinstance(choices[0], dict):
                    raise VisionError('vision_invalid_json')
                choice = choices[0]
                reason = meta['stop_reason'] = choice.get('finish_reason')
                message = choice.get('message')
                if reason not in (None, 'stop') or not isinstance(message, dict) or message.get('refusal'):
                    raise VisionError('provider_rejected' if reason != 'length' else 'vision_truncated')
                text = message.get('content')
                if not isinstance(text, str) or not text.strip():
                    raise VisionError('vision_empty_response')
                try:
                    result = json.loads(text, object_pairs_hook=unique_object)
                except (ValueError, RecursionError):
                    raise VisionError('vision_invalid_json') from None
                return validate(result)
            except FieldError as exc:
                error = str(exc)
                meta.update(exc.details)
                raise
            except VisionError as exc:
                error = str(exc)
            except httpx.TimeoutException:
                error = 'provider_timeout'
            except httpx.HTTPError:
                error = 'provider_unavailable'
            finally:
                if record:
                    record(**meta, elapsed_ms=(time.monotonic()-start)*1000,
                           error_code=error)
            if retry >= cfg.retries or error not in ('provider_unavailable', 'provider_timeout'):
                raise VisionError(error)
