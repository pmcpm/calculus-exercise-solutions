"""Minimal adapter for the existing Qwen embedding and rerank client interface."""
import os
import httpx

class ApiError(Exception):
    pass

class HttpApiError(ApiError):
    def __init__(self, status):
        self.status = status

def load_api_keys():
    k = os.environ.get('CSTCLOUD_API_KEY', '').strip()
    return [k] if k else []

class DirectClient:
    def __init__(self, base, timeout, keys, retries=0):
        self.base, self.timeout, self.key = base, timeout, keys[0]

    def request_json(self, method, path, payload):
        from usage_runtime import retrieval
        return retrieval(self._request_json,method,path,payload)
    def _request_json(self, method, path, payload):
        if path not in ('/embeddings','/rerank','/models'):
            raise ApiError('Unsupported operation')
        try:
            with httpx.Client(timeout=self.timeout, trust_env=False) as client:
                res = client.request(method, self.base + path, json=payload,
                                     headers={'Authorization':'Bearer ' + self.key})
                if not res.is_success:
                    raise HttpApiError(res.status_code)
                return res.json()
        except (ValueError, httpx.HTTPError):
            raise ApiError('CST unavailable') from None
