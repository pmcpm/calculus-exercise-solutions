"""Loopback and same-origin checks shared by local API routes."""
from urllib.parse import urlsplit
from fastapi import HTTPException


def check_local(req):
    if req.url.hostname not in {"127.0.0.1","localhost","::1","testserver"}:
        raise HTTPException(403,{"code":"local_only","message":"此问答服务仅供本机使用。"})
    if req.headers.get("sec-fetch-site") in ("cross-site","same-site"):
        raise HTTPException(403,{"code":"same_origin","message":"请从本机教材页面打开问答。"})
    ref=req.headers.get("origin")
    if ref:
        v=urlsplit(ref)
        try:
            valid=v.scheme in ("http","https") and v.netloc==req.url.netloc and v.scheme==req.url.scheme
        except ValueError:
            valid=False
        if not valid:
            raise HTTPException(403,{"code":"same_origin","message":"请从本机教材页面打开问答。"})


