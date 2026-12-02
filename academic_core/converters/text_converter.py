# -*- coding: utf-8 -*-
"""
纯文本、Markdown、LaTeX 源码与 HTML 归一化转换器
支持多编码自动识别 (UTF-8, GB18030, GBK 等) 及 LaTeX 学术源码语法转译为标准 Markdown
"""

import os
import re
from academic_core.converters.base import BaseConverter, NormalizedDocument, PageData

class TextConverter(BaseConverter):
    SUPPORTED_EXTENSIONS = {".md", ".markdown", ".txt", ".tex", ".html", ".htm"}

    def can_convert(self, file_path: str) -> bool:
        ext = os.path.splitext(file_path)[1].lower()
        return ext in self.SUPPORTED_EXTENSIONS

    def _read_file_content(self, file_path: str) -> str:
        """
        多重编码自适应读取文本
        """
        encodings = ["utf-8-sig", "utf-8", "gb18030", "gbk", "latin1"]
        for enc in encodings:
            try:
                with open(file_path, "r", encoding=enc) as f:
                    return f.read()
            except (UnicodeDecodeError, LookupError):
                continue

        with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
            return f.read()

    def _convert_latex_to_markdown(self, tex_content: str) -> str:
        """
        将 LaTeX 原始源码提取为干净的学术 Markdown，保留数学公式
        """
        text = tex_content

        # 1. 提取文档标题
        title_match = re.search(r'\\title\{([^}]+)\}', text)
        doc_title = title_match.group(1).strip() if title_match else ""

        # 2. 剥离导言区 (Preamble)
        if r"\begin{document}" in text:
            text = text.split(r"\begin{document}", 1)[1]
        if r"\end{document}" in text:
            text = text.split(r"\end{document}", 1)[0]

        # 3. 剥离行内注释 % 与常见导言/标题元命令
        text = re.sub(r'(?<!\\)%.*$', '', text, flags=re.MULTILINE)
        text = re.sub(r'\\(?:maketitle|author\{[^}]*\}|date\{[^}]*\})', '', text)

        # 4. 转换章节标题
        text = re.sub(r'\\section\*?\{([^}]+)\}', r'\n\n# \1\n\n', text)
        text = re.sub(r'\\subsection\*?\{([^}]+)\}', r'\n\n## \1\n\n', text)
        text = re.sub(r'\\subsubsection\*?\{([^}]+)\}', r'\n\n### \1\n\n', text)

        # 5. 转换摘要 Abstract
        text = re.sub(r'\\begin\{abstract\}([\s\S]*?)\\end\{abstract\}', lambda m: f"\n\n> **摘要**：{m.group(1).strip()}\n\n", text)

        # 6. 标准化数学环境（确保块级公式前后有空行、内部首尾无多余空行）
        text = re.sub(r'\\\[([\s\S]*?)\\\]', lambda m: f"\n\n$$\n{m.group(1).strip()}\n$$\n\n", text)
        text = re.sub(r'\\\(([\s\S]*?)\\\)', lambda m: f"${m.group(1).strip()}$", text)
        text = re.sub(
            r'\\begin\{(?:equation|displaymath)\*?\}([\s\S]*?)\\end\{(?:equation|displaymath)\*?\}',
            lambda m: f"\n\n$$\n{m.group(1).strip()}\n$$\n\n",
            text,
        )
        text = re.sub(
            r'\\begin\{align\*?\}([\s\S]*?)\\end\{align\*?\}',
            lambda m: f"\n\n$$\n\\begin{{aligned}}\n{m.group(1).strip()}\n\\end{{aligned}}\n$$\n\n",
            text,
        )
        # 列表环境 \begin{itemize/enumerate} + \item -> Markdown 列表
        text = re.sub(r'\\(?:begin|end)\{(?:itemize|enumerate)\}', '', text)
        text = re.sub(r'^[ \t]*\\item\s*', '- ', text, flags=re.MULTILINE)

        # 7. 转换常见粗体斜体
        text = re.sub(r'\\textbf\{([^}]+)\}', r'**\1**', text)
        text = re.sub(r'\\textit\{([^}]+)\}', r'*\1*', text)
        text = re.sub(r'\\emph\{([^}]+)\}', r'*\1*', text)

        # 8. 规范换行
        text = re.sub(r'\n{3,}', '\n\n', text).strip()

        if doc_title and not text.startswith("#"):
            text = f"# {doc_title}\n\n" + text

        return text

    def convert(self, file_path: str) -> NormalizedDocument:
        ext = os.path.splitext(file_path)[1].lower()
        doc_name = os.path.splitext(os.path.basename(file_path))[0]
        raw_text = self._read_file_content(file_path)

        if ext == ".tex":
            converted_text = self._convert_latex_to_markdown(raw_text)
        elif ext in (".html", ".htm"):
            # 先剥离 <script>/<style> 块，再清洗 HTML 标签
            cleaned_html = re.sub(r'<(script|style)[^>]*>[\s\S]*?</\1>', '', raw_text, flags=re.IGNORECASE)
            converted_text = re.sub(r'<[^>]+>', '', cleaned_html)
        else:
            converted_text = raw_text

        return NormalizedDocument(
            source_path=file_path,
            doc_name=doc_name,
            pages=[PageData(page_num=1, text=converted_text)],
            is_text_only=True,
            assets_dir=os.path.dirname(os.path.abspath(file_path)),
            metadata={"format": ext, "source_type": "text"}
        )

