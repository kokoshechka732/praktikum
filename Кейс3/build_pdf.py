import os
import re
import subprocess
import sys

# На Windows XeTeX ищет системные шрифты через fontconfig; без этого файла
# Times New Roman может не находиться.
_fc = os.path.join(os.environ.get("APPDATA", ""), "TinyTeX", "texmf-var",
                   "fonts", "conf", "texlive-fontconfig.conf")
if os.path.exists(_fc):
    os.environ.setdefault("FONTCONFIG_FILE", _fc)

BASE = os.path.dirname(os.path.abspath(__file__))
BUILD = os.path.join(BASE, 'build_pdf')
OUTDIR = BASE
XELATEX = os.path.join(os.environ['APPDATA'], 'TinyTeX', 'bin', 'windows', 'xelatex.exe')

CASES = [
    ('.', 'report.pdf'),
]

TEXTWIDTH_PT = 165 * 72.27 / 25.4

SYMBOLS = {
    '→': r'\ensuremath{\rightarrow}',
    '←': r'\ensuremath{\leftarrow}',
    '≤': r'\ensuremath{\leq}',
    '≥': r'\ensuremath{\geq}',
    '≠': r'\ensuremath{\neq}',
    '≈': r'\ensuremath{\approx}',
    '±': r'\ensuremath{\pm}',
    '×': r'\ensuremath{\times}',
    '·': r'\ensuremath{\cdot}',
    '∩': r'\ensuremath{\cap}',
    '∩': r'\ensuremath{\cap}',
    '∈': r'\ensuremath{\in}',
    '⊂': r'\ensuremath{\subset}',
    '…': r'\ldots{}',
    '\u00a0': '~',
    '\u202f': '~',
}

PREAMBLE = r'''\documentclass[oneside,a4paper,14pt]{extarticle}
\usepackage{iftex}
\ifPDFTeX
    \usepackage[T1,T2A]{fontenc}
    \usepackage[utf8]{inputenc}
    \usepackage[russian]{babel}
\else
    \usepackage{fontspec}
    \usepackage[russian]{babel}
    \setmainfont{Times New Roman}
    \setsansfont{Arial}
    \setmonofont{Consolas}
\fi
\usepackage[a4paper,left=30mm,right=15mm,top=20mm,bottom=20mm]{geometry}
\usepackage{graphicx}
\usepackage{textcomp}
\usepackage{indentfirst}
\usepackage{caption}
\usepackage{longtable}
\usepackage{array}
\usepackage{enumitem}
\usepackage{booktabs}
\usepackage{fancyvrb}
\usepackage{titlesec}
\usepackage[hidelinks]{hyperref}

\titleformat{\section}{\normalsize\bfseries}{\thesection}{1em}{}
\titleformat{\subsection}{\normalsize\bfseries}{\thesubsection}{1em}{}
\titlespacing*{\section}{0pt}{2.2ex plus .3ex minus .2ex}{1.2ex plus .2ex}
\titlespacing*{\subsection}{0pt}{1.8ex plus .3ex minus .2ex}{1ex plus .2ex}

\renewcommand\baselinestretch{1.30}\normalsize
\setlength{\parindent}{1.25cm}
\setlength{\emergencystretch}{5em}
\captionsetup[table]{labelsep=endash,justification=raggedright,singlelinecheck=false}
\captionsetup[figure]{name=Рисунок,labelsep=endash,justification=raggedright,singlelinecheck=false}
\setlist[itemize]{leftmargin=1.6cm,itemsep=1pt,topsep=2pt,parsep=0pt}
\setlist[enumerate]{leftmargin=1.6cm,itemsep=1pt,topsep=2pt,parsep=0pt}
\DefineVerbatimEnvironment{codeblock}{Verbatim}{fontsize=\scriptsize,frame=single,framesep=3pt,xleftmargin=0pt}
\newcommand{\tabfont}{\footnotesize}
\pagestyle{plain}
'''

