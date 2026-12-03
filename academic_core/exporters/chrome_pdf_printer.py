# -*- coding: utf-8 -*-
"""
无头 Chrome 矢量 PDF 打印引擎 (Headless Chrome Vector PDF Printer)
基于无头 Chrome / Edge 实现出版级精准分页、KaTeX 矢量公式渲染、插图无损呈现与防截断处理。
"""

import os
import tempfile
import subprocess
from typing import Optional
from academic_core.config import find_chrome_executable
from academic_core.exporters.templates import build_html_template


class ChromePDFPrinter:
    def __init__(self, browser_executable: str = ""):
        self.browser = browser_executable or find_chrome_executable()
        if not self.browser:
            raise RuntimeError("未检测到 Chrome / Edge / Chromium 浏览器可执行程序！可设置环境变量 CHROME_PATH。")

    def print_markdown(
        self,
        markdown_text: str,
        output_pdf_path: str,
        title: str = "Academic Document",
        show_page_numbers: bool = True,
        assets_dir: Optional[str] = None,
    ) -> str:
        os.makedirs(os.path.dirname(os.path.abspath(output_pdf_path)), exist_ok=True)
        html = build_html_template(markdown_text, title=title, assets_dir=assets_dir, embed_images=True)
        temp_html = output_pdf_path + ".temp.html"

        with open(temp_html, "w", encoding="utf-8") as f:
            f.write(html)

        doc_len = len(markdown_text)
        math_hints = markdown_text.count("$$") + markdown_text.count("$") // 2
        budget_ms = min(30000, max(8000, 8000 + (doc_len // 15000) * 2000 + math_hints * 15))
        proc_timeout = min(180, max(60, 60 + doc_len // 5000))

        def _run_chrome(cur_budget_ms: int) -> None:
            with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as user_data_dir:
                cmd = [
                    self.browser,
                    "--headless=new",
                    "--disable-gpu",
                    "--no-sandbox",
                    "--run-all-compositor-stages-before-draw",
                    f"--user-data-dir={user_data_dir}",
                    "--allow-file-access-from-files",
                    "--enable-local-file-accesses",
                    f"--virtual-time-budget={cur_budget_ms}",
                    f"--print-to-pdf={os.path.abspath(output_pdf_path)}",
                ]

                if show_page_numbers:
                    cmd.extend([
                        "--print-to-pdf-no-header=false",
                        '--header-template=<span></span>',
                        '--footer-template=<div style="width: 100%; font-size: 8.5pt; font-family: sans-serif; color: #718096; text-align: center; border-top: 0.5px solid #e2e8f0; padding-top: 4px; margin-top: 10px;">'
                        '<span class="pageNumber"></span> / <span class="totalPages"></span></div>',
                    ])
                else:
                    cmd.append("--no-pdf-header-footer")

                cmd.append(f"file:///{os.path.abspath(temp_html).replace(os.sep, '/')}")

                res = subprocess.run(cmd, capture_output=True, text=True, timeout=proc_timeout)
                if res.returncode != 0:
                    raise RuntimeError(f"Chrome 打印失败 (code {res.returncode}): {res.stderr}")

        try:
            _run_chrome(budget_ms)
            # 若正文较长但生成的 PDF 过小（说明 JS/KaTeX 尚未完成渲染即触发打印），自动加倍预算重试一次
            if doc_len > 500 and os.path.exists(output_pdf_path) and os.path.getsize(output_pdf_path) < 40000:
                _run_chrome(min(60000, max(25000, budget_ms * 2)))
        finally:
            if os.path.exists(temp_html):
                try:
                    os.remove(temp_html)
                except Exception:
                    pass

        return output_pdf_path
