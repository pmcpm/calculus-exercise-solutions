# 系统架构与运行方式

> 基准版本：前端 GitHub Pages `0f2bf6f` · 后端魔搭创空间 `bfc8ccb`（2026-12-21）

本文面向对项目工程实现感兴趣的读者与维护者，说明「高等数学习题全解」静态阅读站、魔搭托管的 AI 教材问答与学习同步服务、知识库与检索索引、模型接入层及持久化边界，并给出可核对的本地构建与测试方法。

---

## 1. 总体架构

系统采用**静态前端（GitHub Pages）+ 轻量后端（魔搭创空间）**的前后端分离结构：

- **教材正文、A4 PDF、知识图谱、逐题索引、自主组卷与本机备份**全部以纯静态文件托管在 GitHub Pages，离线或无后端时仍可正常阅读、浏览图谱、组卷与本地导出。
- **AI 教材问答、混合检索、学习账号加密同步与回答评价**由魔搭创空间单容器后端提供，前端通过严格受限的 HTTPS 跨域接口与后端通信。

```mermaid
flowchart TB
    subgraph Client["浏览器端（GitHub Pages 静态站点）"]
        Reader["教材阅读页与补充结论 · docs/*.html + MathJax 3.2.2"]
        Dock["侧边悬浮 问AI 与选段引用 · study-dock.js + chat.html"]
        KGUI["知识图谱 / 逐题索引 / 自主组卷 · graph/index/exam.html"]
        PDFV["原卷 PDF 页码定位阅读器 · docs/pdf-view/"]
        Account["我的学习与本机备份 · docs/account/ + docs/backup/"]
        LocalStore["浏览器本地存储 · IndexedDB / localStorage / sessionStorage"]
    end

    subgraph Cloud["魔搭创空间后端（单 Worker FastAPI / Uvicorn）"]
        PagesAPI["Pages 跨域桥接与鉴权 · /api/pages/*"]
        LearnAPI["加密学习档案与评价接口 · /api/learn/*"]
        Agent["QA Agent 调度与会话管理 · engine + tools + sessions"]
        Evidence["证据打包与引用核验 · evidence + book/exam_topics"]
        Hybrid["混合检索与考频引擎 · retrieval + fulltext.sqlite3"]
        Quota["用量账本与并发/频率控制"]
        PrivDB["服务端持久化存储 · 加密档案密文 / 回合头摘要 / 用量与限流库"]
    end

    subgraph Models["外部模型服务层"]
        LLM["生成模型接口 · gpt-6.2-sol OpenAI 兼容 SSE"]
        Emb["向量与重排接口 · qwen3-embedding:8b / qwen3-reranker:8b"]
    end

    Reader <--> Dock
    KGUI <--> Dock
    Dock --> PDFV
    Account <--> LocalStore
    KGUI <--> LocalStore
    Dock <--> LocalStore

    Dock -- "HTTPS POST + NDJSON 流（Origin 严格校验）" --> PagesAPI
    Account -- "HTTPS POST（浏览器端 AES-GCM 密文）" --> LearnAPI

    PagesAPI --> Quota
    PagesAPI --> Agent
    Agent --> Hybrid
    Agent --> Evidence
    Agent -- "OpenAI 兼容 SSE" --> LLM
    Hybrid -- "Embedding / Rerank" --> Emb
    Agent --> PrivDB
    LearnAPI --> PrivDB
    Quota --> PrivDB
```

---

## 2. 一次问答请求的完整时序

前端并非使用浏览器原生 `EventSource`（SSE），而是由 `fetch` 发起 `POST /api/pages/stream`，接收 **`application/x-ndjson`**（按行分隔的 JSON 事件流）；后端与上游生成模型之间则通过 `_sse.py` 解析标准 OpenAI 兼容 SSE 流。