TITLE = r'''\thispagestyle{empty}
\begin{center}
    МИНИСТЕРСТВО НАУКИ И ВЫСШЕГО ОБРАЗОВАНИЯ\\
    РОССИЙСКОЙ ФЕДЕРАЦИИ\\
    ФЕДЕРАЛЬНОЕ ГОСУДАРСТВЕННОЕ БЮДЖЕТНОЕ\\
    ОБРАЗОВАТЕЛЬНОЕ УЧРЕЖДЕНИЕ ВЫСШЕГО ОБРАЗОВАНИЯ\\
    «ВЯТСКИЙ ГОСУДАРСТВЕННЫЙ УНИВЕРСИТЕТ»\\
    Институт математики и информационных систем\\
    Факультет автоматики и вычислительной техники\\
    Кафедра электронных вычислительных машин
\end{center}
\vspace{18mm}

\begin{center}
    ОТЧЁТ\\
    по производственной практике\\
    \vspace{4mm}
    {\bfseries %TITLE%}
\end{center}
\vspace{36mm}

Выполнил студент гр.~ИВТб-2301-06-00 \hfill \rule[-0.5mm]{20mm}{0.15mm}\,/Габдулбариев Т.Р./

\vfill
\begin{center}
    Киров\\
    2026
\end{center}
\newpage
'''


SPECIAL = {
    '\\': r'\textbackslash{}',
    '&': r'\&',
    '%': r'\%',
    '$': r'\$',
    '#': r'\#',
    '_': r'\_',
    '{': r'\{',
    '}': r'\}',
    '~': r'\textasciitilde{}',
    '^': r'\textasciicircum{}',
}


def esc(text):
    out = []
    for ch in text:
        if ch in SPECIAL:
            out.append(SPECIAL[ch])
        elif ch in SYMBOLS:
            out.append(SYMBOLS[ch])
        else:
            out.append(ch)
    return ''.join(out)


TOKEN_RE = re.compile(r'(`[^`]+`|\*\*[^*]+\*\*|(?<!\*)\*[^*\n]+\*(?!\*)|\[[^\]]+\]\([^)]+\))')


def inline(text):
    out = []
    pos = 0
    for m in TOKEN_RE.finditer(text):
        out.append(esc(text[pos:m.start()]))
        token = m.group(0)
        if token.startswith('`'):
            body = esc(token[1:-1])
            body = body.replace(r'\_', r'\_\allowbreak{}')
            body = body.replace('/', r'/\allowbreak{}')
            body = body.replace('.', r'.\allowbreak{}')
            out.append(r'\texttt{' + body + '}')
        elif token.startswith('**'):
            out.append(r'\textbf{' + inline(token[2:-2]) + '}')
        elif token.startswith('['):
            label = token[1:token.index(']')]
            url = token[token.index('(') + 1:-1]
            out.append(inline(label) + r' \url{' + url + '}')
        else:
            out.append(r'\emph{' + inline(token[1:-1]) + '}')
        pos = m.end()
    out.append(esc(text[pos:]))
    return ''.join(out)


def is_table_row(line):
    return line.lstrip().startswith('|') and line.rstrip().endswith('|')


def wrap_code(lines, limit=78):
    out = []
    for line in lines:
        while len(line) > limit:
            cut = line.rfind(' ', 0, limit)
            if cut <= 0:
                break
            out.append(line[:cut].rstrip())
            line = ' ' * 8 + line[cut:].strip()
        out.append(line)
    return out


def split_row(line):
    return [c.strip() for c in line.strip().strip('|').split('|')]


