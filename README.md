# 高等数学习题全解

《高等数学》（第三版，苏永美等著）上下册习题与逐题解析。本仓库对应 A4 一题一解本 v4.0.1，包含第二版序与初版序、10 章、75 节、830 道题和 93 条补充结论。

- [在线习题与解析](https://pmcpm.github.io/calculus-exercise-solutions/)
- [在线浏览 A4 PDF](https://pmcpm.github.io/calculus-exercise-solutions/calculus-exercises-a4.pdf)
- [下载 v4.0.1 PDF](https://github.com/pmcpm/calculus-exercise-solutions/releases/download/v4.0.1/calculus-exercises-a4.pdf)
  
## 更新内容(2026.12.03)
- 基于先前的WORD版进行了LaTeX重构，大幅减少了PDF的大小
- 重新制作了SVG封面，对所有的配图进行了矢量化SVG复刻，和讲义整体主题风格保持一致（我的天哪GPT-6.3 Astra大人！眩晕瘫坐中……）
- 调整了排版，修复部分公式笔误和解析错误
- 新增在线浏览，支持隐藏解析步骤、侧边目录导航栏（由Github托管。我的天哪Gemini 4 Neon大人！感谢哈基米）
- 优化了手机端的在线阅读体验

## 后续计划
- 由于这些题目的解析和排版几乎都是让GPT-6.3 Astra基于先前的WORD版本校对的，因此可能会有一些子代理遗漏、没审核出来的地方，如果有部分**语言表述不符合当前教材的风格，或者解析仍有错误和笔误的地方**，请反馈给我，谢谢！
- 为了解决使用单一的ChatLLM出现的知识点孤立无法串联、与教学计划考试范围脱节、无法形成体系化认知等问题，我打算基于现有项目的TeX构建高数解析的知识图谱，结合我个人的学习经验，使用LLM抽取一些知识点、解题工具、应用场景、拓展结论等。基于构建的图谱实现一些简单的RAG功能，包括但不限于：**题型溯源、课后题型的解答与发散拓展、期末考题组卷等**。（至少我们已经手搓了TeX，建知识库最恶心的文档解析步骤我们可以跳过了，哈哈哈哈哈）
- 补充结论单册和纯习题无解析版目前还没有重构，考虑到已经有在线浏览的功能了，这两个项目或许会暂时搁置

---

## 源码

| 路径 | 内容 |
| --- | --- |
| `main.tex` | 全书入口、章节顺序及页脚版本 |
| `tex/chapters/` | 按章节拆分的题干、答案、解析和补充结论 |
| `tex/frontmatter/` | 封面和序言 |
| `tex/figures/` | 章节用图 |
| `style/` | LaTeX 文档类及相关样式 |
| `docs/` | GitHub Pages 阅读页和 A4 PDF |
| `scripts/build_site.py` | 从同一份 LaTeX 源码生成网页 |

## 构建

在 Windows 上安装 TeX Live（含中文和扩展 LaTeX 宏包），并确保可用宋体、黑体、楷体、思源宋体和 Times New Roman。发行 PDF 使用 XeLaTeX 编译。仓库根目录下执行以下 PowerShell 命令：

```powershell
$env:TEXINPUTS = 'style;style/vendor;'
1..3 | ForEach-Object {
    xelatex -interaction=nonstopmode -halt-on-error main.tex
    if ($LASTEXITCODE -ne 0) { throw 'XeLaTeX 编译失败' }
}
```

更新网页需 Python 3 和 PyMuPDF：

```powershell
python -m pip install pymupdf
python -X utf8 scripts/build_site.py main.pdf
python -m http.server --directory docs 8080
```

在浏览器打开 `http://localhost:8080` 预览。公式由 MathJax 3.2.2 渲染，其运行文件及许可证见 `docs/vendor/mathjax/`。