```mermaid
sequenceDiagram
    autonumber
    participant U as 学生浏览器 (Pages)
    participant B as 魔搭后端 (Pages 桥接与鉴权)
    participant E as QA Agent (engine.py)
    participant R as 混合检索与本地知识库
    participant M as 生成模型 (gpt-6.2-sol)

    opt 首次建立课堂问答会话（未持有效短期授权）
        U->>B: POST /api/pages/connect {browser, code}
        B-->>U: 返回短期授权 grant (TTL 2h, 仅存 sessionStorage)
    end

    U->>B: POST /api/pages/stream (grant, 可选 study_session, 问题, 选段/节点, 历史签名回执)
    B->>B: 校验 Origin / 授权 / 游客或账号额度与并发
    B->>E: 创建或复用 Job (conversation_id + turn_id + attempt_id)
    E-->>U: NDJSON 事件 start（之后每 3s 发送 heartbeat 保活）

    E->>R: 确定性预取：显式题号/选段锚点 + 章节/考频快路径
    alt 命中纯事实零模型快路径（如定位页码、查考频口径）
        R-->>E: 返回已核验结构化事实
        E-->>U: NDJSON 事件 answer (origin=verified_local, 不消耗生成调用)
    else 需要生成或 Agent 工具循环
        loop 最多 3 轮工具调用 / 8 次工具执行
            E->>M: 发送系统约束 + 已打包证据 + 6 个只读工具 Schema
            M-->>E: 返回 tool_calls 或直接流式输出文本 delta
            opt 模型发起工具调用
                E-->>U: NDJSON 事件 tool（界面显示当前检索阶段）
                E->>R: 执行只读检索 / 考频 / 图谱工具（含向量与重排）
                R-->>E: 返回新证据块并按 A/B/C/D 槽位打包
            end
            E-->>U: NDJSON 事件 delta（前端增量安全 Markdown + MathJax 渲染）
        end
        E->>E: 核验 [E#] 引用与 PDF 物理页码，签发本轮 HMAC 历史回执
        E-->>U: NDJSON 事件 answer（含 verified source_groups、子图、复核凭据）
    end

    opt 断线重连或用户点击「继续等待」
        U->>B: POST /api/pages/stream (附带 last_seq / Last-Event-Id)
        B-->>U: 从内存任务缓存 (TTL 30min) 补发增量事件，不重复调用模型
    end
```

---

## 3. 分层职责与边界

### 3.1 GitHub Pages 静态前端

| 区域 | 路径 | 职责 |
| --- | --- | --- |
| 教材阅读器 | `docs/index.html`、`docs/xiti*.html`、`docs/zongxiti*.html`、`docs/conclusions.html`、`docs/calculus-exercises-a4.pdf` | 由同一份 LaTeX 源码生成的 10 章、75 节、830 道大题（含 1,271 小问）、93 条补充结论网页与 A4 PDF；支持逐题折叠解析、侧边目录、本地 MathJax 3.2.2 渲染与移动端适配 |
| 侧边悬浮「问AI」 | `docs/study-dock.js`、`docs/study-dock.css`、`docs/kg/local/stage2/chat.html` | 桌面与手机统一从侧边悬浮按钮展开可拖拽侧栏（也可「独立打开」）；支持选中题干或公式生成带原始 LaTeX 与行锚点的引用胶囊、4 种提问模式（循题解答 / 只给提示 / 解释这一步 / 比较两种方法）、多轮历史管理、流式渲染、引用分组折叠、内嵌交互子图、深度复核与回答评价 |
| 知识图谱与真题练习 | `docs/kg/local/stage2/graph.html`、`index.html`、`exam.html` | 交互式知识图谱（486 节点、905 条边、14 条跨章主线，支持选点直接「问这个知识点」与薄弱点高亮）、逐题知识索引（覆盖教材与历年真题）、自主组卷（按章节/难度/考卷蓝图/考频/抽题种子组卷，支持计时、A4 打印与导出 `.tex`） |
| 原卷 PDF 阅读器 | `docs/pdf-view/pdf-view.js` | 拦截问答与索引中的真题原卷引用，通过内嵌 PDF.js 弹窗直接跳至对应物理页码；教材正文与补充结论引用则直达教材 PDF 页码或网页锚点 |
| 我的学习与本机备份 | `docs/account/`、`docs/backup/`、`docs/campus.js` | `docs/account/` 负责个人学习码创建/登录、错题/掌握度/选题篮/练习卷及可选历史对话的客户端加密同步；`docs/backup/` 启用严格 CSP（`connect-src 'none'`），全程零网络请求完成本地 JSON 导出与非破坏性合并导入 |

