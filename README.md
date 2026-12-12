# 高等数学习题全解

《高等数学》（第三版）上下册习题与逐题解析。本仓库发布 A4 一题一解本 v4.0.0，基于二校版，包含 10 章、75 节、830 道题和 93 条补充结论。

- [在线习题与解析](https://pmcpm.github.io/calculus-exercise-solutions/)
- [在线阅读 A4 PDF](https://pmcpm.github.io/calculus-exercise-solutions/pdf.html)
- [下载 v4.0.0 PDF](https://github.com/pmcpm/calculus-exercise-solutions/releases/download/v4.0.0/calculus-exercises-a4.pdf)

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

在 Windows 上安装 TeX Live（含中文和扩展 LaTeX 宏包），并确保可用宋体、黑体、楷体和 Times New Roman。发行 PDF 使用 XeLaTeX 编译。仓库根目录下执行以下 PowerShell 命令。

```powershell
$env:TEXINPUTS = 'style;style/vendor;'
xelatex -interaction=nonstopmode -halt-on-error main.tex
xelatex -interaction=nonstopmode -halt-on-error main.tex
```

更新网页需 Python 3 和 PyMuPDF。

```powershell
python -m pip install pymupdf
python scripts/build_site.py main.pdf
python -m http.server --directory docs 8080
```

在浏览器打开 `http://localhost:8080` 预览。公式由 MathJax 3.2.2 渲染，PDF 翻页使用 PDF.js 4.10.38。两者的运行文件及许可证见 `docs/vendor/`。
