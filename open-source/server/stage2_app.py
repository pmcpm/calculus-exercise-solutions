from pathlib import Path
import json
import shutil
import subprocess
from threading import BoundedSemaphore
from fastapi import HTTPException
from pydantic import BaseModel, Field
from fastapi import FastAPI
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from .store import router

ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / "kg" / "local"
app = FastAPI(title="高等数学学习工作台（本机）", docs_url=None, redoc_url=None, openapi_url=None)
app.include_router(router)

@app.get("/", include_in_schema=False)
def home():
    return RedirectResponse("/kg/local/stage2/index.html")

@app.get("/health", include_in_schema=False)
def health():
    return {"ok": True, "mode": "local-stage2", "graphrag": True}

# Only the private learning site and the source assets referenced by its pages.
# The checkout, raw TeX and account database are not mounted as static files.
for url, directory in (
    ("/kg/local/stage2", LOCAL / "stage2"),
    ("/kg/local/study", LOCAL / "study"),
    ("/kg/local/pdf", LOCAL / "pdf"),
    ("/docs", ROOT / "docs"),
):
    app.mount(url, StaticFiles(directory=directory,html=url=="/docs"), name=url.strip("/").replace("/", "-"))

@app.get("/study-tools/", include_in_schema=False)
def study_tools():
    return RedirectResponse("/kg/local/stage2/index.html")


class Query(BaseModel):
    question: str = Field(min_length=1,max_length=1200)
    ids: list[str] = Field(default_factory=list,max_length=8)
    selected_text: str = Field(default='',max_length=2200)

_slots = BoundedSemaphore(2)
@app.post("/api/query")
def evidence_query(request: Query):
    """Return the same evidence paths, quoted sources and answer text as the offline page."""
    if not request.question.strip() or any(len(x)>160 for x in request.ids):
        raise HTTPException(422, "问题或题号格式不合适")
    node=shutil.which("node")
    if not node:
        raise HTTPException(503, "本地接口需 Node.js；网页上的离线检索不受影响")
    if not _slots.acquire(blocking=False):
        raise HTTPException(429, "本机正处理其他问题，请稍后重试")
    try:
        out=subprocess.run([node,str(ROOT/'server/stage2_query_bridge.cjs')],input=json.dumps(request.model_dump(),ensure_ascii=False).encode('utf-8'),capture_output=True,timeout=15,check=False,shell=False)
        if out.returncode: raise HTTPException(503,"请先完整生成或解压阶段 2 数据")
        result=json.loads(out.stdout)
        result["source_base"]="/kg/local/stage2/"
        return result
    except subprocess.TimeoutExpired as e:
        raise HTTPException(503,"这次本地检索超时，请缩小范围") from e
    finally:
        _slots.release()