def render_table(rows):
    header = split_row(rows[0])
    body = [split_row(r) for r in rows[2:]]
    ncols = len(header)
    body = [r + [''] * (ncols - len(r)) for r in body]
    body = [r[:ncols] for r in body]

    def plain(cell):
        return re.sub(r'`|\*\*|(?<![\w*])\*(?!\*)', '', cell)

    lengths = []
    longest_words = []
    for i in range(ncols):
        cells = [header[i]] + [r[i] for r in body]
        lengths.append(max(len(plain(c)) for c in cells) if cells else 1)
        word = 1
        for c in cells:
            for piece in re.split(r'[\s,;:()]+', plain(c)):
                word = max(word, len(piece))
        longest_words.append(word)

    widths = None
    level = None
    for name, avg, sep in [('footnotesize', 4.7, 4.0), ('scriptsize', 4.1, 3.0), ('tiny', 3.6, 2.0)]:
        budget = TEXTWIDTH_PT - 2 * sep * ncols - 0.5 * (ncols + 1) - 2.0
        mins = [w * avg + 7 for w in longest_words]
        if sum(mins) < budget:
            weights = [max(l, 4) ** 0.8 for l in lengths]
            total = sum(weights)
            extra = budget - sum(mins)
            widths = [m + extra * w / total for m, w in zip(mins, weights)]
            level = (name, sep)
            break

    if widths is None:
        name, avg, sep = 'tiny', 3.6, 2.0
        budget = TEXTWIDTH_PT - 2 * sep * ncols - 0.5 * (ncols + 1) - 2.0
        mins = [w * avg + 7 for w in longest_words]
        scale = (budget * 0.97) / sum(mins)
        widths = [m * scale for m in mins]
        level = (name, sep)

    def is_num(cell):
        return re.fullmatch(r'[\d\s.,%+\u2212-]+', cell) is not None

    aligned = []
    for i in range(ncols):
        cells = [r[i] for r in body if r[i]]
        if cells and all(is_num(c) and len(c) <= 10 for c in cells):
            aligned.append(r'>{\raggedleft\arraybackslash}p{%.1fpt}' % widths[i])
        else:
            aligned.append(r'>{\raggedright\arraybackslash}p{%.1fpt}' % widths[i])

    lines = []
    lines.append(r'{\%s' % level[0])
    lines.append(r'\setlength{\tabcolsep}{%.0fpt}' % level[1])
    lines.append(r'\begin{longtable}{|' + '|'.join(aligned) + '|}')
    lines.append(r'\hline')
    lines.append(' & '.join(r'\textbf{' + inline(c) + '}' for c in header) + r' \\')
    lines.append(r'\hline')
    lines.append(r'\endhead')
    for r in body:
        lines.append(' & '.join(inline(c) for c in r) + r' \\')
        lines.append(r'\hline')
    lines.append(r'\end{longtable}}')
    return '\n'.join(lines)


