# 教材问答与知识图谱：公开源码快照

本目录为 2026-12-21 的公开源码与教材数据快照，独立于网站部署产物。正式在线阅读的完整前端资源位于仓库根目录 docs/，前端模板和构建脚本位于本目录 scripts/，当前 Agent、知识图谱检索、会话及后端源码位于 server/。此快照不包含独立的历年考试题干、真题解析、题目向量、试卷 PDF、真实账户或运行数据。

## 目录

| 内容 | 路径 |
| --- | --- |
| 实际线上后端 Agent、检索、数学验证与对话编排 | server/qa_agent/、server/stage3_*.py |
| 云端接入、鉴权、学习账号、用量与配额 | cloud.py、cloud_cst.py、pages_link.py、study.py、usage_*.py、volume.py |
| 在线问答界面的源文件及模板 | kg/local/stage2/ 中 JS、CSS、HTML；scripts/stage2_*；仓库根目录 docs/ 中正式发布的完整静态页面 |
| 教材解析、补充结论、知识图谱及教材题目关联 | kg/corpus_parsed.json、kg/taxonomy.yaml、kg/cross_chapter.yaml、kg/qa_v2_data/、kg/curation/book_topics/、kg/local/stage2/ |
| 源码生成和数据处理 | scripts/；原始 LaTeX 和插图见仓库根目录 tex/ |

## 数据与使用边界

本次公开快照包含 10 章、75 节、830 道大题及其小问、共 2,101 条教材题目记录，93 条补充结论以及 486 个知识图谱节点。混合库的 844 条真题记录已从本次发布的 question inventory 和反向关系索引中排除；真题题干、解析与基于它们构建的混合 SQLite/向量索引不随本目录发布。原始教材中本来收录的习题与编者注仍完整保留。按试卷类别与知识点关系汇总的考频统计另见 kg/public_exam_statistics.json（不包含题号、题干、答案或溯源路径，不能用于直接回答原题）。真实真题功能代码保留，独立部署时须由维护者依法自备其所需题库数据。

现有教材部分可以独立建立检索索引。全文索引是可再生成文件，不提交数据库本体。此快照不会同步个人学习记录、聊天历史、费用明细、密文环境变量、运维日志、部署载荷或实际签名公钥。生产计价和预算从独立管理员配置读取；公开版去除了生产专属初始费率和金额上限。模型和服务端接入方式见 [架构与运行说明](../documentation/architecture-and-operations.md) 及 [知识图谱与 Agent 设计](../documentation/kg-data-and-agent-design.md)。

## 问答质量诊断

口令输入界面提示问答内容用于质量改进。正式服务只对已展示该提示后建立的课程连接保存脱敏问答及工具、检索和模型调用明细，最多保留30天。日志与学习记录及费用流水分离；仅签名管理员可查阅或删除。公开源码默认禁用采集，不包含任何实际问答日志。

## 本地离线验证

在此目录启动独立 Python 虚拟环境，安装依赖（PowerShell）：

    python -m venv .venv
    .\.venv\Scripts\Activate.ps1
    python -m pip install -r requirements.txt
    python -m pip install pymupdf pyyaml pytest
    python -B public_smoke.py

离线测试直接使用教材公开数据、内存索引和无模型的检索路径，不发出模型请求，也不连接正式站点。不需要 API key、真实账号或课程口令。

如需要生成自己的 SQLite 全文索引，可运行：

    python -m server.qa_agent.fulltext_index

向量构建需自行配置 Qwen embedding/rerank 鉴权。完整服务部署需要自行准备课程访问口令、模型接入密钥、独立签名公钥 operator.pub、私有持久化目录和真实预算配置；勿使用官方在线环境。.env.example 只罗列变量名，真实值由部署平台密文或本机环境提供，服务端不会从公共静态资源读取它们。生产适配器仍保留原有架构与接口；该源码公开版并非现有正式服务的完整运行镜像，也不会自动启动正式服务。

前端模板中保留真题查询和组卷接口，用于接入自备题库。公共快照仅验证教材检索，不承诺历史真题测试基准或整站部署测试可以在缺失真题数据时运行。