- **静态安全边界**：前端问答渲染层（`chat-markdown.js`、`chat-references.js`）会拦截模型输出的原始 HTML 标签及未在服务端证据清单中注册的外部链接，仅允许跳转到已核验的教材锚点与原卷页码；`scripts/build_site.py` 仅重新生成教材阅读页与封面资源，不会清空 `documentation/`、`docs/account/`、`docs/backup/`、`docs/kg/` 与 `docs/pdf-view/`。

### 3.2 魔搭托管的后端服务

核心 QA 服务源码位于开发工作区的 `server/qa_agent/`，公网部署通过独立部署仓库打包运行于魔搭创空间（Python 3.12 单 Worker Uvicorn）：

| 模块 | 职责 |
| --- | --- |
| `app.py` / Pages 桥接层 | 提供本地 `/api/chat/{status,stream,answer,verify}` 与公网跨域 `/api/pages/{connect,exchange,signout,stream,answer,verify}`；严格校验 `Origin` 仅放行正式 GitHub Pages 域名，`credentials: 'omit'`，响应附带 `Cache-Control: no-store`、`Referrer-Policy: no-referrer`、`X-Content-Type-Options: nosniff` |
| `engine.py`、`tools.py`、`schema.py` | 实现单轮问答编排（零模型快路径、确定性预取、原生 `tool_calls` 多步循环与 JSON 规划降级）、6 个只读工具参数校验与确定性作用域裁剪 |
| `retrieval.py`、`fulltext_index.py` | 加载版本化 SQLite 全文与向量库（`fulltext.sqlite3`，9,343 个检索块、4096 维 float32 向量）及图谱索引，执行 BM25 + 公式词元 + 语义向量 + 图谱邻域 + 交叉重排混合检索 |
| `evidence.py`、`book_topics.py`、`exam_topics.py`、`exam_address.py`、`paper_scope.py`、`study_routes.py`、`method_checks.py` | 负责题号与相对学年解析、章节/考频确定性统计、A/B/C/D 四槽位证据打包（上限 18,000 字符 / 12 块，成对保护题干与解析）、`[E#]` 引用与 PDF 页码核验 |
| `sessions.py` | 管理短期内存任务重放缓存（TTL 30 分钟，支持 `Last-Event-Id`/`last_seq` 续读）、单会话并发上限、HMAC-SHA256 签名历史回执校验与分支作废 |
| `provider.py`、`_sse.py` | 负责上游模型直连 HTTPS 调用、并发信号量与冷却、取消中断（`Abort`），解析 SSE 流并剥离推理标签，严格校验返回模型名 |
| 学习同步与用量账本层 | 提供 `/api/learn/{new,login,read,save,logout,delete,feedback}` 加密档案存取与回答评价收集；记录匿名游客累计调用、已登录学习账号的跨设备日额度以及服务级并发与防刷保护 |

- **通信与中断语义**：
  - 课堂口令仅在首次「连接」时发往指定 HTTPS 后端，换取绑定浏览器随机标识的 2 小时短期授权（存入 `sessionStorage`）；口令本身不写入 URL、浏览器持久存储或后续每轮问答请求。
  - 前端点击「停止等待」会中止浏览器流读取，但已发出的上游生成可能仍会在后台完成；30 分钟内可通过「继续等待」接回同一条已生成结果而不重新发起模型调用。

### 3.3 检索与知识库

系统检索底库由离线构建脚本编译为只读快照 `fulltext.sqlite3`（Schema `qa-v2-fulltext-v1`）与结构化 JSON 资产：

