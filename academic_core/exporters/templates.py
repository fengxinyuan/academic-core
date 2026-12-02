# -*- coding: utf-8 -*-
"""
出版级 HTML/KaTeX 打印模板、学术卡片/双语排版样式与插图内嵌工具
全新升级：
1. 左右分栏高精度对齐 (Side-by-Side Grid + Line-by-Line Hover Highlight)
2. 经典学术西文衬线 (Charter / Georgia) 与现代中文排版融合
3. 顶部多功能悬浮阅读栏 (左右分栏 / 逐段流式 / 纯中文 / 纯英文)
4. 多主题切换 (明亮 / 深色 / 羊皮纸护眼) 与字号无级缩放
5. 出版级学术三线表 (Booktabs) 与 KaTeX 矢量数学公式无缝渲染
"""

import os
import re
import html as _html
import json
import base64
import mimetypes
from typing import Optional

BASE_HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>__TITLE__</title>
    <link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/katex@0.16.8/dist/katex.min.css">
    <script src="https://cdn.jsdelivr.net/npm/katex@0.16.8/dist/katex.min.js"></script>
    <script src="https://cdn.jsdelivr.net/npm/marked@4.3.0/marked.min.js"></script>
    <style>
        :root {
            --bg-color: #f8fafc;
            --container-bg: #ffffff;
            --text-color: #0f172a;
            --text-en: #334155;
            --border-color: #e2e8f0;
            --accent-color: #2563eb;
            --orig-bg: #f8fafc;
            --orig-border: #94a3b8;
            --trans-bg: #ffffff;
            --trans-border: #2563eb;
            --card-hover: rgba(37, 99, 235, 0.04);
            --card-hover-border: #93c5fd;
            --base-font-size: 14.5px;
            --content-width: 95%;
            --content-max-width: 1600px;
            --font-zh-serif: "Source Han Serif SC", "Noto Serif SC", "Songti SC", "SimSun", "STSong", STFangsong, "Times New Roman", serif;
            --font-zh-sans: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", sans-serif;
            --font-zh: var(--font-zh-serif);
        }
        body.font-sans {
            --font-zh: var(--font-zh-sans);
        }
        body.theme-dark {
            --bg-color: #0b0f19;
            --container-bg: #111827;
            --text-color: #e2e8f0;
            --text-en: #94a3b8;
            --border-color: #1f2937;
            --accent-color: #3b82f6;
            --orig-bg: #161f30;
            --orig-border: #475569;
            --trans-bg: #111827;
            --trans-border: #3b82f6;
            --card-hover: rgba(59, 130, 246, 0.08);
            --card-hover-border: #3b82f6;
        }
        body.theme-sepia {
            --bg-color: #f4ecd8;
            --container-bg: #fcf8ed;
            --text-color: #382c1e;
            --text-en: #5c4b37;
            --border-color: #e6dac1;
            --accent-color: #8c531b;
            --orig-bg: #f4ecdc;
            --orig-border: #b8a389;
            --trans-bg: #fcf8ed;
            --trans-border: #8c531b;
            --card-hover: rgba(140, 83, 27, 0.05);
            --card-hover-border: #c49a6c;
        }

        * { box-sizing: border-box; }
        body {
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", sans-serif;
            line-height: 1.75;
            color: var(--text-color);
            background: var(--bg-color);
            margin: 0;
            padding: 0;
            font-size: var(--base-font-size);
            transition: background 0.2s, color 0.2s;
        }
        .container {
            max-width: 900px;
            margin: 20px auto 40px auto;
            padding: 40px 52px;
            background: var(--container-bg);
            border-radius: 10px;
            box-shadow: 0 4px 24px -2px rgba(0, 0, 0, 0.05);
            min-height: 90vh;
            transition: max-width 0.25s ease-in-out;
        }

        /* 顶部悬浮控制栏 */
        .toolbar {
            position: sticky;
            top: 0;
            z-index: 1000;
            background: rgba(255, 255, 255, 0.92);
            backdrop-filter: blur(12px);
            border-bottom: 1px solid var(--border-color);
            padding: 8px 24px;
            display: flex;
            align-items: center;
            justify-content: space-between;
            font-size: 13px;
            box-shadow: 0 1px 4px rgba(0, 0, 0, 0.04);
        }
        body.theme-dark .toolbar {
            background: rgba(17, 24, 39, 0.92);
        }
        body.theme-sepia .toolbar {
            background: rgba(252, 248, 237, 0.92);
        }
        .toolbar-title {
            font-weight: 600;
            color: var(--text-color);
            overflow: hidden;
            text-overflow: ellipsis;
            white-space: nowrap;
            max-width: 40%;
        }
        .toolbar-controls {
            display: flex;
            align-items: center;
            gap: 8px;
        }
        .toolbar-select {
            padding: 5px 10px;
            border: 1px solid var(--border-color);
            background: var(--container-bg);
            color: var(--text-color);
            border-radius: 6px;
            font-size: 12.5px;
            font-weight: 500;
            cursor: pointer;
            outline: none;
            transition: border-color 0.15s;
        }
        .toolbar-select:hover, .toolbar-select:focus {
            border-color: var(--accent-color);
        }
        .settings-wrap {
            position: relative;
        }
        .settings-btn {
            padding: 5px 10px !important;
            border: 1px solid var(--border-color) !important;
            background: var(--container-bg) !important;
            border-radius: 6px !important;
            font-weight: 500;
        }
        .settings-btn:hover {
            border-color: var(--accent-color) !important;
        }
        .settings-popover {
            position: absolute;
            right: 0;
            top: calc(100% + 8px);
            width: 236px;
            padding: 12px 14px;
            border-radius: 10px;
            border: 1px solid var(--border-color);
            background: var(--container-bg);
            box-shadow: 0 8px 28px rgba(0, 0, 0, 0.14);
            display: none;
            z-index: 1002;
        }
        .settings-popover.open {
            display: block;
        }
        .settings-row {
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 8px;
            padding: 5px 0;
        }
        .settings-row + .settings-row {
            border-top: 1px solid var(--border-color);
            margin-top: 4px;
            padding-top: 9px;
        }
        .settings-label {
            font-size: 12px;
            font-weight: 600;
            color: var(--text-en);
        }
        .settings-val {
            font-size: 11px;
            min-width: 42px;
            text-align: center;
            font-weight: 600;
            opacity: 0.85;
            display: inline-flex;
            align-items: center;
            justify-content: center;
        }
        .btn-group {
            display: flex;
            gap: 4px;
            background: rgba(0,0,0,0.04);
            padding: 2px;
            border-radius: 6px;
        }
        .btn-mode, .btn-tool {
            padding: 4px 10px;
            border: 1px solid transparent;
            background: transparent;
            border-radius: 4px;
            cursor: pointer;
            font-size: 12px;
            color: var(--text-color);
            transition: all 0.15s;
        }
        .btn-mode:hover, .btn-tool:hover {
            background: rgba(0,0,0,0.06);
        }
        .btn-mode.active, .btn-tool.active {
            background: var(--accent-color);
            color: #ffffff !important;
            font-weight: 600;
        }

        /* 标题体系 */
        h1, h2, h3, h4 {
            color: var(--text-color);
            font-weight: 700;
            margin-top: 1.6em;
            margin-bottom: 0.8em;
            line-height: 1.35;
        }
        h1 { font-size: 1.75em; border-bottom: 2px solid var(--accent-color); padding-bottom: 8px; }
        h2 { font-size: 1.35em; border-bottom: 1px solid var(--border-color); padding-bottom: 6px; }
        h3 { font-size: 1.15em; }

        /* 🌟 核心：双语分栏网格与高保真对齐（高密度紧凑排版） */
        .bilingual-pair {
            display: grid;
            grid-template-columns: 1fr 1fr;
            gap: 16px;
            margin: 8px 0;
            align-items: stretch;
            border-radius: 6px;
            padding: 2px;
            transition: all 0.15s ease-in-out;
        }
        .bilingual-pair:hover {
            background-color: var(--card-hover);
        }
        .bilingual-col {
            min-width: 0;
        }
        .bilingual-orig > :first-child, .bilingual-trans > :first-child {
            margin-top: 0;
        }
        .bilingual-orig > :last-child, .bilingual-trans > :last-child {
            margin-bottom: 0;
        }
        .bilingual-orig {
            position: relative;
            min-width: 0;
            overflow-wrap: break-word;
            margin: 0;
            padding: 10px 14px;
            background-color: var(--orig-bg);
            border: 1px solid var(--border-color);
            border-radius: 6px;
            color: var(--text-en);
            font-family: Charter, "Source Serif 4", Georgia, "Times New Roman", serif;
            font-size: 0.93em;
            line-height: 1.62;
            text-align: justify;
            hyphens: auto;
            box-shadow: 0 1px 2px rgba(0, 0, 0, 0.02);
        }
        .bilingual-trans {
            position: relative;
            min-width: 0;
            overflow-wrap: break-word;
            margin: 0;
            padding: 10px 14px;
            background-color: var(--trans-bg);
            border: 1px solid var(--border-color);
            border-radius: 6px;
            color: var(--text-color);
            font-family: var(--font-zh);
            font-size: 0.96em;
            line-height: 1.66;
            text-align: justify;
            box-shadow: 0 1px 2px rgba(0, 0, 0, 0.02);
        }

        .bilingual-orig p:first-child, .bilingual-trans p:first-child { margin-top: 0; }
        .bilingual-orig p:last-child, .bilingual-trans p:last-child { margin-bottom: 0; }

        /* 消除双语卡片内标题的重复下划线与大间距 */
        .bilingual-pair h1, .bilingual-pair h2, .bilingual-pair h3 {
            border-bottom: none !important;
            margin: 0 0 4px 0 !important;
            padding: 0 !important;
        }
        .bilingual-orig h1, .bilingual-orig h2, .bilingual-orig h3 {
            color: #475569;
            font-family: Georgia, 'Times New Roman', serif;
            font-size: 1.15em;
        }
        .bilingual-trans h1, .bilingual-trans h2, .bilingual-trans h3 {
            color: var(--text-color);
            font-family: var(--font-zh);
            font-size: 1.22em;
        }

        /* 视图模式支持 */
        body.mode-side-by-side .container {
            width: var(--content-width);
            max-width: var(--content-max-width);
            padding: 20px 32px;
        }
        body.mode-stacked .bilingual-pair {
            display: block;
        }
        body.mode-stacked .bilingual-orig {
            margin-bottom: 8px;
        }
        body.mode-stacked .container {
            max-width: 900px;
        }
        body.mode-trans-only .bilingual-orig {
            display: none !important;
        }
        body.mode-trans-only .bilingual-pair {
            display: block;
        }
        body.mode-trans-only .container {
            max-width: 900px;
        }
        body.mode-orig-only .bilingual-trans {
            display: none !important;
        }
        body.mode-orig-only .bilingual-pair {
            display: block;
        }
        body.mode-orig-only .container {
            max-width: 900px;
        }

        /* 出版级学术三线表 (Booktabs) */
        table {
            border-collapse: collapse;
            width: 100%;
            margin: 22px 0;
            font-size: 0.9em;
            border-top: 2px solid var(--text-color);
            border-bottom: 2px solid var(--text-color);
            background: var(--container-bg);
        }
        th {
            border-bottom: 1.2px solid var(--text-color);
            background-color: var(--orig-bg);
            font-weight: 600;
            padding: 9px 12px;
            text-align: center;
        }
        td {
            border-bottom: 1px solid var(--border-color);
            padding: 8px 12px;
            text-align: center;
        }
        tr:last-child td { border-bottom: none; }

        /* 学术定理卡片 */
        blockquote {
            margin: 18px 0;
            padding: 12px 20px;
            background-color: var(--orig-bg);
            border-left: 4px solid var(--accent-color);
            border-radius: 4px;
            color: var(--text-color);
        }

        /* 图片居中与图注 */
        img {
            max-width: 94%;
            height: auto;
            display: block;
            margin: 18px auto;
            border-radius: 6px;
            box-shadow: 0 2px 10px rgba(0,0,0,0.06);
        }

        pre {
            background-color: var(--orig-bg);
            border: 1px solid var(--border-color);
            border-radius: 6px;
            padding: 12px 16px;
            overflow-x: auto;
            font-size: 0.9em;
            line-height: 1.5;
        }
        code {
            font-family: "JetBrains Mono", Consolas, monospace;
            font-size: 0.9em;
        }
        .hl-kw { color: #7c3aed; font-weight: 600; }
        .hl-str { color: #059669; }
        .hl-cmt { color: #64748b; font-style: italic; }
        .hl-num { color: #d97706; }
        body.theme-dark .hl-kw { color: #c084fc; }
        body.theme-dark .hl-str { color: #34d399; }
        body.theme-dark .hl-cmt { color: #94a3b8; }
        body.theme-dark .hl-num { color: #fbbf24; }

        .math-block-container {
            margin: 1.2em 0;
            overflow-x: visible !important;
            text-align: center;
        }
        .katex-display {
            overflow-x: visible !important;
            overflow-y: hidden;
            font-size: 0.95em !important;
            margin: 0.6em 0 !important;
        }

        @media (max-width: 960px) {
            .bilingual-pair {
                grid-template-columns: 1fr !important;
                gap: 10px;
            }
            .container {
                max-width: 100% !important;
                padding: 16px !important;
                margin: 0 !important;
                border-radius: 0 !important;
            }
            .toolbar-title {
                display: none;
            }
        }

        /* 浮动大纲目录 (TOC) */
        .toc-toggle {
            position: fixed;
            left: 16px;
            bottom: 24px;
            z-index: 1001;
            padding: 7px 12px;
            border-radius: 999px;
            border: 1px solid var(--border-color);
            background: var(--container-bg);
            color: var(--text-color);
            font-size: 12px;
            font-weight: 600;
            cursor: pointer;
            box-shadow: 0 4px 14px rgba(0, 0, 0, 0.10);
            display: none;
        }
        .toc-toggle:hover {
            border-color: var(--accent-color);
            color: var(--accent-color);
        }
        .toc-drawer {
            position: fixed;
            left: 16px;
            bottom: 64px;
            width: 270px;
            max-height: 65vh;
            overflow-y: auto;
            z-index: 1001;
            padding: 12px 14px;
            border-radius: 10px;
            border: 1px solid var(--border-color);
            background: var(--container-bg);
            box-shadow: 0 8px 28px rgba(0, 0, 0, 0.14);
            display: none;
            font-size: 12.5px;
            line-height: 1.5;
        }
        .toc-drawer.open { display: block; }
        .toc-drawer-title {
            font-weight: 700;
            margin-bottom: 8px;
            padding-bottom: 6px;
            border-bottom: 1px solid var(--border-color);
            color: var(--text-color);
        }
        .toc-item {
            display: block;
            color: var(--text-en);
            text-decoration: none;
            padding: 3px 4px;
            border-radius: 4px;
            white-space: nowrap;
            overflow: hidden;
            text-overflow: ellipsis;
        }
        .toc-item:hover {
            background: var(--card-hover);
            color: var(--accent-color);
        }
        .toc-item.toc-h2 { padding-left: 12px; }
        .toc-item.toc-h3 { padding-left: 24px; font-size: 11.8px; opacity: 0.88; }

        @media print {
            body { background: #fff !important; }
            .toolbar, .toc-toggle, .toc-drawer { display: none !important; }
            .container {
                max-width: 100% !important;
                padding: 0 !important;
                margin: 0 !important;
                box-shadow: none !important;
            }
            @page {
                size: A4;
                margin: 18mm 15mm 18mm 15mm;
            }
            p, .bilingual-orig, .bilingual-trans {
                orphans: 3;
                widows: 3;
            }
            .bilingual-pair {
                grid-template-columns: 1fr 1fr;
                gap: 14px;
                margin: 6px 0;
                padding: 0;
            }
            .bilingual-orig, .bilingual-trans {
                box-shadow: none !important;
                background: transparent !important;
                border: none !important;
                border-left: 2px solid #cbd5e1 !important;
                border-radius: 0 !important;
                padding: 4px 10px;
            }
            .bilingual-trans {
                border-left-color: #2563eb !important;
            }
            table, blockquote, img, pre, .math-block-container {
                page-break-inside: avoid;
                break-inside: avoid;
            }
            h1, h2, h3, h4 {
                page-break-after: avoid;
                break-after: avoid;
            }
        }
    </style>
</head>
<body class="mode-side-by-side">
    <div class="toolbar" id="toolbar" style="display:none;">
        <div class="toolbar-title">__TITLE__</div>
        <div class="toolbar-controls">
            <select class="toolbar-select" id="view-mode-select" onchange="setViewMode(this.value)" title="切换阅读模式 (快捷键 M)">
                <option value="side-by-side">📖 左右分栏</option>
                <option value="stacked">📄 逐段流式</option>
                <option value="trans-only">🇨🇳 仅看译文</option>
                <option value="orig-only">🇬🇧 仅看原文</option>
            </select>
            <div class="settings-wrap" id="settings-wrap">
                <button class="btn-tool settings-btn" id="settings-toggle" onclick="toggleSettings(event)" title="排版与主题设置">Aa 排版 ▾</button>
                <div class="settings-popover" id="settings-popover" onclick="event.stopPropagation()">
                    <div class="settings-row">
                        <span class="settings-label">主题</span>
                        <div class="btn-group">
                            <button class="btn-tool active" id="theme-btn-light" onclick="setTheme('light')" title="浅色明亮">☀️</button>
                            <button class="btn-tool" id="theme-btn-sepia" onclick="setTheme('sepia')" title="羊皮纸护眼">📜</button>
                            <button class="btn-tool" id="theme-btn-dark" onclick="setTheme('dark')" title="深色夜间">🌙</button>
                        </div>
                    </div>
                    <div class="settings-row">
                        <span class="settings-label">字号</span>
                        <div class="btn-group">
                            <button class="btn-tool" onclick="changeFontSize(-0.5)" title="缩小字号">－</button>
                            <span id="font-size-label" class="settings-val">14.5px</span>
                            <button class="btn-tool" onclick="changeFontSize(0.5)" title="放大字号">＋</button>
                        </div>
                    </div>
                    <div class="settings-row">
                        <span class="settings-label">版宽</span>
                        <div class="btn-group">
                            <button class="btn-tool" onclick="changeContentWidth(-5)" title="缩减页面版心宽度">－</button>
                            <span id="width-label" class="settings-val">95%</span>
                            <button class="btn-tool" onclick="changeContentWidth(5)" title="增加页面版心宽度">＋</button>
                        </div>
                    </div>
                </div>
            </div>
        </div>
    </div>
    <div class="container" id="content"></div>
    <button class="toc-toggle" id="toc-toggle" onclick="toggleToc()">📑 目录</button>
    <nav class="toc-drawer" id="toc-drawer">
        <div class="toc-drawer-title">📑 文档大纲</div>
        <div id="toc-list"></div>
    </nav>
    <script id="raw-markdown" type="application/json">__RAW_MD_PLACEHOLDER__</script>
    <script>
        let currentFontSize = 14.5;
        let currentContentWidth = 95;

        const VIEW_MODES = ['side-by-side', 'stacked', 'trans-only', 'orig-only'];

        function setViewMode(mode) {
            if (!VIEW_MODES.includes(mode)) mode = 'side-by-side';
            const currentTheme = document.body.className.match(/theme-\\w+/)?.[0] || '';
            document.body.className = `mode-${mode} ${currentTheme}`.trim();
            const sel = document.getElementById('view-mode-select');
            if (sel && sel.value !== mode) sel.value = mode;
            if (typeof window._syncTocLanguage === 'function') window._syncTocLanguage(mode);
            try { localStorage.setItem('academic_view_mode', mode); } catch(e){}
        }

        function setTheme(theme) {
            if (!['light', 'sepia', 'dark'].includes(theme)) theme = 'light';
            const currentMode = document.body.className.match(/mode-[\\w-]+/)?.[0] || 'mode-side-by-side';
            if (theme === 'light') {
                document.body.className = currentMode;
            } else {
                document.body.className = `${currentMode} theme-${theme}`.trim();
            }
            ['light', 'sepia', 'dark'].forEach(t => {
                document.getElementById(`theme-btn-${t}`)?.classList.toggle('active', t === theme);
            });
            try { localStorage.setItem('academic_theme', theme); } catch(e){}
        }

        function toggleSettings(e) {
            if (e) e.stopPropagation();
            document.getElementById('settings-popover')?.classList.toggle('open');
        }

        document.addEventListener('click', (e) => {
            const wrap = document.getElementById('settings-wrap');
            const pop = document.getElementById('settings-popover');
            if (pop && pop.classList.contains('open') && wrap && !wrap.contains(e.target)) {
                pop.classList.remove('open');
            }
        });

        document.addEventListener('keydown', (e) => {
            const tag = (e.target && e.target.tagName) || '';
            if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || e.ctrlKey || e.metaKey || e.altKey) return;
            if (e.key === 'm' || e.key === 'M') {
                const sel = document.getElementById('view-mode-select');
                if (sel && document.getElementById('toolbar')?.style.display !== 'none') {
                    const nextIdx = (VIEW_MODES.indexOf(sel.value) + 1) % VIEW_MODES.length;
                    setViewMode(VIEW_MODES[nextIdx]);
                }
            } else if (e.key === 't' || e.key === 'T') {
                if (document.getElementById('toc-toggle')?.style.display !== 'none') {
                    toggleToc();
                }
            } else if (e.key === 'Escape') {
                document.getElementById('settings-popover')?.classList.remove('open');
                document.getElementById('toc-drawer')?.classList.remove('open');
            }
        });

        function changeFontSize(delta) {
            currentFontSize = Math.max(12, Math.min(22, Math.round((currentFontSize + delta) * 10) / 10));
            document.documentElement.style.setProperty('--base-font-size', `${currentFontSize}px`);
            const label = document.getElementById('font-size-label');
            if (label) label.textContent = `${currentFontSize}px`;
            try { localStorage.setItem('academic_font_size', currentFontSize); } catch(e){}
        }

        function changeContentWidth(delta) {
            currentContentWidth = Math.max(65, Math.min(100, currentContentWidth + delta));
            document.documentElement.style.setProperty('--content-width', `${currentContentWidth}%`);
            document.documentElement.style.setProperty('--content-max-width', currentContentWidth >= 98 ? '100%' : '1680px');
            const label = document.getElementById('width-label');
            if (label) label.textContent = `${currentContentWidth}%`;
            try { localStorage.setItem('academic_content_width', currentContentWidth); } catch(e){}
        }

        document.addEventListener('DOMContentLoaded', () => {
            const raw = JSON.parse(document.getElementById('raw-markdown').textContent);
            const codeTokens = [];
            const mathTokens = [];
            let processed = raw;

            // 0. 保护代码块与行内代码，防止其中的 $HOME / $100 / _ 被误认为公式
            processed = processed.replace(/```[\\s\\S]*?```/g, (m) => {
                const id = `CODEBLOCK${codeTokens.length}ZZZ`;
                codeTokens.push(m);
                return id;
            });
            processed = processed.replace(/`[^`\\n]+`/g, (m) => {
                const id = `CODEINLINE${codeTokens.length}ZZZ`;
                codeTokens.push(m);
                return id;
            });

            // 1. 保护独立 $$...$$ 与 \\[...\\]
            const _renderDisplayMath = (code) => {
                const id = `MATHBLOCK${mathTokens.length}ZZZ`;
                try {
                    const rendered = katex.renderToString(code.trim(), { displayMode: true, throwOnError: false });
                    mathTokens.push(`<div class="math-block-container">${rendered}</div>`);
                } catch(e) {
                    mathTokens.push(`<div class="math-block-container">$$${code}$$</div>`);
                }
                return id;
            };
            processed = processed.replace(/\\$\\$([\\s\\S]*?)\\$\\$/g, (m, code) => _renderDisplayMath(code));
            processed = processed.replace(/\\\\\\[([\\s\\S]*?)\\\\\\]/g, (m, code) => _renderDisplayMath(code));

            // 2. 保护行内 $...$ 与 \\(...\\) (必须在裸 LaTeX 环境之前，避免内部 \begin{pmatrix} 被提前截断；忽略转义美元符)
            const _renderInlineMath = (code) => {
                const simplified = code.replace(/\\\\begin\\{array\\}\\s*\\{[ \\t]*[rcl][ \\t]*\\}\\s*\\{([\\s\\S]*?)\\}\\s*\\\\end\\{array\\}/, '$1');
                const id = `MATHINLINE${mathTokens.length}ZZZ`;
                try {
                    const rendered = katex.renderToString(simplified.trim(), { displayMode: false, throwOnError: false });
                    mathTokens.push(rendered);
                } catch(e) {
                    mathTokens.push(`$${code}$`);
                }
                return id;
            };
            processed = processed.replace(/(?<!\\\\)(?<!\\$)\\$([^\\$\\n]+?)(?<!\\\\)\\$(?!\\$)/g, (m, code) => _renderInlineMath(code));
            processed = processed.replace(/\\\\\\(([^\\n\\r]*?)\\\\\\)/g, (m, code) => _renderInlineMath(code));

            // 保护未包裹定界符的裸 LaTeX 数学环境 (如未加 $ 的 \\begin{array} ... \\end{array})
            processed = processed.replace(/(?<!\\$)\\\\begin\\{(aligned|array|matrix|pmatrix|bmatrix|vmatrix|cases|gather|equation\\*?)\\}([\\s\\S]*?)\\\\end\\{\\1\\}(?!\\$)/g, (m) => {
                // 简化冗余单格 array: \\begin{array}{r}{\\sigma(x)=...}\\end{array} -> \\sigma(x)=...
                const simplified = m.replace(/\\\\begin\\{array\\}\\s*\\{[ \\t]*[rcl][ \\t]*\\}\\s*\\{([\\s\\S]*?)\\}\\s*\\\\end\\{array\\}/, '$1');
                const id = `MATHINLINE${mathTokens.length}ZZZ`;
                try {
                    const rendered = katex.renderToString(simplified.trim(), { displayMode: false, throwOnError: false });
                    mathTokens.push(rendered);
                } catch(e) {
                    try {
                        const rendered = katex.renderToString(m.trim(), { displayMode: false, throwOnError: false });
                        mathTokens.push(rendered);
                    } catch(e2) {
                        mathTokens.push(`$${m}$`);
                    }
                }
                return id;
            });

            // 在 marked 解析前还原代码块，由 marked 原生高亮渲染
            processed = processed.replace(/CODE(BLOCK|INLINE)(\\d+)ZZZ/g, (m, type, idx) => {
                return codeTokens[parseInt(idx)] || m;
            });

            let html = marked.parse(processed);
            html = html.replace(/MATH(BLOCK|INLINE)(\\d+)ZZZ/g, (m, type, idx) => {
                return mathTokens[parseInt(idx)] || m;
            });

            const contentEl = document.getElementById('content');
            contentEl.innerHTML = html;

            // 自动检测双语元素
            const hasBilingual = contentEl.querySelector('.bilingual-pair, .bilingual-orig');
            if (hasBilingual) {
                document.getElementById('toolbar').style.display = 'flex';

                // 兼容：若存在未包裹在 .bilingual-pair 内的 .bilingual-orig，自动与后续兄弟节点成对封装
                const rawOrigs = Array.from(contentEl.querySelectorAll('.bilingual-orig'));
                rawOrigs.forEach(orig => {
                    if (!orig.closest('.bilingual-pair')) {
                        const nextEl = orig.nextElementSibling;
                        if (nextEl && !nextEl.classList.contains('bilingual-orig')) {
                            const pair = document.createElement('div');
                            pair.className = 'bilingual-pair';

                            const colLeft = document.createElement('div');
                            colLeft.className = 'bilingual-col bilingual-orig';
                            colLeft.innerHTML = orig.innerHTML;

                            const colRight = document.createElement('div');
                            colRight.className = 'bilingual-col bilingual-trans';
                            colRight.innerHTML = nextEl.outerHTML;

                            pair.appendChild(colLeft);
                            pair.appendChild(colRight);

                            orig.parentNode.insertBefore(pair, orig);
                            orig.remove();
                            nextEl.remove();
                        }
                    }
                });
                // 恢复用户持久化偏好
                try {
                    const savedMode = localStorage.getItem('academic_view_mode');
                    if (savedMode) setViewMode(savedMode);

                    const savedTheme = localStorage.getItem('academic_theme');
                    if (savedTheme) setTheme(savedTheme);

                    const savedSize = parseFloat(localStorage.getItem('academic_font_size'));
                    if (savedSize && !isNaN(savedSize)) {
                        currentFontSize = savedSize;
                        document.documentElement.style.setProperty('--base-font-size', `${currentFontSize}px`);
                        const label = document.getElementById('font-size-label');
                        if (label) label.textContent = `${currentFontSize}px`;
                    }

                    const savedWidth = parseFloat(localStorage.getItem('academic_content_width'));
                    if (savedWidth && !isNaN(savedWidth)) {
                        currentContentWidth = savedWidth;
                        document.documentElement.style.setProperty('--content-width', `${currentContentWidth}%`);
                        document.documentElement.style.setProperty('--content-max-width', currentContentWidth >= 98 ? '100%' : '1680px');
                        const label = document.getElementById('width-label');
                        if (label) label.textContent = `${currentContentWidth}%`;
                    }
                } catch(e) {}
            } else {
                document.body.className = '';
            }

            function fitWideMath() {
                const containers = document.querySelectorAll('.math-block-container');
                containers.forEach(c => {
                    const katexDisp = c.querySelector('.katex-display');
                    if (!katexDisp) return;
                    katexDisp.style.fontSize = '';
                    const maxW = c.clientWidth;
                    const scrollW = katexDisp.scrollWidth;
                    if (maxW > 0 && scrollW > maxW) {
                        const ratio = Math.max(0.55, (maxW / scrollW) * 0.94);
                        katexDisp.style.setProperty('font-size', `${ratio.toFixed(3)}em`, 'important');
                    }
                });
            }
            fitWideMath();
            window.addEventListener('resize', fitWideMath);
            window.addEventListener('beforeprint', fitWideMath);

            // 轻量级离线代码块语法高亮 (无外部 CDN 依赖)
            function highlightCodeBlocks() {
                const kwRe = /\\b(def|class|return|import|from|as|if|elif|else|for|while|in|not|and|or|try|except|with|lambda|yield|async|await|True|False|None|const|let|var|function|export|public|private|struct|template|typename|int|float|double|void|bool|auto|echo|fi|then|do|done)\\b/g;
                contentEl.querySelectorAll('pre code').forEach(block => {
                    let src = block.textContent || '';
                    const esc = s => s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
                    const tokens = [];
                    src = src.replace(/(#[^\\n]*|\\/\\/[^\\n]*|"(?:\\\\.|[^"\\\\])*"|'(?:\\\\.|[^'\\\\])*')/g, (m) => {
                        const cls = (m.startsWith('#') || m.startsWith('//')) ? 'hl-cmt' : 'hl-str';
                        const id = `HLTOK${tokens.length}ZZZ`;
                        tokens.push(`<span class="${cls}">${esc(m)}</span>`);
                        return id;
                    });
                    let out = esc(src);
                    out = out.replace(kwRe, '<span class="hl-kw">$1</span>');
                    out = out.replace(/\\b(\\d+(?:\\.\\d+)?)\\b/g, '<span class="hl-num">$1</span>');
                    out = out.replace(/HLTOK(\\d+)ZZZ/g, (_, i) => tokens[parseInt(i)] || '');
                    block.innerHTML = out;
                });
            }
            highlightCodeBlocks();

            // 自动构建浮动大纲目录 (TOC)：双语卡片内自动去重，随阅读模式切换中/英文标题与锚点
            const headings = Array.from(contentEl.querySelectorAll('h1, h2, h3'));
            const tocList = document.getElementById('toc-list');
            const tocToggle = document.getElementById('toc-toggle');
            const tocItems = [];
            if (headings.length >= 2 && tocList && tocToggle) {
                headings.forEach((h, idx) => {
                    if (!h.id) h.id = `heading-${idx}`;
                    const origCol = h.closest('.bilingual-orig');
                    const pairEl = h.closest('.bilingual-pair');
                    if (origCol && pairEl && pairEl.querySelector('.bilingual-trans h1, .bilingual-trans h2, .bilingual-trans h3')) {
                        return;
                    }
                    const transCol = h.closest('.bilingual-trans');
                    const origSibling = (transCol && pairEl) ? pairEl.querySelector('.bilingual-orig h1, .bilingual-orig h2, .bilingual-orig h3') : null;
                    if (origSibling && !origSibling.id) origSibling.id = `${h.id}-orig`;

                    const a = document.createElement('a');
                    a.href = `#${h.id}`;
                    a.className = `toc-item toc-${h.tagName.toLowerCase()}`;
                    a.dataset.transTitle = h.textContent.trim();
                    a.dataset.transId = h.id;
                    a.dataset.origTitle = origSibling ? origSibling.textContent.trim() : a.dataset.transTitle;
                    a.dataset.origId = origSibling ? origSibling.id : h.id;
                    a.textContent = document.body.classList.contains('mode-orig-only') ? a.dataset.origTitle : a.dataset.transTitle;
                    a.onclick = () => {
                        if (window.innerWidth < 1100) document.getElementById('toc-drawer')?.classList.remove('open');
                    };
                    tocList.appendChild(a);
                    tocItems.push(a);
                });
                if (tocItems.length >= 2) tocToggle.style.display = 'inline-flex';
            }

            window._syncTocLanguage = (mode) => {
                const useOrig = mode === 'orig-only';
                tocItems.forEach(a => {
                    a.textContent = useOrig ? (a.dataset.origTitle || a.textContent) : (a.dataset.transTitle || a.textContent);
                    a.href = `#${useOrig ? (a.dataset.origId || '') : (a.dataset.transId || '')}`;
                });
            };
        });

        function toggleToc() {
            document.getElementById('toc-drawer')?.classList.toggle('open');
        }
    </script>
</body>
</html>
"""


def _resolve_local_image(img_ref: str, assets_dir: Optional[str]) -> Optional[str]:
    """在 assets_dir 中定位 Markdown 引用的本地插图文件"""
    ref = img_ref.strip().strip('"').strip("'")
    if not ref or ref.startswith(("http://", "https://", "data:")):
        return None
    if os.path.isabs(ref) and os.path.exists(ref):
        return ref
    if assets_dir:
        cand1 = os.path.join(assets_dir, ref)
        if os.path.exists(cand1):
            return cand1
        cand2 = os.path.join(assets_dir, "images", os.path.basename(ref))
        if os.path.exists(cand2):
            return cand2
    return None


def embed_local_images_as_data_uri(markdown_text: str, assets_dir: Optional[str] = None) -> str:
    """
    将 Markdown 中引用的本地插图 (如 MinerU 裁剪的论文图表 ![fig](images/xxx.jpg))
    自动编码为内联 Base64 Data URI，保证导出的独立 HTML 与无头 PDF 永不裂图。
    """
    if not assets_dir or not os.path.exists(assets_dir):
        return markdown_text

    def _to_data_uri(img_path: str) -> str:
        mime, _ = mimetypes.guess_type(img_path)
        mime = mime or "image/png"
        with open(img_path, "rb") as f:
            b64 = base64.b64encode(f.read()).decode("ascii")
        return f"data:{mime};base64,{b64}"

    def _repl_md(m):
        alt, ref = m.group(1), m.group(2)
        resolved = _resolve_local_image(ref, assets_dir)
        if resolved:
            try:
                return f"![{alt}]({_to_data_uri(resolved)})"
            except Exception:
                return m.group(0)
        return m.group(0)

    return re.sub(r'!\[([^\]]*)\]\(([^)]+)\)', _repl_md, markdown_text)


def build_html_template(
    markdown_text: str,
    title: str = "学术讲义",
    assets_dir: Optional[str] = None,
    embed_images: bool = True,
) -> str:
    """
    根据 Markdown 文本构建带有完整 KaTeX 动态渲染与内嵌插图的自包含 HTML 文档
    """
    # 提取 YAML frontmatter 中的 title，并剥离 frontmatter，避免其直接作为正文在顶部渲染
    clean_md = markdown_text
    fm_match = re.match(r'^---\r?\n([\s\S]*?)\r?\n---\r?\n*', markdown_text)
    if fm_match:
        fm_content = fm_match.group(1)
        if title in ("学术讲义", "学术文档", "未命名文档", "BEST-Route", ""):
            t_match = re.search(r'title:\s*["\']?(.*?)["\']?\s*$', fm_content, re.MULTILINE)
            if t_match and t_match.group(1).strip():
                title = t_match.group(1).strip()
        clean_md = markdown_text[fm_match.end():]

    md_ready = embed_local_images_as_data_uri(clean_md, assets_dir) if embed_images else clean_md
    json_str = (
        json.dumps(md_ready, ensure_ascii=False)
        .replace('<', '\\u003c')
        .replace('\u2028', '\\u2028')
        .replace('\u2029', '\\u2029')
    )
    safe_title = _html.escape(title)
    return BASE_HTML_TEMPLATE.replace('__TITLE__', safe_title).replace('__RAW_MD_PLACEHOLDER__', json_str)
