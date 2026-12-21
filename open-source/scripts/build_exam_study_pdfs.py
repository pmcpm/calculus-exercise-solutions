"""Local study copies. Originals are read only. Requires XeLaTeX with Fandol and NewCM."""
from pathlib import Path
from hashlib import sha256
import subprocess
import yaml
import pymupdf as fitz

ROOT = Path(__file__).resolve().parents[1]
KG = ROOT / 'kg'
LOCAL = KG / 'local'
OUT = LOCAL / 'study'
TMP = LOCAL / 'tmp' / 'study'
PRE = r"""\documentclass[multi=block,border=0pt]{standalone}
\usepackage[UTF8,scheme=plain,fontset=fandol]{ctex}
\usepackage{amsmath,xcolor,unicode-math}
\setmainfont{NewCM10-Book.otf}
\setmathfont{NewCMMath-Book.otf}
\newenvironment{block}{}{}
\newcommand{\choice}[2]{\noindent\hangindent=21pt\hangafter=1\makebox[21pt][l]{(#1)}#2\par}
\newcommand{\answer}[1]{\hfill （\textcolor{blue}{#1}）}
\begin{document}
"""


def tex_block(qid, v):
    if v['item']=='03':
        return r'\begin{block}\fontsize{10.5bp}{12bp}\selectfont $b_3$\end{block}'
    n = v["item"]
    scale = {"01": (10.5,16.5), "02": (10.5,19), "05": (10,14), "06": (10,14), "07": (10.5,21)}
    sz, line = scale[n]
    out = [r'\begin{block}\begin{minipage}{446bp}',
           rf'\fontsize{{{sz}bp}}{{{line}bp}}\selectfont\setlength{{\parindent}}{{0pt}}',
           r'\setlength{\abovedisplayskip}{6pt}\setlength{\belowdisplayskip}{6pt}',
           r'\setlength{\abovedisplayshortskip}{5pt}\setlength{\belowdisplayshortskip}{5pt}',
           qid.split('-')[-1]+r'.\enspace '+v['prompt']]
    if n in ('02','07'):
        out[2]=out[2].replace('6pt','11pt').replace('5pt','10pt')
    if 'answer' in v:
        out.append(r'\answer{'+v['answer']+r'}\par\vspace{3pt}')
        if v.get('columns')==2:
            out.append(r'\begin{tabular*}{\linewidth}{@{\hspace{13pt}}p{202bp}@{\extracolsep{\fill}}p{202bp}@{}}')
            opts = ['('+c+r')\enspace '+opt for c,opt in zip('ABCD',v['options'])]
            out.append(opts[0]+' & '+opts[1]+r'\\[5pt]'+opts[2]+' & '+opts[3])
            out.append(r'\end{tabular*}\par')
        else:
            for c,opt in zip('ABCD',v['options']):
                out.append(r'\choice{'+c+'}{'+opt+'}')
    out += [r'\par\vspace{5pt}\color{blue}\textbf{解析}\enspace '+v['solution'],
            r'\hfill $\mdlgwhtsquare$\end{minipage}\end{block}']
    return '\n'.join(out)


def build():
    TMP.mkdir(exist_ok=True,parents=True)
    OUT.mkdir(exist_ok=True,parents=True)
    for row in (LOCAL/'checksums.sha256').read_text(encoding='utf8').splitlines():
        expected, path = row.split('  ', 1)
        if path.startswith('pdf/') and sha256((LOCAL/path).read_bytes()).hexdigest() != expected:
            raise ValueError(f'{path}: PDF changed. Recheck edition coordinates before rendering.')
    edits = yaml.safe_load((KG/'curation/editions.yaml').read_text(encoding='utf-8'))
    jobs = [(qid,v) for qid,v in edits.items() if v['status']!='retained']
    (TMP/'blocks.tex').write_text(PRE+'\n'.join(tex_block(*j) for j in jobs)+'\n\\end{document}\n',encoding='utf8')
    r = subprocess.run(['xelatex','-interaction=nonstopmode','-halt-on-error','blocks.tex'],
                       cwd=TMP,capture_output=True)
    if r.returncode:
        raise ValueError(r.stdout.decode('utf8','replace')[-1200:])
    pieces=fitz.open(TMP/'blocks.pdf')
    assert len(pieces)==len(jobs)
    files={}
    for ix,(qid,v) in enumerate(jobs):
        k='_'.join(qid.split('_')[:2])
        if k not in files:
            files[k]=fitz.open(LOCAL/'pdf'/f'{k}.pdf')
        doc=files[k]
        page=doc[v['page']-1]
        rect=fitz.Rect(v['region'])
        page.add_redact_annot(rect,fill=False,cross_out=False)
        page.apply_redactions(images=0,graphics=1,text=0)
        ink=pieces[ix].rect
        if v['item']=='03':
            dest=fitz.Rect(481.4,724.8,481.4+ink.width,724.8+ink.height)
        else:
            scale=min(rect.width/ink.width,rect.height/ink.height)
            if scale < .85:
                raise ValueError((qid,ink,rect))
            top=rect.y0+min(9,(rect.height-ink.height*scale)/2)
            dest=fitz.Rect(rect.x0,top,rect.x0+ink.width*scale,top+ink.height*scale)
        print(v['item'],[round(x,1) for x in ink],[round(x,1) for x in dest])
        page.show_pdf_page(dest,pieces,ix)
    for k,doc in files.items():
        doc.set_metadata({**doc.metadata,'title':doc.metadata['title']+' · 校订练习版'})
        doc.save(OUT/f'{k}.pdf',garbage=4,deflate=True,encryption=fitz.PDF_ENCRYPT_KEEP)
        doc.close()
    pieces.close()


if __name__=='__main__':
    build()