def convert(md):
    lines = md.split('\n')
    body = []
    title = None
    i = 0
    paragraph = []
    item_lines = []
    list_kind = None

    def flush_paragraph():
        nonlocal paragraph
        if paragraph:
            body.append(inline(' '.join(paragraph)))
            body.append('')
            paragraph = []

    def flush_item():
        nonlocal item_lines
        if item_lines:
            text = inline(' '.join(item_lines))
            if list_kind == 'ul':
                body.append(r'\item ' + text)
            else:
                body.append(r'\item ' + text)
            item_lines = []

    def close_list():
        nonlocal list_kind
        flush_item()
        if list_kind == 'ul':
            body.append(r'\end{itemize}')
        elif list_kind == 'ol':
            body.append(r'\end{enumerate}')
        list_kind = None

    while i < len(lines):
        line = lines[i]
        stripped = line.strip()

        if stripped.startswith('```'):
            flush_paragraph()
            close_list()
            i += 1
            code = []
            while i < len(lines) and not lines[i].strip().startswith('```'):
                code.append(lines[i])
                i += 1
            i += 1
            body.append(r'\begin{codeblock}')
            for code_line in wrap_code(code):
                body.append(code_line)
            body.append(r'\end{codeblock}')
            body.append('')
            continue

        if stripped.startswith('#'):
            level = len(stripped) - len(stripped.lstrip('#'))
            text = stripped[level:].strip()
            flush_paragraph()
            close_list()
            if level == 1 and title is None:
                title = text
            elif level <= 2:
                body.append(r'\section*{' + inline(text) + '}')
            else:
                body.append(r'\subsection*{' + inline(text) + '}')
            i += 1
            continue

        if stripped == '---':
            flush_paragraph()
            close_list()
            body.append(r'\medskip\noindent\rule{\linewidth}{0.3pt}\medskip')
            body.append('')
            i += 1
            continue

        if is_table_row(line):
            flush_paragraph()
            close_list()
            rows = []
            while i < len(lines) and is_table_row(lines[i]):
                rows.append(lines[i])
                i += 1
            body.append(render_table(rows))
            body.append('')
            continue

        m_ul = re.match(r'^\s*[-*]\s+(.*)$', line)
        m_ol = re.match(r'^\s*\d+\.\s+(.*)$', line)
        if m_ul or m_ol:
            flush_paragraph()
            kind = 'ul' if m_ul else 'ol'
            if list_kind != kind:
                close_list()
                body.append(r'\begin{itemize}' if kind == 'ul' else r'\begin{enumerate}')
                list_kind = kind
            flush_item()
            item_lines = [(m_ul or m_ol).group(1)]
            i += 1
            continue

        if list_kind and stripped and line.startswith(('    ', '\t')):
            item_lines.append(stripped)
            i += 1
            continue

        if list_kind and not stripped:
            close_list()
            i += 1
            continue

        if stripped:
            flush_item_if_needed = list_kind is not None
            if flush_item_if_needed:
                close_list()
            paragraph.append(stripped)
        else:
            flush_paragraph()
        i += 1

    flush_paragraph()
    close_list()
    return title, '\n'.join(body)


def build_case(case, outname):
    src = os.path.join(BASE, case, 'report.md')
    md = open(src, encoding='utf-8').read()
    title, body = convert(md)
    if title is None:
        title = case
    doc = PREAMBLE + '\n\\begin{document}\n\n'
    doc += TITLE.replace('%TITLE%', inline(title))
    doc += '\n' + body + '\n\n\\end{document}\n'
    os.makedirs(BUILD, exist_ok=True)
    tex_path = os.path.join(BUILD, outname.replace('.pdf', '.tex'))
    open(tex_path, 'w', encoding='utf-8', newline='\n').write(doc)

    for _ in range(2):
        res = subprocess.run([XELATEX, '-interaction=nonstopmode', '-halt-on-error',
                              os.path.basename(tex_path)],
                             cwd=BUILD, capture_output=True, text=True, errors='replace')
    pdf_path = os.path.join(BUILD, outname)
    if not os.path.exists(pdf_path):
        print('FAIL', case)
        print(res.stdout[-3000:])
        return False
    os.replace(pdf_path, os.path.join(OUTDIR, outname))
    log = open(os.path.join(BUILD, outname.replace('.pdf', '.log')), encoding='utf-8', errors='replace').read()
    errors = [l for l in log.split('\n') if l.startswith('!')]
    pages = re.findall(r'Output written on [^(]+\((\d+) pages', log)
    overfull = [l for l in log.split('\n') if l.startswith('Overfull')]
    missing = [l for l in log.split('\n') if 'Missing character' in l]
    print('%-8s pages=%s errors=%d overfull=%d missing=%d' % (
        case, pages[0] if pages else '?', len(errors), len(overfull), len(missing)))
    for l in errors[:5]:
        print('   ', l)
    for l in missing[:5]:
        print('   ', l)
    return True


if __name__ == '__main__':
    ok = True
    for case, outname in CASES:
        ok = build_case(case, outname) and ok
    sys.exit(0 if ok else 1)
