"""Loopback GraphRAG's opted-in Apinebula chat transport. No other generation fallback."""
from __future__ import annotations

import ctypes
from ctypes import wintypes
from dataclasses import dataclass
import getpass
import json
import os
from pathlib import Path
import re
import sys
from threading import BoundedSemaphore, Lock
from time import monotonic
from urllib.error import HTTPError, URLError
from urllib.request import Request, ProxyHandler, HTTPRedirectHandler, build_opener

from .stage3_provider import ChatResult, ProviderError, QwenProvider, EMBED_MODEL, RERANK_MODEL

CHAT_MODEL="gpt-6.2-sol"
PROVIDER="apinebula"
URL="https://apinebula.cc/v1/chat/completions"
_KEY_PATTERN=re.compile(r"^sk-[A-Za-z0-9_-]{14,180}$")

class _Blob(ctypes.Structure):
    _fields_=[("length",wintypes.DWORD),("pointer",ctypes.c_void_p)]


def _dpapi(raw, encrypt):
    if os.name!="nt":raise OSError("Windows credential store required")
    crypt=ctypes.WinDLL("crypt32",use_last_error=True)
    kernel=ctypes.WinDLL("kernel32",use_last_error=True)
    crypt.CryptProtectData.argtypes=[ctypes.POINTER(_Blob),wintypes.LPCWSTR,ctypes.c_void_p,ctypes.c_void_p,
                                    ctypes.c_void_p,wintypes.DWORD,ctypes.POINTER(_Blob)]
    crypt.CryptUnprotectData.argtypes=[ctypes.POINTER(_Blob),ctypes.c_void_p,ctypes.c_void_p,ctypes.c_void_p,
                                      ctypes.c_void_p,wintypes.DWORD,ctypes.POINTER(_Blob)]
    kernel.LocalFree.argtypes=[ctypes.c_void_p]
    kernel.LocalFree.restype=ctypes.c_void_p
    buf=ctypes.create_string_buffer(raw)
    inp=_Blob(len(raw),ctypes.cast(buf,ctypes.c_void_p))
    out=_Blob()
    fn=crypt.CryptProtectData if encrypt else crypt.CryptUnprotectData
    if not fn(ctypes.byref(inp),"教材问答 Apinebula" if encrypt else None,None,None,None,1,ctypes.byref(out)):
        raise OSError("Windows credential operation did not succeed")
    try:
        return ctypes.string_at(out.pointer,out.length)
    finally:
        if out.pointer:
            ctypes.memset(out.pointer,0,out.length)
            kernel.LocalFree(out.pointer)
        ctypes.memset(ctypes.addressof(buf),0,len(raw))


def key_path():
    return Path(os.getenv("LOCALAPPDATA") or Path.home())/"calculus-stage2"/"apinebula"/"chat-key.dpapi"


def enroll():
    secret=getpass.getpass("Apinebula token (hidden input): ").strip()
    if not _KEY_PATTERN.fullmatch(secret):
        print("Token format was not accepted.",file=sys.stderr);return 2
    p=key_path();p.parent.mkdir(parents=True,exist_ok=True)
    protected=_dpapi(secret.encode("ascii"),True)
    carry=p.with_suffix(".new")
    carry.write_bytes(protected);carry.replace(p)
    # Only a boolean is printed; the key, fingerprint, paths and provider payload are never logged.
    print("Protected token saved for this Windows user.")
    return 0


def _load():
    try:
        val=_dpapi(key_path().read_bytes(),False).decode("ascii")
        if not _KEY_PATTERN.fullmatch(val):raise ValueError("shape")
        return val
    except (OSError,ValueError,UnicodeError):
        raise NebulaError("setup","credentials_unavailable","本机的在线答疑凭据未就绪。") from None


class NebulaError(ProviderError):
    def public(self):
        return {**super().public(),"provider":PROVIDER}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):return None