- **教材语料**：10 章、75 节、830 道大题（含 1,271 小问，共 2,101 条教材题目条目）及 93 条补充结论，完整保留 LaTeX 题干、解析与物理页码映射。
- **知识图谱**：486 个节点（161 个概念、160 个方法、72 个易错点、93 条补充结论）、905 条有向关系边、14 条跨章主线。
- **历年真题**：41 套本校历年期中/期末试卷、844 条真题出现记录，保留试卷名、学年、课程类型（AI / AII）、印刷题号、PDF 物理页码与解析出处。
- **双索引结构**：9,343 个语义切块同时建有词法/公式倒排索引与 4096 维归一化 float32 向量矩阵，确保按题号精准命中、按公式结构召回与按自然语言语义检索互补。

### 3.4 模型接入层

| 角色 | 实际生产模型 | 运行与降级状态（按源码核实） |
| --- | --- | --- |
| 问答生成与工具调用 | `gpt-6.2-sol`（第三方 OpenAI 兼容接口） | 线上唯一学生问答生成模型；开启原生 `tool_calls` 与流式输出，底层严格校验响应 `served_model` 与请求模型一致，**不做静默降级** |
| 文本向量化（Embedding） | `qwen3-embedding:8b`（4096 维） | 线上配置 `CSTCLOUD_API_KEY` 时默认启用；仅当密钥缺失或检索接口异常时自动降级为离线词法+公式+图谱检索（`offline_lexical_formula`） |
| 候选重排（Reranker） | `qwen3-reranker:8b` | 与向量检索同步启用，对最多 30 条粗排候选做交叉编码重排并与初排分数融合；无密钥或异常时自动跳过重排 |

> **说明**：开发、数据校对与离线评测阶段曾使用过 Astra 系列模型，但**不是**线上学生问答所用模型；系统当前未启用未验证的多模型自动容灾降级、额外深度思考模式或高并发批量推理。

---

## 4. 数据持久化与客户端加密边界

系统遵循「**服务端不存聊天正文明文、不存学习记录明文**」原则：

| 存储位置 | 游客（未登录学习账号） | 已登录学习账号 |
| --- | --- | --- |
| **浏览器 `IndexedDB`**（`study-stage2`） | `guest` 命名空间保存错题（`weak:*`）、掌握度（`mastery:*`）、选题篮（`basket`）、已存练习卷（`paper:*`）及本机导入的只读聊天备份 | `profile:<account-hash>` 命名空间保存上述记录，另存可选开启的对话同步开关与同步副本及同步版本号（`_rev` / `dirty` / `base`） |
| **浏览器 `localStorage`** | 随机浏览器标识、侧栏宽度、本地多轮对话（最多 8 个会话、每会话 40 轮）、图谱游走路径 | 同左，本地对话按学习账号哈希隔离前缀 |
| **浏览器 `sessionStorage`** | 2 小时课堂短期授权、当前标签页已评价标记 | 同左，另存仅限当前标签页的 8 小时学习会话凭据及本地加密密钥（关闭标签页或退出即清） |
| **服务端持久化存储** | 限流与游客累计调用计数（按哈希设备标识，不含正文）、哈希化回合头摘要（不含聊天正文）、匿名评价分类与主动备注（保留约 90 天） | 同左，另存 `profiles` 表的**不透明密文快照**（账户键为 `SHA-256(secret)`，保留前一版用于冲突恢复）；服务端无法解密学生学习记录或同步对话 |

**客户端零知识加密流程（`docs/kg/local/stage2/state.js`）**：

1. 首次创建账号时，浏览器用 `crypto.getRandomValues` 本地生成 **32 字节**随机「个人学习码」（URL-safe Base64 编码）。
2. 前 16 字节作为 `secret` 发送给后端用于登录鉴权（后端仅存储 `SHA-256(secret)`）；后 16 字节作为 128 位 `AES-GCM` ，密钥始终留在浏览器本地。
3. 同步前，学习记录 JSON（超过 8 KB 时先经浏览器 `CompressionStream` 做 gzip 压缩）使用该本地密钥与随机 12 字节 IV 加密后上传；多端同时修改同一项时通过乐观锁版本号（`rev`）检测冲突，并交由用户在「我的学习」中逐项选择保留本机或云端版本。
4. 聊天记录同步默认关闭，开启后仅同步已完成问答的纯文本标题与内容（不含草稿、选区、课堂口令与回执），支持单条从云端删除。

