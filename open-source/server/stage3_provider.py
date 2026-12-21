"""CSTCloud Qwen triad with the installed no-proxy client and protected key pool.

No raw provider response, reasoning text, key, or user input is logged by this module.
Use one provider per server process; run the offline index builder separately at low parallelism.
"""
from __future__ import annotations
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from functools import lru_cache
import importlib.util
import math
import os
from pathlib import Path
import re
import sys
from threading import BoundedSemaphore, Lock
import time

PROVIDER = "cstcloud"
BASE_URL = "https://uni-api.cstcloud.cn/v1"
CHAT_MODEL = "qwen3.5"
ALTERNATE_CHAT_MODEL = "deepseek-v4-flash"
CHAT_MODELS = {CHAT_MODEL, ALTERNATE_CHAT_MODEL}
DEFAULT_CHAT_MODEL = ALTERNATE_CHAT_MODEL  # local trial, not a benchmark-pass assertion
EMBED_MODEL = "qwen3-embedding:8b"
RERANK_MODEL = "qwen3-reranker:8b"
MODELS = {CHAT_MODEL, EMBED_MODEL, RERANK_MODEL}


class ProviderError(RuntimeError):
    """Sanitized control-plane error, safe to send to the local UI."""
    def __init__(self, operation: str, code: str, descr: str, status: int | None = None):
        super().__init__(descr)
        self.operation, self.code, self.status = operation, code, status

    def public(self) -> dict:
        return {"code": self.code, "operation": self.operation, "provider": PROVIDER,
                "provider_status": self.status, "message": str(self)}


@dataclass(frozen=True, slots=True)
class ChatResult:
    content: str
    model: str
    served_model: str
    thinking_enabled: bool
    thinking_observed: bool
    usage: dict
    elapsed_ms: int
    finish_reason: str | None = None


@lru_cache(maxsize=1)
def _bundled():
    p = Path(os.getenv("CSTCLOUD_SKILL_CLIENT") or Path.home()/".codex/skills/cstcloud-model-api/scripts/cstcloud_api.py")
    if not p.is_file():
        raise ProviderError("setup", "skill_not_found", "本机未安装中国科技云 API skill。")
    try:
        spec = importlib.util.spec_from_file_location("_gsq_cstcloud_api", p)
        if spec is None or spec.loader is None:
            raise ImportError("client import")
        mod = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = mod
        spec.loader.exec_module(mod)
        return mod
    except (OSError, ImportError, ValueError) as e:
        raise ProviderError("setup", "skill_unavailable", "中国科技云本机客户端无法加载。") from None


def _int_env(name: str, default: int, minimum: int, maximum: int) -> int:
    try:
        return max(minimum, min(maximum, int(os.getenv(name, str(default)))))
    except ValueError:
        return default


def configured_chat_model():
    model = os.getenv("STAGE3_CHAT_MODEL",DEFAULT_CHAT_MODEL).strip()
    if model not in CHAT_MODELS:
        raise ProviderError("setup","unsupported_chat_model","选择的本机回答模型不在已授权的试用名单。")
    return model


def request_models(model=None):
    return {"provider": PROVIDER, "model": model or configured_chat_model(),
            "embedding_model": EMBED_MODEL, "rerank_model": RERANK_MODEL,
            "thinking_required": True}


