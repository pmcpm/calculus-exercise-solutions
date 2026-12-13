%% gsquanjie-eb.cls — 正式类骨架（P1）：ElegantBook-cn 4.7 底座 + 本项目版式
%% 注意：replica/full 仍用 gsquanjie.cls；本类只用于三本电子书。
\NeedsTeXFormat{LaTeX2e}
\ProvidesClass{gsquanjie-eb}[2026/12/10 v1.0 EB book class]
\newif\ifgsq@nowrap \gsq@nowrapfalse
\newcommand{\gsqnowraptrue}{\gsq@nowraptrue}
\newif\ifgsq@interleaved \gsq@interleavedfalse
\newif\ifgsq@exercises \gsq@exercisesfalse
\newif\ifgsq@suppbook \gsq@suppbookfalse
\newif\ifgsq@bleed \gsq@bleedfalse
\DeclareOption{interleaved}{\gsq@interleavedtrue}
\DeclareOption{exercises}{\gsq@exercisestrue}
\DeclareOption{suppbook}{\gsq@suppbooktrue}
\DeclareOption{bleed}{\gsq@bleedtrue}
\DeclareOption*{\PassOptionsToClass{\CurrentOption}{gsqeb-base}}
\ProcessOptions\relax
\LoadClass[lang=cn,10pt]{gsqeb-base}
\RequirePackage{bookmark}
\bookmarksetup{open,openlevel=0}
\InputIfFileExists{gsq-svg-figures.tex}{}{}

% ---- 版心：侧栏之外左右等距，正文宽度 170 mm ----
\newlength{\gsq@bandw}\newlength{\gsq@bandc}\newlength{\gsq@pagey}
\ifgsq@bleed
  \setlength{\gsq@bandw}{14mm}\setlength{\gsq@pagey}{13mm}
  \geometry{paperwidth=216mm,paperheight=303mm,
    inner=16mm,outer=\dimexpr16mm+\gsq@bandw\relax,top=21mm,bottom=21mm}
\else
  \setlength{\gsq@bandw}{11mm}\setlength{\gsq@pagey}{10mm}
  \geometry{a4paper,inner=14.5mm,outer=\dimexpr14.5mm+\gsq@bandw\relax,top=18mm,bottom=18mm}
\fi
\setlength{\gsq@bandc}{.5\gsq@bandw}
\geometry{headheight=15pt,headsep=2mm,footskip=10mm}