---

## 5. 维护者构建、运行与测试指引

### 5.1 仓库公开边界说明

为遵守脱敏与版权/运维隔离要求，本 GitHub 仓库**仅跟踪公开教材与静态站点源码**，不包含私有后端与真题原文件：

- **在本仓库内（可直接复现）**：`main.tex`、`tex/`、`style/`、`docs/`、`documentation/`、`scripts/build_site.py`（及 `home.html`、`page.html`、`stage2_reader_overlay.py`）。
- **不在本仓库内（本地工作区或独立部署仓库维护）**：`server/`（QA Agent 后端源码）、`kg/`（原始真题文本、标注底稿、SQLite 全文向量索引与评测结果）、`studio-origin/`（魔搭创空间容器构建与部署配置）。

### 5.2 前端 PDF 与 GitHub Pages 静态站点构建（本仓库可复现）

**1. 编译 A4 PDF**（Windows + TeX Live，需宋体、黑体、楷体、思源宋体与 Times New Roman）：

```powershell
$env:TEXINPUTS = 'style;style/vendor;'
1..3 | ForEach-Object {
    xelatex -interaction=nonstopmode -halt-on-error main.tex
    if ($LASTEXITCODE -ne 0) { throw 'XeLaTeX 编译失败' }
}
```

**2. 生成并预览静态站点**：

```powershell
python -m pip install pymupdf
python -X utf8 scripts/build_site.py main.pdf
python -m http.server --directory docs 8080
```

在浏览器访问 `http://localhost:8080` 预览。`scripts/build_site.py` 仅更新 `docs/` 下的教材阅读页、封面与 PDF，不会覆盖 `documentation/` 或学习工具页面。

### 5.3 知识库索引、后端本地运行与测试（仅适用于完整本地工作区）

以下环境变量均使用占位符示例，切勿在仓库或命令行历史中提交真实值：

| 环境变量名 | 用途（示例占位符） |
| --- | --- |
| `APINEBULA_API_KEY` | 生成模型接口密钥（`<YOUR_GENERATION_API_KEY>`） |
| `CSTCLOUD_API_KEY` | 向量与重排接口密钥（`<YOUR_RETRIEVAL_API_KEY>`，未配置时降级为离线词法检索） |
| `CHAT_ACCESS_CODE` | 公网课堂问答访问口令（`<YOUR_CLASSROOM_ACCESS_CODE>`，至少 12 位） |
| `QA_DISABLE_RETRIEVAL_MODELS` | 设为 `1` 时强制关闭远端向量与重排模型（离线调试用） |
| `QA_AGENT_NATIVE_TOOLS` | 可选覆盖工具调用模式（默认自动启用原生 `tool_calls`） |
| `QA_AGENT_STATE_DIR` | 指定本地运行时状态与回合头 SQLite 目录 |

**检查或重建全文与向量索引**：

```powershell
python -X utf8 -m server.qa_agent.fulltext_index --status
python -X utf8 -m server.qa_agent.fulltext_index --embed
```

**启动本机问答服务（默认监听 `127.0.0.1:8768`）**：

```powershell
$env:PYTHONUTF8 = '1'
# 不设置上游模型开关时，将以纯本地检索/离线模式运行
python -X utf8 -B -m server.qa_agent.app
```

**运行后端单元与本地集成测试**：

```powershell
python -X utf8 -m pytest server/qa_agent/test_engine_local.py server/qa_agent/test_math_verify.py server/qa_agent/test_retrieval.py server/qa_agent/test_stream_provider.py server/qa_agent/test_study_routes.py server/qa_agent/test_release.py
```