class QwenProvider:
    """Qwen-based retrieval; explicit Qwen or DeepSeek generation in the same protected provider."""
    model = DEFAULT_CHAT_MODEL
    embedding_model = EMBED_MODEL
    rerank_model = RERANK_MODEL

    def __init__(self, *, backend=None, chat_model=None):
        self.model=chat_model or configured_chat_model()
        if self.model not in CHAT_MODELS:
            raise ProviderError("setup","unsupported_chat_model","选择的回答模型不在已授权名单。")
        self.backend = backend if backend is not None else _bundled()
        try:
            keys = self.backend.load_api_keys()
            if not keys:
                raise ValueError("no credentials")
        except (self.backend.ApiError, ValueError, OSError):
            raise ProviderError("setup","credentials_unavailable","本机中国科技云凭据不可用；请检查已配置的安全凭据。") from None
        self._keys = tuple(keys)
        self._per_key = tuple(BoundedSemaphore(_int_env("STAGE3_PER_KEY_CONCURRENCY",4,1,10)) for _ in keys)
        self._all = BoundedSemaphore(_int_env("STAGE3_PROVIDER_CONCURRENCY",4,1,12))
        self._lock: Lock = Lock()
        self._served_lock = Lock()
        self._served_models = {}
        self._known: tuple[float, frozenset[str]] | None = None
        self.chat_timeout = _int_env("STAGE3_CHAT_TIMEOUT",225,20,280)
        self.io_timeout = _int_env("STAGE3_RETRIEVAL_TIMEOUT",25,6,90)
        self._model_aliases = {CHAT_MODEL: ("qwen35",), ALTERNATE_CHAT_MODEL: ("deepseekv4flash","dsv4flash"),
                               EMBED_MODEL: ("qwen3embedding8b",), RERANK_MODEL:("qwen3reranker8b",)}

    @property
    def served_models(self) -> dict:
        with self._served_lock:
            return dict(self._served_models)

    def _map_http(self, exc, kind):
        status = int(exc.status)
        typ = getattr(exc, "error_type", "")
        if status in (401,403):
            return ProviderError(kind,"unauthorized","中国科技云凭据或当前模型权限不可用。",status)
        if status == 429:
            return ProviderError(kind,"provider_rate_limited","中国科技云暂时达到调用频率上限。",status)
        if status in (400,422) and typ != "TRANSIENT_TRANSPORT_422":
            return ProviderError(kind,"request_schema","中国科技云不接受当前模型请求格式。",status)
        if status == 404:
            return ProviderError(kind,"provider_route_missing","中国科技云未提供此次请求的模型或接口。",status)
        return ProviderError(kind,"provider_busy","中国科技云模型服务或直连线路暂未返回可用结果。",status)

    def _request(self, kind, api_path, payload=None, *, timeout=None):
        if not self._all.acquire(timeout=4):
            raise ProviderError(kind,"local_busy","本机同时处理的问答已满，请稍后再试。")
        retries = 0
        first = 0
        tried_auth = set()
        transport_422 = False
        try:
            for attempt in range(len(self._keys)+2):  # no unbounded retries; max two transient repeats
                choices = [(first+i)%len(self._keys) for i in range(len(self._keys))]
                choices = [i for i in choices if i not in tried_auth]
                used = next((i for i in choices if self._per_key[i].acquire(blocking=False)), None)
                if used is None:
                    if not choices:
                        raise error
                    raise ProviderError(kind,"local_busy","本机的中国科技云调用已满，请稍后再试。")
                try:
                    client = self.backend.DirectClient(BASE_URL,timeout or self.io_timeout,[self._keys[used]],retries=0)
                    res = client.request_json("POST" if payload is not None else "GET",api_path,payload)
                    if not isinstance(res, dict):
                        raise ProviderError(kind,"bad_provider_payload","中国科技云未返回可解析的模型结果。")
                    return res
                except self.backend.HttpApiError as e:
                    error = self._map_http(e,kind)
                    first = (used+1)%len(self._keys)
                    if e.status in (401,403):
                        tried_auth.add(used)
                        continue
                    if e.status == 422 and getattr(e,"error_type","") == "TRANSIENT_TRANSPORT_422":
                        if transport_422:
                            raise error from None
                        transport_422 = True
                    elif e.status not in (408,425,429,500,502,503,504):
                        raise error from None
                except self.backend.ApiError as e:
                    error = ProviderError(kind,"network_timeout" if "timed out" in str(e).lower() else "direct_connection",
                                          "中国科技云直连超时。" if "timed out" in str(e).lower() else "无法直连中国科技云服务。")
                    # A broken chat POST might have already started inference; do not silently pay/replay.
                    if kind=="chat":
                        raise error from None
                    first = (used+1)%len(self._keys)
                finally:
                    self._per_key[used].release()
                if retries >= (1 if kind=="chat" else 2):
                    raise error from None
                time.sleep(.45*(2**retries))
                retries+=1
            raise error
        finally:
            self._all.release()

    def models(self, *, refresh=False) -> frozenset[str]:
        cached = self._known
        if not refresh and cached and time.monotonic()-cached[0]<300:
            return cached[1]
        with self._lock:
            cached = self._known
            if not refresh and cached and time.monotonic()-cached[0]<300:
                return cached[1]
            r = self._request("models","/models",timeout=min(10,self.io_timeout))
            data = r.get("data")
            if not isinstance(data,list):
                raise ProviderError("models","bad_model_list","中国科技云没有返回可核查的模型列表。")
            ids = frozenset(x.get("id") for x in data if isinstance(x,dict) and isinstance(x.get("id"),str))
            self._known = time.monotonic(), ids
            return ids

    def verify_config(self, *, refresh=False) -> dict:
        ids = self.models(refresh=refresh)
        missing = {self.model,EMBED_MODEL,RERANK_MODEL}-ids
        if missing:
            raise ProviderError("models","model_not_listed","授权模型列表没有："+ "、".join(sorted(missing))+"。")
        return request_models(self.model)

    def _enabled(self, model, kind):
        if model not in self.models():
            raise ProviderError(kind,"model_not_listed",f"授权模型列表没有 {model}，未切换模型。")

    def _served(self, k, model, op):
        served = k.get("model")
        if not isinstance(served,str) or not served.strip():
            served=model
        norm = re.sub(r"[^a-z0-9]","",served.lower())
        if not any(x in norm for x in self._model_aliases[model]):
            raise ProviderError(op,"unexpected_model","供应方返回的模型标识与请求的模型不一致。")
        with self._served_lock:
            self._served_models[op]=served
            self._served_models[model]=served
            if op=="embedding":
                self._served_models["embeddings"]=served
        return served

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        if not 1 <= len(texts) <= 48 or any(not isinstance(t,str) or not t.strip() or len(t)>2200 for t in texts):
            raise ValueError("Embedding batch must be 1–48 nonempty bounded strings")
        self._enabled(EMBED_MODEL,"embedding")
        r = self._request("embedding","/embeddings",{"model":EMBED_MODEL,"input":list(texts),"encoding_format":"float"})
        self._served(r,EMBED_MODEL,"embedding")
        try:
            rows = sorted(r["data"],key=lambda x:x["index"])
            assert [x["index"] for x in rows]==list(range(len(texts)))
            vect = [x["embedding"] for x in rows]
            assert all(isinstance(v,list) and len(v)==4096 and all(isinstance(n,(float,int)) and math.isfinite(n) for n in v) for v in vect)
        except (KeyError,TypeError,AssertionError,ValueError):
            raise ProviderError("embedding","invalid_vectors","Qwen 向量格式或维度与当前索引不符。") from None
        return vect

    def rerank(self, query: str, docs: Sequence[str], top_n: int|None=None) -> list[dict]:
        if not 1<=len(docs)<=80 or not isinstance(query,str) or not 1<=len(query.strip())<=2500 or any(not isinstance(t,str) or not t.strip() or len(t)>2200 for t in docs):
            raise ValueError("Rerank inputs exceed bounded scope")
        self._enabled(RERANK_MODEL, "rerank")
        lim = max(1,min(len(docs),int(top_n or len(docs))))
        r = self._request("rerank","/rerank",{"model":RERANK_MODEL,"query":query,"documents":list(docs),"top_n":lim,"return_documents":False})
        self._served(r,RERANK_MODEL,"rerank")
        try:
            out = [{"index":x["index"],"relevance_score":float(x["relevance_score"])} for x in r["results"]]
            assert len(out)==lim and len({x["index"] for x in out})==lim
            assert all(isinstance(x["index"],int) and 0<=x["index"]<len(docs) and math.isfinite(x["relevance_score"]) for x in out)
        except (KeyError,TypeError,AssertionError,ValueError):
            raise ProviderError("rerank","invalid_ranking","Qwen 精排返回的题号位置不可核对。") from None
        return out

    def chat(self, messages: Sequence[Mapping], *, max_tokens=1536, model=None) -> ChatResult:
        model=model or self.model
        if model not in CHAT_MODELS:
            raise ProviderError("chat","unsupported_chat_model","该模型未获本项目授权，未调用。")
        self._enabled(model,"chat")
        template={"thinking":True} if model==ALTERNATE_CHAT_MODEL else {"enable_thinking":True}
        start = time.monotonic()
        r = self._request("chat","/chat/completions",{
            "model":model, "messages":list(messages),"stream":False,
            "chat_template_kwargs":template,
            "max_tokens":int(max_tokens),"max_length":max(8192,int(max_tokens)),
            "temperature":0.6, "top_p":0.95, "top_k":20, "presence_penalty":0.25},timeout=self.chat_timeout)
        served = self._served(r,model,"chat")
        try:
            choice = r["choices"][0]
            msg = choice["message"]
            content = str(msg.get("content") or "").strip()
            usage = r.get("usage") or {}
            thought = bool(msg.get("reasoning_content") or msg.get("reasoning") or (usage.get("completion_tokens_details") or {}).get("reasoning_tokens"))
            if content.startswith("<think>") and "</think>" in content:
                content = content.split("</think>",1)[1].strip()
                thought = True
        except (IndexError,KeyError,TypeError,AttributeError):
            raise ProviderError("chat","invalid_chat","模型没有返回可核对的答复。") from None
        if not thought:
            raise ProviderError("chat","thinking_not_observed","模型接受了思考参数，但没有返回开启深度思考的可核对信号。")
        if not content or (choice.get("finish_reason")=="length" and not content.rstrip().endswith(("}",chr(96)))) or "<think>" in content:
            raise ProviderError("chat","answer_incomplete","模型已进入深度思考，但最终答复没有完整返回。")
        safe_usage = {k:v for k,v in usage.items() if k in ("prompt_tokens","completion_tokens","total_tokens") and isinstance(v,int)}
        return ChatResult(content,model,served,True,True,safe_usage,round(1000*(time.monotonic()-start)),choice.get("finish_reason"))