% ---- 字体：macOS 原字体优先；Windows 用 SimSun/SimHei/KaiTi 回退 ----
\IfFontExistsTF{Songti SC}{%
  \setCJKmainfont{Songti SC}[BoldFont=Songti SC Bold]%
  \newfontfamily\gsqsongfont{Songti SC}%
}{%
  \IfFontExistsTF{SimSun}{%
    \setCJKmainfont{SimSun}[BoldFont=SimHei]%
    \newfontfamily\gsqsongfont{SimSun}%
  }{%
    \setCJKmainfont{Noto Serif CJK SC}%
    \newfontfamily\gsqsongfont{Noto Serif CJK SC}%
  }%
}
\IfFontExistsTF{Arial Unicode MS}{%
  \newfontfamily\gsqunicodefont{Arial Unicode MS}%
}{%
  \IfFontExistsTF{Segoe UI Symbol}{%
    \newfontfamily\gsqunicodefont{Segoe UI Symbol}%
  }{%
    \newfontfamily\gsqunicodefont{DejaVuSans.ttf}%
  }%
}
\IfFontExistsTF{Heiti SC}{%
  \setCJKsansfont{Heiti SC}[BoldFont=Heiti SC]%
}{%
  \IfFontExistsTF{SimHei}{%
    \setCJKsansfont{SimHei}%
  }{%
    \setCJKsansfont{Noto Sans CJK SC}%
  }%
}
\IfFontExistsTF{Songti SC}{\setCJKmonofont{Songti SC}}{\setCJKmonofont{SimSun}}
\IfFontExistsTF{Times New Roman}{%
  \setmainfont{Times New Roman}[BoldFont=Times New Roman Bold]%
}{%
  \setmainfont{TeX Gyre Termes}%
}
\IfFontExistsTF{Arial}{%
  \setsansfont{Arial}[BoldFont=Arial Bold]%
}{%
  \setsansfont{TeX Gyre Heros}%
}
\IfFontExistsTF{Kaiti SC Black}{%
  \newCJKfontfamily\gsqsidefont{Kaiti SC Black}%
}{%
  \IfFontExistsTF{Kaiti SC}{%
    \newCJKfontfamily\gsqsidefont{Kaiti SC}%
  }{%
    \IfFontExistsTF{KaiTi}{%
      \newCJKfontfamily\gsqsidefont{KaiTi}%
    }{%
      \newCJKfontfamily\gsqsidefont{SimHei}%
    }%
  }%
}
\IfFontExistsTF{Songti SC Black}{%
  \newCJKfontfamily\gsqtitle{Songti SC Black}%
}{%
  \IfFontExistsTF{Songti SC Bold}{%
    \newCJKfontfamily\gsqtitle{Songti SC Bold}%
  }{%
    \IfFontExistsTF{SimHei}{%
      \newCJKfontfamily\gsqtitle{SimHei}%
    }{%
      \newCJKfontfamily\gsqtitle{SimSun}%
    }%
  }%
}
\IfFontExistsTF{Kaiti SC}{%
  \newCJKfontfamily\gsqchapterfont{Kaiti SC}%
}{%
  \IfFontExistsTF{KaiTi}{%
    \newCJKfontfamily\gsqchapterfont{KaiTi}%
  }{%
    \let\gsqchapterfont\gsqtitle
  }%
}
\newfontfamily\gsqtitlelatin{Times New Roman}[BoldFont=Times New Roman Bold]
\IfFontExistsTF{Source Han Serif CN}{%
  \IfFontExistsTF{Source Han Serif CN Bold}{%
    \newCJKfontfamily\gsqsectionfont{Source Han Serif CN}[BoldFont={Source Han Serif CN Bold}]%
  }{\newCJKfontfamily\gsqsectionfont{Source Han Serif CN}[AutoFakeBold=2.2]}%
}{%
  \IfFontExistsTF{SourceHanSerifCN-Regular.otf}{%
    \newCJKfontfamily\gsqsectionfont{SourceHanSerifCN-Regular.otf}[AutoFakeBold=2.2]%
  }{\let\gsqsectionfont\gsqtitle}%
}
\usepackage{amsmath,amssymb,mathtools}
\usepackage{unicode-math}
\setmathfont{latinmodern-math.otf}
% Use the AMS outlined alphabet for real/rational/integer/natural sets.
\DeclareMathAlphabet{\gsqamsbb}{U}{msb}{m}{n}
\AtBeginDocument{\renewcommand{\mathbb}[1]{\gsqamsbb{#1}}}
\renewcommand{\boldsymbol}[1]{\symbf{#1}}
\setmathrm{Times New Roman}

% ---- 颜色：绿色主色 + 暗红强调 ----
\definecolor{gsqink}{HTML}{1E2B34}
\definecolor{gsqaccent}{HTML}{166970}
\definecolor{gsqaccentdark}{HTML}{104E54}
\definecolor{gsqaccentlight}{HTML}{DCECEB}
\definecolor{gsqwarm}{HTML}{A45B2A}
\definecolor{gsqrule}{HTML}{D4E0E1}
\definecolor{gsqmuted}{HTML}{647480}
\definecolor{gsqblue}{HTML}{166970}
\definecolor{gsqred}{HTML}{166970}
\definecolor{gsqbblue}{HTML}{166970}
\definecolor{gsqorange}{HTML}{A45B2A}
\definecolor{gsqorange2}{HTML}{C45911}
\definecolor{gsqgrayA}{HTML}{BFBFBF}
\definecolor{gsqgrayB}{HTML}{A6A6A6}
\definecolor{gsqgrayC}{HTML}{D9D9D9}
\definecolor{gsqgrayD}{HTML}{7F807F}
\definecolor{gsqpurple}{HTML}{1E2B34}
\definecolor{gsqcurvepurple}{HTML}{704096}
\definecolor{gsqteal}{HTML}{166970}
\definecolor{gsqgreen}{HTML}{166970}
\definecolor{gsqgreen2}{HTML}{166970}
\definecolor{gsqlink}{HTML}{166970}
\renewcommand{\headrule}{}

% ---- 标题：章左、节中；上方稍紧、下方稍松 ----
\titleformat{\chapter}[display]
  {\raggedright\gsqchapterfont}
  {\fontsize{13}{16}\selectfont\color{gsqaccent}\gsqchapterfont 第\,\thechapter\,章}
  {6pt}
  {\fontsize{25}{30}\selectfont\color{gsqink}}
\titlespacing*{\chapter}{0pt}{-8pt}{14pt}
\titleformat{\section}[block]
  {\centering\gsqtitlelatin\gsqsectionfont\bfseries}
  {}{0pt}
  {\fontsize{18.5}{22}\selectfont\color{gsqaccentdark}}
\titlespacing*{\section}{0pt}{8pt}{7pt}
\titleformat{\subsection}[block]
  {\raggedright\gsqtitle}
  {}{0pt}
  {\fontsize{12}{15}\selectfont\color{gsqink}}
\titlespacing*{\subsection}{0pt}{7pt}{4pt}

% ---- 正文与公式间距 ----
\linespread{1.15}
\raggedbottom
\setlength{\parindent}{0pt}
\newif\ifgsq@frontpara\gsq@frontparafalse
\newif\ifgsq@styledbox\gsq@styledboxfalse
\newcommand{\gsqfrontparatrue}{\gsq@frontparatrue}
\newcommand{\gsqfrontparafalse}{\gsq@frontparafalse}
\setlength{\parskip}{3pt plus 1pt minus 0.5pt}
\ifgsq@suppbook
  \setlength{\parskip}{6.5pt plus 2pt minus 1pt}
  \setlength{\jot}{9pt}
\fi
\renewcommand{\arraystretch}{1.25}
\setlength{\tabcolsep}{6pt}
\setlength{\extrarowheight}{2pt}
\setlength{\lineskiplimit}{3pt}
\setlength{\lineskip}{6pt}
\setlength{\jot}{7pt}
\setlength{\abovedisplayskip}{8pt}
\setlength{\belowdisplayskip}{12pt}
\setlength{\abovedisplayshortskip}{2pt}
\setlength{\belowdisplayshortskip}{7pt}
\setlength{\emergencystretch}{5em}
\newcommand{\gsqbodyfont}{\fontsize{10.5}{15}\selectfont}
\AtBeginDocument{\color{gsqink}\gsqbodyfont
  \ifgsq@suppbook\linespread{1.30}\selectfont\fi
  \sloppy}

% ---- 内容宏（样张够用） ----
\newcommand{\gsqblue}[1]{\textcolor{gsqblue}{#1}}
\newcommand{\gsqred}[1]{\textcolor{gsqred}{#1}}
\newcommand{\gsqbblue}[1]{\textcolor{gsqbblue}{#1}}
\newcommand{\gsqorange}[1]{\textcolor{gsqwarm}{#1}}
\newcommand{\gsqgrayA}[1]{\textcolor{gsqgrayA}{#1}}
\newcommand{\gsqgrayB}[1]{\textcolor{gsqgrayB}{#1}}
\newcommand{\gsqgrayC}[1]{\textcolor{gsqgrayC}{#1}}
\newcommand{\gsqgrayD}[1]{\textcolor{gsqgrayD}{#1}}
\newcommand{\gsqpurple}[1]{\textcolor{gsqpurple}{#1}}
\newcommand{\gsqteal}[1]{\textcolor{gsqteal}{#1}}
\newcommand{\gsqgreen}[1]{\textcolor{gsqgreen}{#1}}
\newcommand{\gsqurlb}[2]{\href{#1}{\textcolor{gsqlink}{\underline{#2}}}}
\newcommand{\gsq@suppaux}[2]{\expandafter\xdef\csname gsq@supp@#1\endcsname{#2}}
\newcommand{\gsq@suppnumber}[1]{\ifcsname gsq@supp@#1\endcsname\csname gsq@supp@#1\endcsname\else #1\fi}
\newcommand{\gsq@suppjump}[2]{%
  \ifgsq@exercises #2\else
    \ifcsname gsq@supp@#1\endcsname
      \hyperlink{supp:\gsq@suppnumber{#1}}{\textcolor{gsqaccentdark}{#2}}%
    \else #2\fi
  \fi}
\newcommand{\gsqsuppref}[1]{\gsq@suppjump{#1}{补充结论\,\gsq@suppnumber{#1}}}
\newcommand{\gsqsupprefrange}[2]{\gsqsuppref{#1}--\gsq@suppjump{#2}{\gsq@suppnumber{#2}}}
\newcommand{\dm}[1]{\displaystyle #1}
\newsavebox\gsq@dispbox
\newlength\gsq@imgw
\NewMarkClass{gsq/chapter}
\NewMarkClass{gsq/section}
\newcommand{\gsq@insidemark}{%
  \InsertMark{gsq/chapter}{\gsq@vchapter}%
  \InsertMark{gsq/section}{\gsq@vsection}}
\newcommand{\gsq@markcontent}{\vadjust pre{\gsq@insidemark}}
\newcommand{\gsqclearwrap}{\ifcsname WFclear\endcsname\WFclear\fi}
\newif\ifgsq@insidepair
\newcommand{\gsqneedspace}[1]{\par\ifgsq@insidepair\else\Needspace{#1}\fi}
% Keep semantic groups in the source but let TeX paginate their paragraphs.
\NewDocumentEnvironment{gsqpairstart}{}{%
  \par\gsqclearwrap
}{\par}
\newenvironment{gsqkeep}{%
  \par\gsqclearwrap
}{\par}
% 只给补充结论内的图像加细框，图号留在框外。
\newif\ifgsq@inconclusion
\newcommand{\gsq@graphic}[2]{%
  \ifgsq@inconclusion
    \begingroup
    \setlength{\fboxrule}{.42bp}\setlength{\fboxsep}{0pt}%
    \adjustbox{max width=\linewidth}{%
      \fcolorbox{gsqaccent!75}{white}{\includegraphics[#1]{#2}}}%
    \endgroup
  \else
    \includegraphics[#1]{#2}%
  \fi}
\NewDocumentCommand{\gsqinclude}{O{} m}{%
  \ifcsname gsq@svglabel@#2\endcsname
    \shortstack[c]{\gsq@graphic{#1}{#2}\\[2pt]%
      {\gsqtitlelatin\fontsize{9}{11}\selectfont\color{gsqaccentdark}\csname gsq@svglabel@#2\endcsname}}%
  \else
    \gsq@graphic{#1}{#2}%
  \fi}
\newcommand{\gsqfig}[2][\linewidth]{%
  \par\gsqclearwrap\addvspace{4pt}%
  \setlength{\gsq@imgw}{#1}%
  \setlength{\gsq@imgw}{1.15\gsq@imgw}%
  \ifdim\gsq@imgw>.82\linewidth \setlength{\gsq@imgw}{.82\linewidth}\fi
  \noindent\gsq@markcontent\makebox[\linewidth][c]{%
    \gsqinclude[width=\gsq@imgw,height=.30\textheight,keepaspectratio]{#2}}%
  \par\addvspace{5pt}}
\NewDocumentCommand{\gsqbigfig}{ O{.95\linewidth} m }{%
  \par\gsqclearwrap\addvspace{4pt}%
  \noindent\gsq@markcontent\makebox[\linewidth][c]{%
    \gsqinclude[width=#1,height=.40\textheight,keepaspectratio]{#2}}%
  \par\addvspace{5pt}}
\NewDocumentCommand{\gsqbigfigtrim}{ O{.95\linewidth} m m }{%
  \par\gsqclearwrap\addvspace{4pt}%
  \noindent\gsq@markcontent\makebox[\linewidth][c]{%
    \gsqinclude[trim={#3},clip,width=#1,height=.40\textheight,keepaspectratio]{#2}}%
  \par\addvspace{5pt}}
\newcommand{\gsqfigpair}[4]{%
  \par\gsqclearwrap\addvspace{4pt}%
  \noindent\gsq@markcontent\makebox[\linewidth][c]{%
    \begin{tabular}{@{}c@{\hspace{.06\linewidth}}c@{}}
      \gsqinclude[width=.40\linewidth,height=.22\textheight,keepaspectratio]{#2}&
      \gsqinclude[width=.40\linewidth,height=.22\textheight,keepaspectratio]{#4}%
      \ifblank{#1#3}{}{\\[2pt]#1&#3}
    \end{tabular}}%
  \par\addvspace{5pt}}
\newcommand{\gsqwrap}[2][0.38\textwidth]{%
  \ifgsq@nowrap \gsqfig[#1]{#2}\else
  \setlength{\gsq@imgw}{#1}%
  \setlength{\gsq@imgw}{1.12\gsq@imgw}%
  \ifdim\gsq@imgw>.33\linewidth \setlength{\gsq@imgw}{.33\linewidth}\fi
  \par\gsqclearwrap
  \begin{wrapfigure}{R}{\gsq@imgw}\centering
    \gsqinclude[width=\gsq@imgw,height=.27\textheight,keepaspectratio]{#2}%
  \end{wrapfigure}\fi}
\newcommand{\gsq@editorindent}{\ifdefined\ccwd\dimexpr2\ccwd\relax\else2em\fi}
\newcommand{\gsq@editorparagraphshape}{\rightskip=0pt plus .14\linewidth\relax
  \parfillskip=0pt plus 1fil\relax}
\newcommand{\gsqeditor}[1]{%
  \par\addvspace{6pt}\noindent{\color{gsqaccent}\rule{2.5pt}{1.1em}}\hspace{0.5em}%
  {\gsqtitle\bfseries\color{gsqaccentdark}编者注}\par\nobreak\addvspace{2pt}%
  \begingroup\gsqfrontparatrue\gsq@editorparagraphshape\setlength{\parindent}{\gsq@editorindent}\setlength{\parskip}{2pt}#1\par\endgroup\addvspace{6pt}}
\newcommand{\gsqpart}[1]{%
  \par\addvspace{8pt}\noindent{\color{gsqrule}\leaders\hrule height .5pt\hfill}%
  \hspace{.8em}{\gsqtitlelatin\bfseries\fontsize{12}{15}\selectfont\color{gsqaccent}(#1)}\hspace{.8em}%
  {\color{gsqrule}\leaders\hrule height .5pt\hfill}\par\addvspace{5pt}}
\newcommand{\gsqprob}[2]{\par\noindent\gsq@markcontent\makebox[21bp][l]{\gsqblue{\bfseries #1.}}#2\par}
\newlength{\gsqsubindent}
\setlength{\gsqsubindent}{21bp}
\newcommand{\gsqsub}[2]{%
  \par\begingroup
  \hangindent=\gsqsubindent\hangafter=1\relax
  \noindent\gsq@markcontent\makebox[\gsqsubindent][l]{#1}#2\par
  \endgroup}
\newenvironment{gsqsubflow}{%
  \begin{list}{}{%
    \setlength{\leftmargin}{\gsqsubindent}%
    \setlength{\rightmargin}{0pt}%
    \setlength{\labelwidth}{0pt}%
    \setlength{\labelsep}{0pt}%
    \setlength{\topsep}{0pt}%
    \setlength{\partopsep}{0pt}%
    \setlength{\parsep}{\parskip}%
    \setlength{\itemsep}{0pt}%
    \setlength{\itemindent}{0pt}%
    \setlength{\listparindent}{0pt}}%
  \item[]\relax
}{\end{list}}
\DeclareRobustCommand{\gsqstop}{%
  \ifhmode\unskip\nobreak\hbox{.}\spacefactor=3000\relax\else.\fi}
\pdfstringdefDisableCommands{\def\gsqstop{.}}
\newcommand{\gsqsubmath}[1]{%
  \adjustbox{max width=\dimexpr\linewidth-\gsqsubindent\relax}{$\displaystyle #1$}}
\newcommand{\gsqparan}[1]{\par\noindent\gsq@markcontent #1\par}
\newcommand{\gsqparay}[1]{\par\ifgsq@frontpara\indent\else\noindent\fi\gsq@markcontent #1\par}
\newcommand{\gsqindentpara}[1]{\par\begingroup\gsq@editorparagraphshape\setlength{\parindent}{\gsq@editorindent}\indent\gsq@markcontent #1\par\endgroup}
\newcommand{\gsqpara}{\@ifstar\gsqparan\gsqparay}
\newcommand{\gsqdisp}[1]{%
  \gsqclearwrap\par
  \ifgsq@suppbook\addvspace{6pt}\fi
  \ifgsq@styledbox\addvspace{2pt}\fi
  \noindent\gsq@markcontent
  \sbox\gsq@dispbox{$\displaystyle #1$}%
  \ifdim\wd\gsq@dispbox>\linewidth
    \resizebox{\linewidth}{!}{\usebox\gsq@dispbox}\par
  \else
    \makebox[\linewidth][c]{\usebox\gsq@dispbox}\par
  \fi
  \ifgsq@suppbook\addvspace{4pt}\fi
  \ifgsq@styledbox\addvspace{2pt}\fi}
% 小问的续行公式与首行文字左缘对齐。
\newcommand{\gsqsubcontinuation}[1]{%
  \par\noindent\gsq@markcontent\hspace*{\gsqsubindent}\gsqsubmath{#1}\par}
\newcommand{\gsqleftdisp}[1]{%
  \gsqclearwrap\par\noindent\gsq@markcontent
  \adjustbox{max width=\linewidth}{$\displaystyle #1$}\par}
\newcommand{\gsq@pill}[4]{%
  \tcbox[on line,box align=base,boxsep=0pt,arc=1mm,
    left=1.55mm,right=1.55mm,top=.40mm,bottom=.40mm,#1,
    colback=#2,coltext=#3]{\gsqtitle\bfseries #4}}
\newcommand{\gsq@problemnumber}[1]{%
  \IfInteger{#1}{\ifnum#1<10 0\fi#1}{#1}}
\newcommand{\gsq@numberpill}[1]{%
  \gsq@pill{boxrule=0pt}{gsqaccent}{white}{\gsq@problemnumber{#1}}}
\renewcommand{\gsqprob}[2]{\gsqquestion{#1}{#2}}
\newcommand{\gsqquestion}[2]{%
  \par\addvspace{5pt}\noindent\gsq@markcontent\gsq@numberpill{#1}\hspace{.55em}#2\par}
\newcommand{\gsqexamquestion}[1]{%
  \par\addvspace{5pt}\noindent\gsq@markcontent\gsq@numberpill{#1}\par\nobreak}
\newcommand{\gsq@solutionpill}{\gsq@pill{boxrule=0pt}{gsqaccent!12}{gsqaccentdark}{解析}}
\newcommand{\gsqsolutionmark}{%
  \par\addvspace{3pt}\noindent\gsq@markcontent\gsq@solutionpill\par\nobreak\addvspace{1pt}}
\newcommand{\gsqsolutionmarknote}[1]{%
  \par\addvspace{3pt}\noindent\gsq@markcontent\gsq@solutionpill\hspace{.55em}#1\par\nobreak\addvspace{1pt}}
\newsavebox{\gsq@solutionleadbox}
\NewDocumentCommand{\gsqsolutionlead}{+m +m}{%
  \par\addvspace{3pt}%
  \sbox{\gsq@solutionleadbox}{\gsq@solutionpill\hspace{.55em}#1}%
  \ifdim\wd\gsq@solutionleadbox>\linewidth
    \noindent\gsq@markcontent\gsq@solutionpill\par\nobreak
    \noindent\gsq@markcontent #1%
  \else
    \noindent\gsq@markcontent\usebox{\gsq@solutionleadbox}%
  \fi
  \ifblank{#2}{}{\space#2}\par\nobreak\addvspace{1pt}}

% Anchor the first formula next to its marker; very wide formulas start on a new line.
\newsavebox{\gsq@leadmarker}
\newsavebox{\gsq@leadformula}
\newlength{\gsq@leadwidth}
\IfFontExistsTF{Segoe UI Symbol}{\newfontfamily\gsqcirclefont{Segoe UI Symbol}}{\newfontfamily\gsqcirclefont{SimSun}}
\DeclareRobustCommand{\gsqrefnumcircle}[1]{\mbox{\gsqcirclefont\char\numexpr"245F+#1\relax}}
\DeclareRobustCommand{\gsqangle}[1]{\overparen{#1}}
\newcommand{\gsq@displaywithmarker}[2]{%
  \gsqclearwrap\par\begingroup
  \sbox{\gsq@leadmarker}{#1}%
  \sbox{\gsq@leadformula}{$\displaystyle #2$}%
  \setlength{\gsq@leadwidth}{\dimexpr\linewidth-\wd\gsq@leadmarker\relax}%
  \noindent\gsq@markcontent
  \ifdim\wd\gsq@leadformula>\gsq@leadwidth
    \ifdim .90\wd\gsq@leadformula>\gsq@leadwidth
      \typeout{GSQ wide leading formula near line \the\inputlineno}%
      \usebox{\gsq@leadmarker}\par\nobreak\noindent\gsq@markcontent
      \ifdim\wd\gsq@leadformula>\linewidth
        \resizebox{\linewidth}{!}{\usebox{\gsq@leadformula}}%
      \else\usebox{\gsq@leadformula}\fi
    \else
      \usebox{\gsq@leadmarker}\resizebox{\gsq@leadwidth}{!}{\usebox{\gsq@leadformula}}%
    \fi
  \else
    \usebox{\gsq@leadmarker}\usebox{\gsq@leadformula}%
  \fi
  \par\endgroup}
\newcommand{\gsqsolutiondisp}[1]{%
  \par\addvspace{3pt}%
  \gsq@displaywithmarker{\gsq@solutionpill\hspace{.55em}}{#1}%
  \nobreak\addvspace{1pt}}
\newcommand{\gsqsubdisp}[2]{%
  \gsq@displaywithmarker{\makebox[\gsqsubindent][l]{#1}}{#2}}
\newcommand{\gsqsolutionhead}{%
  \par\addvspace{10pt}\noindent{\gsqtitle\bfseries\color{gsqaccent}解析}\par\addvspace{4pt}}
\def\gsq@lastnum#1-#2\@nil{#2}
\newcommand{\gsqsection}[3]{%
  \par\gsqclearwrap\gsqneedspace{7\baselineskip}%
  \addvspace{10pt}\refstepcounter{section}%
  \IfSubStr{#2}{-}{%
    \StrBefore{#2}{-}[\gsq@seca]%
    \StrBehind{#2}{-}[\gsq@secb]%
    \def\gsq@sectionlabel{习题#2}%
    \def\gsq@vsection{\gsqbanddot\\[8pt]\gsqbandsection{#2}}%
    \def\gsq@sectiontitle{习题\ #2}%
  }{%
    \def\gsq@sectionlabel{总习题#2}%
    \def\gsq@vsection{\gsqbanddot\\[8pt]总\\[7pt]习\\[7pt]题\\[7pt]#2}%
    \def\gsq@sectiontitle{总习题\ #2}%
  }%
  \section*{\gsq@sectiontitle}%
  \addcontentsline{toc}{section}{\gsq@sectiontitle}%
  \hypertarget{sec:\thesection}{}%
  \markboth{#3}{\gsq@sectionlabel}%
  \par\nobreak\vspace{1pt}%
  \noindent\gsq@markcontent\hfil{\color{gsqaccent}\rule{18mm}{1pt}}\hfil\par\nobreak\vspace{3pt}}

\newlength\gsq@wA \newlength\gsq@wB \newlength\gsq@wC \newlength\gsq@wD
\newlength\gsq@wL \newlength\gsq@wR
\newlength\gsq@gap \setlength{\gsq@gap}{8mm}
\newcommand{\gsq@choicefour}{%
  \noindent\begin{tabular}{@{}>{\raggedright\arraybackslash}p{\gsq@wA}@{}>{\raggedright\arraybackslash}p{\gsq@wB}@{}>{\raggedright\arraybackslash}p{\gsq@wC}@{}>{\raggedright\arraybackslash}p{\gsq@wD}@{}}
  (A)\ \gsq@cA & (B)\ \gsq@cB & (C)\ \gsq@cC & (D)\ \gsq@cD
  \end{tabular}\par}
\newcommand{\gsq@choicetwo}{%
  \noindent\begin{tabular}{@{}>{\raggedright\arraybackslash}p{\gsq@wL}@{}>{\raggedright\arraybackslash}p{\gsq@wR}@{}}
  (A)\ \gsq@cA & (B)\ \gsq@cB \\[1pt]
  (C)\ \gsq@cC & (D)\ \gsq@cD
  \end{tabular}\par}
\newcommand{\gsq@choicefourline}{%
  \noindent (A)\ \gsq@cA\par
  \noindent (B)\ \gsq@cB\par
  \noindent (C)\ \gsq@cC\par
  \noindent (D)\ \gsq@cD\par}
\newcommand{\gsqchoices}[4]{%
  \par\addvspace{2pt}%
  \def\gsq@cA{#1}\def\gsq@cB{#2}\def\gsq@cC{#3}\def\gsq@cD{#4}%
  \settowidth{\gsq@wA}{(A)\ #1}\settowidth{\gsq@wB}{(B)\ #2}%
  \settowidth{\gsq@wC}{(C)\ #3}\settowidth{\gsq@wD}{(D)\ #4}%
  \setlength{\gsq@wL}{\gsq@wA}\ifdim\gsq@wC>\gsq@wL\setlength{\gsq@wL}{\gsq@wC}\fi
  \setlength{\gsq@wR}{\gsq@wB}\ifdim\gsq@wD>\gsq@wR\setlength{\gsq@wR}{\gsq@wD}\fi
  \addtolength{\gsq@wL}{\gsq@gap}\addtolength{\gsq@wR}{2pt}%
  \setlength{\gsq@wA}{\dimexpr\gsq@wA+\gsq@gap\relax}%
  \setlength{\gsq@wB}{\dimexpr\gsq@wB+\gsq@gap\relax}%
  \setlength{\gsq@wC}{\dimexpr\gsq@wC+\gsq@gap\relax}%
  \setlength{\gsq@wD}{\dimexpr\gsq@wD+2pt\relax}%
  \ifdim\dimexpr\gsq@wA+\gsq@wB+\gsq@wC+\gsq@wD\relax<\linewidth
    \gsq@choicefour
  \else
    \ifdim\dimexpr\gsq@wL+\gsq@wR\relax<\linewidth
      \gsq@choicetwo
    \else
      \gsq@choicefourline
    \fi
  \fi
  \addvspace{1bp}}
\newcommand{\gsqcenter}[1]{%
  \par\gsqclearwrap
  \ifgsq@interleaved\addvspace{6pt}\fi
  {\centering\noindent\gsq@markcontent #1\par}%
  \ifgsq@interleaved\addvspace{6pt}\fi}

\renewcommand{\thesection}{\arabic{section}}
\setcounter{secnumdepth}{0}
\usepackage{wrapfig}
\usepackage{needspace}
\usepackage{extarrows}
\usepackage{multicol}
\usepackage{array}
\usepackage{adjustbox}
\usepackage{xstring}
\usepackage{etoolbox}
\usepackage{fancyhdr}
\usepackage{tikz,eso-pic}
\input{gsq-tables.tex}
\gdef\gsq@sectionlabel{函数与极限}
\newcommand{\BookRelease}[2][]{\gdef\gsq@release{#2}\gdef\gsq@releaseshort{#1}}
\newcommand{\BookReader}[1]{\gdef\gsq@reader{#1}}
\gdef\gsq@reader{}
\newcommand{\BookVersion}[1]{\gdef\gsq@version{#1}}
\gdef\gsq@release{}\gdef\gsq@releaseshort{}
\gdef\gsq@version{}

% ---- 外侧竖带：整段正文高、浅绿底、深绿字 ----
% ---- 外侧竖带：整页、贴边、逐字直立 ----
\newcommand{\gsqtitlepage}[4]{%
  \clearpage
  \begingroup
  \def\ps@empty{\def\@oddhead{}\def\@evenhead{}\def\@oddfoot{}\def\@evenfoot{}}%
  \thispagestyle{empty}%
  \begin{tikzpicture}[remember picture,overlay]
    \fill[gsqaccent!8] (current page.north west) rectangle (current page.south east);
    \fill[gsqaccent] (current page.north west) rectangle ([xshift=8mm]current page.south west);
    \fill[gsqaccent!55] ([xshift=8mm]current page.north west) rectangle ([xshift=9.2mm]current page.south west);
    \node[anchor=west,text=white,rotate=90,font=\gsqsidefont\fontsize{12}{16}\selectfont]
      at ([xshift=4mm]current page.west) {高等数学习题全解};
  \end{tikzpicture}%
  \vspace*{38mm}
  {\color{gsqink}\gsqchapterfont\fontsize{34}{42}\selectfont 高等数学习题全解\par}
  \vspace{4mm}
  {\color{gsqaccentdark}\gsqtitle\fontsize{19}{24}\selectfont #2\par}
  \vfill
  {\color{gsqink}\gsqtitle\fontsize{13}{18}\selectfont 王嘉泽\quad 郭文轩\par}
  \vspace{3mm}
  {\color{gsqmuted}\sffamily\fontsize{9}{12}\selectfont 配套\quad 苏永美《高等数学》第三版\par}
  \vspace{16mm}
  {\color{gsqmuted}\sffamily\fontsize{10}{13}\selectfont #4\par}
  \vspace*{8mm}
  \clearpage
  \endgroup
  \pagenumbering{arabic}%
}
\newcommand{\gsqheavy}{\gsqtitle\bfseries}
\newcommand{\gsqurl}[2]{\href{#1}{#2}}
\newcommand{\gsqifreplica}[2]{#2}
\newcommand{\gsqfrontmatter}{}
\newcommand{\gsqfrontheader}{}
\newcommand{\gsqcoverpage}[1]{}
\newcommand{\gsqsuppindex}{\listofconclusions}
\newif\ifgsq@coverpage
\newcommand{\gsqcoverimage}[1]{%
  \clearpage
  \begingroup\gsq@coverpagetrue
  \def\ps@empty{\def\@oddhead{}\def\@evenhead{}\def\@oddfoot{}\def\@evenfoot{}}%
  \thispagestyle{empty}%
  \noindent\begin{tikzpicture}[remember picture,overlay]
    \node[inner sep=0pt] at (current page.center) {\includegraphics[width=\paperwidth,height=\paperheight]{#1}};
  \end{tikzpicture}%
  \null
  \clearpage
  \null\thispagestyle{empty}\clearpage
  \endgroup
}
\ExplSyntaxOn
\DeclareRobustCommand{\gsqbandchapter}[2]{%
  第\\[7pt]#1\\[7pt]章\\[8pt]\gsqbanddot
  \tl_map_inline:nn {#2}{\\[7pt]##1}}
\ExplSyntaxOff
\newcommand{\gsqchapterlabel}[1]{\gdef\gsq@vchapter{#1}}
\newcommand{\gsqsetsectionlabel}[1]{\gdef\gsq@vsection{#1}\gsq@insidemark}
\DeclareRobustCommand{\gsqbanddot}{\raisebox{.20ex}{\tikz\fill (0,0) circle[radius=1.55bp];}}
\DeclareRobustCommand{\gsqbandsection}[1]{%
  \adjustbox{max width=\dimexpr\gsq@bandw-1.6mm\relax}{%
    \gsqtitlelatin\bfseries\fontsize{13}{15}\selectfont #1}}
\gdef\gsq@vchapter{第\\[7pt]一\\[7pt]章\\[8pt]\gsqbanddot\\[8pt]函\\[7pt]数\\[7pt]与\\[7pt]极\\[7pt]限}
\gdef\gsq@vsection{\gsqbanddot\\[8pt]习\\[7pt]题\\[7pt]一}
\newcommand{\gsqvstack}[1]{\begin{tabular}[t]{@{}c@{}}#1\end{tabular}}
\newcommand{\gsq@sidecontent}{%
  \protected@edef\gsq@printchapter{\FirstMark{gsq/chapter}}%
  \ifx\gsq@printchapter\@empty
    {\gsqsidefont\fontsize{13}{22}\selectfont
      \begin{tabular}[t]{@{}c@{}}\FirstMark{gsq/section}\end{tabular}}%
  \else
    {\gsqsidefont\fontsize{13}{22}\selectfont
      \begin{tabular}[t]{@{}c@{}}\gsq@printchapter\\[8pt]\FirstMark{gsq/section}\end{tabular}}%
  \fi
}
\newcommand{\gsq@placeband}[2]{%
  \put(#1,0){\color{gsqaccent}\rule{\gsq@bandw}{\paperheight}}%
  \put(#2,.5\paperheight){\makebox(0,0){\color{white}\gsq@sidecontent}}%
  \put(#2,\gsq@pagey){\makebox(0,0){%
    \color{white}\sffamily\bfseries\fontsize{10}{12}\selectfont\thepage}}}
\AddToShipoutPictureBG{%
  \ifgsq@coverpage\else
    \AtPageLowerLeft{%
      \ifodd\value{page}
        \gsq@placeband{\dimexpr\paperwidth-\gsq@bandw\relax}{\dimexpr\paperwidth-\gsq@bandc\relax}%
      \else
        \gsq@placeband{0pt}{\gsq@bandc}%
      \fi}%
  \fi}
\newcommand{\gsq@cropmarks}{%
  \begin{tikzpicture}[remember picture,overlay]
    \draw[black,line width=.25pt]
      (current page.north west)++(3mm,0)--++(-2mm,0)
      (current page.north west)++(0,-300mm)--++(0,-2mm)
      (current page.north east)++(-3mm,0)--++(2mm,0)
      (current page.north east)++(0,-300mm)--++(0,-2mm)
      (current page.south west)++(3mm,0)--++(-2mm,0)
      (current page.south west)++(0,3mm)--++(0,2mm)
      (current page.south east)++(-3mm,0)--++(2mm,0)
      (current page.south east)++(0,3mm)--++(0,2mm);
  \end{tikzpicture}%
}
\ifgsq@bleed
  \AddToHook{shipout/foreground}{\gsq@cropmarks}
\fi
\fancypagestyle{gsqbody}{%
  \fancyhf{}%
  \fancyfoot[L]{\scriptsize\color{gsqmuted}%
    Release: \href{\gsq@release}{\textcolor{gsqaccent}{\texttt{\gsq@releaseshort}}}%
    \ifx\gsq@reader\@empty\else
      \qquad 在线浏览: \href{\gsq@reader}{\textcolor{gsqaccent}{\texttt{\gsq@reader}}}%
    \fi}%
  \fancyfoot[R]{\scriptsize\color{gsqmuted}\gsq@version}%
  \renewcommand{\headrule}{}%
  \renewcommand{\headrulewidth}{0pt}%
  \renewcommand{\footrulewidth}{0pt}%
}
\let\ps@plain\ps@gsqbody
\let\ps@empty\ps@gsqbody
\AtBeginDocument{\pagestyle{gsqbody}}

% ---- 补充结论：无框、自动编号、可点目录 ----
\providecommand{\gsqendsupp}{}
\newcounter{gsqsupp}
\newcommand{\gsq@registerconclusion}[2]{%
  \refstepcounter{gsqsupp}%
  \hypertarget{supp:\thegsqsupp}{}%
  \gsq@suppaux{#1}{\thegsqsupp}%
  \immediate\write\@auxout{\string\gsq@suppaux{#1}{\thegsqsupp}}%
  \addcontentsline{loc}{section}{补充结论\,\thegsqsupp：\protect#2}}
\newcommand{\gsqsupp}[2][0]{%
  \par\gsqneedspace{4\baselineskip}%
  \gsq@registerconclusion{#1}{#2}%
  \noindent{\gsqtitle\bfseries\color{gsqaccentdark}\gsq@backtoloc{补充结论\,\thegsqsupp：#2}}%
  \par\nobreak\addvspace{3pt}}
\newcounter{gsqsuppadd}
\newcommand{\gsqsuppadd}[1]{%
  \par\addvspace{8pt}\ifgsq@suppbook\gsqneedspace{5\baselineskip}\fi\refstepcounter{gsqsuppadd}%
  \phantomsection\hypertarget{suppadd:\thegsqsuppadd}{}%
  \noindent{\gsqtitle\bfseries\color{gsqred}增补 A\thegsqsuppadd：}\textcolor{gsqred}{#1}\par
  \addcontentsline{loc}{section}{增补 A\thegsqsuppadd：\protect#1}%
  \gdef\gsq@vsection{$\cdot$\\[10.5pt]增\\[7pt]补\\[7pt]A\\[7pt]\thegsqsuppadd}%
  \addvspace{3pt}%
}
% 只有已经排出全书补充结论目录时，标题才生成返回目录的链接。
\newcommand{\gsq@backtoloc}[1]{\ifcsname gsq@hasloc\endcsname\hyperlink{loc}{#1}\else#1\fi}
\newcommand{\listofconclusions}{%
  \gdef\gsq@hasloc{1}%
  \gdef\gsq@vchapter{}\gdef\gsq@vsection{补\\[7pt]充\\[7pt]结\\[7pt]论}%
  \chapter*{补充结论}%
  \gsq@insidemark
  \phantomsection\hypertarget{loc}{}%
  \addcontentsline{toc}{chapter}{补充结论}%
  \gsqcontentscolumns{loc}{\small\setlength{\parskip}{2.5pt}\linespread{1.12}\selectfont}%
  \clearpage}

% ---- 小题网格：4 列数学短题 / 2 列文字题 ----
\newcommand{\gsqcell}[2]{\ifblank{#1}{}{(#1)\ #2}}
\newcommand{\gsqcellthree}[2]{\adjustbox{max width=.30\linewidth}{\gsqcell{#1}{#2}}}
\newlength\gsq@threeW
\newcommand{\gsqgridthree}[6]{%
  \settowidth{\gsq@threeW}{\gsqcell{#1}{#2}\hspace{2.2em}\gsqcell{#3}{#4}\hspace{2.2em}\gsqcell{#5}{#6}}%
  \ifdim\gsq@threeW>\linewidth
    \gsqgridtwo{#1}{#2}{#3}{#4}\gsqgridone{#5}{#6}%
  \else
    \par\addvspace{2pt}\noindent
    \begin{adjustbox}{max width=\linewidth}
    \begin{tabular}{@{}l@{\hspace{2.2em}}l@{\hspace{2.2em}}l@{}}
      \gsqcell{#1}{#2} & \gsqcell{#3}{#4} & \gsqcell{#5}{#6}
    \end{tabular}
    \end{adjustbox}\par\addvspace{1pt}%
  \fi}
\newlength{\gsq@fourW}
\newcommand{\gsqgridfour}[8]{%
  \settowidth{\gsq@fourW}{\gsqcell{#1}{#2}\hspace{1.4em}\gsqcell{#3}{#4}%
    \hspace{1.4em}\gsqcell{#5}{#6}\hspace{1.4em}\gsqcell{#7}{#8}}%
  \ifdim\gsq@fourW>\linewidth
    \gsqgridtwo{#1}{#2}{#3}{#4}\gsqgridtwo{#5}{#6}{#7}{#8}%
  \else
    \par\addvspace{2pt}\noindent
    \begin{tabular}[t]{@{}l@{\hspace{1.4em}}l@{\hspace{1.4em}}l@{\hspace{1.4em}}l@{}}
      \gsqcell{#1}{#2} & \gsqcell{#3}{#4} & \gsqcell{#5}{#6} & \gsqcell{#7}{#8}
    \end{tabular}\par\addvspace{1pt}%
  \fi}
% 两行四列共用同一张表：列宽固定，上下行自动对齐
\newcommand{\gsqgridrowfour}[8]{\gsqcell{#1}{#2} & \gsqcell{#3}{#4} & \gsqcell{#5}{#6} & \gsqcell{#7}{#8}}
% 兼容旧写法；新代码建议用 \gsqgridrowfour
\let\gsqgridrow\gsqgridrowfour
\newcommand{\gsqgridfourpair}[2]{%
  \par\addvspace{2pt}\noindent
  \begin{adjustbox}{max width=\linewidth}
  \begin{tabular}{@{}l@{\hspace{1.4em}}l@{\hspace{1.4em}}l@{\hspace{1.4em}}l@{}}
    #1 \\[2pt]
    #2
  \end{tabular}
  \end{adjustbox}\par\addvspace{1pt}}
% 两行三列共用同一张表：列宽固定，上下行自动对齐
\newcommand{\gsqgridrowthree}[6]{\gsqcell{#1}{#2} & \gsqcell{#3}{#4} & \gsqcell{#5}{#6}}
\newcommand{\gsqgridthreepair}[2]{%
  \par\addvspace{2pt}\noindent
  \begin{adjustbox}{max width=\linewidth}
  \begin{tabular}{@{}l@{\hspace{2.2em}}l@{\hspace{2.2em}}l@{}}
    #1 \\[2pt]
    #2
  \end{tabular}
  \end{adjustbox}\par\addvspace{1pt}}
\newcommand{\gsqgridone}[2]{%
  \ifblank{#1}{}{\par\addvspace{2pt}\gsqsub{(#1)}{#2}\addvspace{1pt}}}
\newlength{\gsq@leftcellw}
\newlength{\gsq@rightcellw}
\newcommand{\gsqgridtwo}[4]{%
  \settowidth{\gsq@leftcellw}{\gsqcell{#1}{#2}}%
  \settowidth{\gsq@rightcellw}{\gsqcell{#3}{#4}}%
  \ifboolexpr{test {\ifdimcomp{\gsq@leftcellw}{>}{.47\linewidth}} or
               test {\ifdimcomp{\gsq@rightcellw}{>}{.47\linewidth}}}{%
    \gsqgridone{#1}{#2}\gsqgridone{#3}{#4}%
  }{%
    \par\addvspace{2pt}\noindent
    \begin{tabular}[t]{@{}p{.47\linewidth}@{}p{.47\linewidth}@{}}
      \gsqcell{#1}{#2} & \gsqcell{#3}{#4}
    \end{tabular}\par\addvspace{1pt}%
  }}
% 三行三列共用同一张表
\newcommand{\gsqgridthreetriple}[3]{%
  \par\addvspace{2pt}\noindent
  \begin{adjustbox}{max width=\linewidth}
  \begin{tabular}{@{}l@{\hspace{2.2em}}l@{\hspace{2.2em}}l@{}}
    #1 \\[2pt]
    #2 \\[2pt]
    #3
  \end{tabular}
  \end{adjustbox}\par\addvspace{1pt}}


\newcommand{\gsqmethod}[1]{\par\addvspace{3pt}\noindent{\bfseries #1}\par\addvspace{1pt}}
\newcommand{\gsqanswer}[1]{\par\addvspace{2pt}\noindent\gsq@markcontent
  \gsq@pill{boxrule=.55pt,colframe=gsqaccent!55}{white}{gsqaccentdark}{答案}\hspace{.55em}#1\par\nobreak}
\newcommand{\gsqanalysis}[1]{\par\addvspace{2pt}\noindent{\bfseries 分析}\hspace{.55em}#1\par\nobreak}
\newcommand{\gsqproof}[1]{\par\addvspace{2pt}\noindent{\bfseries 证明}\hspace{.55em}#1\par\nobreak}
\newcommand{\gsqmethodinline}[1]{{\bfseries #1}}
\newcommand{\gsqexamtag}[1]{{\small\gsqtitle\bfseries\color{gsqaccent}#1}\hspace{0.5em}}
% 例题编号在各补充结论内独立；保留原题出处，复用正文题号及行距。
\newcommand{\gsqsuppexample}[3]{%
  \gsqquestion{例\,#1}{\ifblank{#2}{}{\gsqexamtag{#2}}#3}\nobreak}
\newtcolorbox{gsqwarningbox}{enhanced,breakable,colback=gsqorange!5,colframe=gsqorange!45,boxrule=.5pt,arc=1.5mm,left=8pt,right=8pt,top=6pt,bottom=6pt,fontupper=\small,before skip=8pt,after skip=8pt}
\newtcolorbox{gsqnotebox}{enhanced,breakable,colback=gsqgrayC!25,colframe=gsqmuted!35,boxrule=.5pt,arc=1.5mm,left=8pt,right=8pt,top=6pt,bottom=6pt,fontupper=\small,before skip=8pt,after skip=8pt}
\newenvironment{gsqbox}{\par\addvspace{4pt}}{\par\addvspace{4pt}}
\newtcolorbox{gsqstyledbox}[1][]{
  enhanced,breakable,colback=gsqaccent!4,colframe=gsqaccent!37,
  boxrule=.55pt,arc=1.2mm,left=7pt,right=7pt,top=4pt,bottom=5pt,
  fontupper=\gsqbodyfont,before upper={\setlength{\parindent}{0pt}\setlength{\parskip}{3pt}},
  before skip=6pt,after skip=6pt,#1}
\newenvironment{gsqstyled}{\begin{gsqstyledbox}\gsq@styledboxtrue}{\gsq@styledboxfalse\end{gsqstyledbox}}
\NewDocumentEnvironment{gsqconclusion}{O{0} m}{%
  \par\gsqclearwrap\gsqneedspace{5\baselineskip}%
  \gsq@registerconclusion{#1}{#2}%
  \gsq@inconclusiontrue
  \begin{gsqstyledbox}[
    arc=1.5mm,boxrule=.6pt,
    left=3mm,right=3mm,top=1.5mm,bottom=1.5mm,
    toptitle=1.5mm,bottomtitle=1.5mm,lefttitle=3.2mm,righttitle=3.2mm,
    colbacktitle=gsqaccentdark,coltitle=white,fonttitle=\sffamily\bfseries,
    title={\gsq@backtoloc{\textcolor{white}{补充结论\,\thegsqsupp：#2}}},
    title after break={\gsq@backtoloc{\textcolor{white}{补充结论\,\thegsqsupp：#2（续）}}},
    before skip=8pt,after skip=10pt,parbox=false]%
  \gsq@styledboxtrue
}{\end{gsqstyledbox}\par\addvspace{10pt}}
\NewDocumentCommand{\gsq@callout}{m +m}{%
  \par\begingroup
  \ifinner
    \tcbset{breakable=false}%
  \else
    \ifgsq@styledbox\tcbset{breakable=false}\else\tcbset{breakable}\fi
  \fi
  \begin{tcolorbox}[enhanced,colback=yellow!11!white,frame hidden,
      arc=1mm,borderline west={1.6pt}{0pt}{gsqwarm},left=7pt,right=6pt,
      top=4pt,bottom=4pt,before skip=4pt,after skip=4pt,fontupper=\gsqbodyfont]
    \gsqfrontparafalse\setlength{\parindent}{0pt}\setlength{\parskip}{2pt}%
     \noindent{\gsqtitle\bfseries\color{gsqwarm}#1}\hspace{.55em}#2\par
  \end{tcolorbox}\endgroup}
\NewDocumentCommand{\gsqnotice}{+m}{\gsq@callout{注意}{#1}}
\NewDocumentCommand{\gsqeditornote}{+m}{\gsq@callout{编者注}{#1}}

% ---- 双栏目录 + 双向跳转 ----
\makeatletter
% 含数学式的标题另给 PDF 书签提供纯文本，印刷目录仍用原公式。
\@namedef{gsq@outline@gsqsupp.9}{补充结论 9：1\string^∞ 型极限的统一公式}
\@namedef{gsq@outline@gsqsupp.13}{补充结论 13：f(x) = x\string^n|x| 的可导性}
\@namedef{gsq@outline@gsqsupp.28}{补充结论 28：(1+x)\string^(1/x) 的 Maclaurin 展开}
\@namedef{gsq@outline@gsqsupp.49}{补充结论 49：用 Parseval 等式求 ∑(n=1 至 ∞) 1/n⁴}
\@namedef{gsq@outline@gsqsupp.52}{补充结论 52：n 维 Cauchy 不等式}
\@namedef{gsq@outline@gsqsupp.64}{补充结论 64：欧拉定理(k 次齐次函数的性质)}
\newcommand{\gsq@conclusionbookmark}[2]{%
  \begingroup
  \pdfstringdefDisableCommands{\def\,{ }}%
  \ifcsname gsq@outline@#1\endcsname
    \bookmark[level=1,dest={#1}]{\csname gsq@outline@#1\endcsname}%
  \else
    \bookmark[level=1,dest={#1}]{#2}%
  \fi\endgroup}
\newcommand{\gsqcontentscolumns}[2]{%
  \begingroup
  \hypersetup{linktoc=all,linkcolor=gsqink}%
  \let\gsq@contentsline\contentsline
  \def\contentsline##1##2##3##4{%
    \ifstrequal{#1}{loc}{\gsq@conclusionbookmark{##4}{##2}}{}%
    \gsq@contentsline{##1}{##2}{\textcolor{gsqaccent}{##3}}{##4}}%
  \begin{multicols}{2}#2\@starttoc{#1}\end{multicols}%
  \endgroup}
\let\gsq@orig@l@chapter\l@chapter
\let\gsq@orig@l@section\l@section
\renewcommand*\l@chapter[2]{\gsq@orig@l@chapter{#1}{#2}\par\vspace{2.5pt}}
\renewcommand*\l@section[2]{\gsq@orig@l@section{#1}{#2}\par\vspace{1.0pt}}
\renewcommand{\tableofcontents}{%
  \gdef\gsq@vchapter{}\gdef\gsq@vsection{目\\[7pt]录}%
  \chapter*{目录}%
  \pdfbookmark[0]{目录}{gsq-book-toc}%
  \gsq@insidemark
  \phantomsection\hypertarget{toc}{}%
  \gsqcontentscolumns{toc}{\footnotesize\setlength{\parskip}{1pt}\linespread{1.04}\selectfont}%
  \clearpage}
\makeatother