class ApinebulaProvider:
    model=CHAT_MODEL
    generation_provider=PROVIDER
    thinking_required=False
    def __init__(self,*,retrieval=None,opener=None,key=None):
        if os.getenv("STAGE3_APINEBULA_ENABLED")!="1":
            raise NebulaError("setup","disabled","本机在线答疑尚未启用。")
        self._key=key or _load()
        self._retrieval=retrieval if retrieval is not None else QwenProvider(chat_model="qwen3.5")
        self._opener=opener if opener is not None else build_opener(ProxyHandler({}),NoRedirect())
        self._slots=BoundedSemaphore(2)
        self._lock=Lock()
        self._served=None
        try:
            self.timeout=max(25,min(100,int(os.getenv("STAGE3_APINEBULA_TIMEOUT","75"))))
        except ValueError:
            self.timeout=75
    @property
    def served_models(self):
        with self._lock:
            return {**self._retrieval.served_models,**({"chat":self._served} if self._served else {})}
    def embed(self,texts):
        return self._retrieval.embed(texts)
    def rerank(self,query,docs,top_n=None):
        return self._retrieval.rerank(query,docs,top_n=top_n)
    def verify_config(self):
        self._retrieval._enabled(EMBED_MODEL,"embedding")
        self._retrieval._enabled(RERANK_MODEL,"rerank")
        return True
    def chat(self,messages,*,max_tokens=1400,model=None):
        if model not in (None,CHAT_MODEL):
            raise NebulaError("chat","unsupported_chat_model","本机仅启用了当前答疑模型。")
        if not 1<=len(messages)<=5 or any(m.get("role") not in ("system","user","assistant")
            or not isinstance(m.get("content"),str) for m in messages):
            raise NebulaError("chat","request_schema","本轮答疑的请求格式不正确。")
        payload=json.dumps({"model":CHAT_MODEL,"messages":list(messages),"stream":False,
                            "max_tokens":max(256,min(7500,int(max_tokens)))},
                           ensure_ascii=False,separators=(",",":")).encode("utf-8")
        if len(payload)>51000:
            raise NebulaError("chat","request_over_budget","这次材料较长，请把问题分开问。")
        request=Request(URL,data=payload,method="POST",headers={"Authorization":"Bearer "+self._key,
            "Content-Type":"application/json","Accept":"application/json","User-Agent":"LocalCalculusReader/1"})
        if not self._slots.acquire(timeout=3):
            raise NebulaError("chat","local_busy","本机正在处理其它答疑。")
        t=monotonic()
        try:
            with self._opener.open(request,timeout=self.timeout) as rr:
                raw=rr.read(524289)
                if len(raw)>524288:
                    raise NebulaError("chat","invalid_chat","本轮回复超过本机可处理范围。")
                decoded=json.loads(raw)
        except HTTPError as e:
            code=int(e.code)
            if 300<=code<400:
                raise NebulaError("chat","redirect_blocked","已拒绝在线答疑试图跳转到其它地址。",code) from None
            if code in (401,403):
                raise NebulaError("chat","unauthorized","在线答疑没有通过本机授权。",code) from None
            if code==429:
                raise NebulaError("chat","provider_rate_limited","在线答疑暂时繁忙，请稍后重试。",code) from None
            raise NebulaError("chat","provider_unavailable","在线答疑暂未完成，可稍后重试。",code) from None
        except (URLError,TimeoutError,OSError) as e:
            raise NebulaError("chat","network_timeout","在线答疑连接暂未返回。") from None
        except (ValueError,TypeError):
            raise NebulaError("chat","invalid_chat","在线答疑没有返回可核对的正文。") from None
        finally:
            self._slots.release()
        try:
            v=decoded["choices"][0];message=v["message"]; served=decoded.get("model")
            content=message.get("content")
            finish=v.get("finish_reason")
            usage=decoded.get("usage") or {}
        except (KeyError,IndexError,TypeError,AttributeError):
            raise NebulaError("chat","invalid_chat","在线答疑没有返回可核对的正文。") from None
        if served != CHAT_MODEL:
            raise NebulaError("chat","unexpected_model","返回型号与启用配置不一致，未采用答复。")
        if not isinstance(content,str) or not content.strip() or finish not in ("stop","end_turn") or "<think>" in content.lower():
            raise NebulaError("chat","answer_incomplete","在线答疑没有返回完整正文。")
        with self._lock:
            self._served=served
        # This integration sends no independent thinking parameter and never treats latency,
        # a model name, or undocumented response fields as proof of such a setting.
        meta={k:usage[k] for k in ("prompt_tokens","completion_tokens","total_tokens")
              if isinstance(usage,dict) and isinstance(usage.get(k),int)}
        return ChatResult(content.strip(),CHAT_MODEL,served,False,False,meta,
                          round(1000*(monotonic()-t)),finish)


if __name__=="__main__":
    if sys.argv[1:]!=["enroll"]:raise SystemExit("Use the enroll command with hidden terminal input.")
    raise SystemExit(enroll())
