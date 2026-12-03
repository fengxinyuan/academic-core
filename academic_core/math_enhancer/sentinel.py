# -*- coding: utf-8 -*-
"""
工业级数学公式哨兵隔离与双语段落对齐保护模块 (Math Sentinel & Paragraph Anchors)
核心价值：
1. 彻底防止大模型在翻译或排版时篡改公式、破坏下划线、吞噬符号或误译数学变量；
2. 零丢失校验：若大模型漏掉某个占位符，自动检测并兜底找回；
3. 段落对齐锚点 (PARAxZZZ)：支持 1:1 零幻觉英汉/多语对照，既省一半 Token 又保证原文一字不改。
"""

import re
from typing import Tuple, Dict, List, Optional

MATH_TOKEN_RE = re.compile(r'MATH(\d+)ZZZ', re.IGNORECASE)
PARA_ANCHOR_RE = re.compile(r'PARA(\d+)ZZZ', re.IGNORECASE)


def _math_token(counter: int) -> str:
    return f"MATH{counter}ZZZ"


def _para_anchor(counter: int) -> str:
    return f"PARA{counter}ZZZ"


def isolate_math(text: str) -> Tuple[str, Dict[str, str]]:
    """
    【公式物理隔离机制 · 无损版】
    将 LaTeX 块级 ($$...$$) 与行内 ($...$) 公式抽取为 ASCII 哨兵占位符 MATHxZZZ。
    自动保护代码块 (```...``` / `...`) 与转义货币符 (\\$)，防止误隔离。
    返回: (隔离后文本, {占位符: 原始含$定界符的公式})
    """
    tokens: Dict[str, str] = {}
    code_tokens: Dict[str, str] = {}
    counter = 0
    code_counter = 0

    def _mask_code(m):
        nonlocal code_counter
        ck = f"CODEMASK{code_counter}ZZZ"
        code_tokens[ck] = m.group(0)
        code_counter += 1
        return ck

    def repl_block(m):
        nonlocal counter
        key = _math_token(counter)
        tokens[key] = m.group(0)
        counter += 1
        return key

    def repl_inline(m):
        nonlocal counter
        key = _math_token(counter)
        tokens[key] = m.group(0)
        counter += 1
        return key

    # 0. 先保护代码块与行内代码
    t0 = re.sub(r'```[\s\S]*?```', _mask_code, text)
    t0 = re.sub(r'`[^`\n]+`', _mask_code, t0)

    # 1. 先提取块级公式 $$ ... $$ 与 \[ ... \]
    t1 = re.sub(r'\$\$([\s\S]*?)\$\$', repl_block, t0)
    t1 = re.sub(r'\\\[([\s\S]*?)\\\]', repl_block, t1)
    # 2. 再提取行内公式 $ ... $ 与 \( ... \) (忽略转义 \$)
    t2 = re.sub(r'(?<!\\)(?<!\$)\$(?!\$)([^\$\n\r]+?)(?<!\\)(?<!\$)\$(?!\$)', repl_inline, t1)
    t2 = re.sub(r'\\\(([^\n\r]*?)\\\)', repl_inline, t2)

    # 3. 还原代码块占位符
    for ck, cv in code_tokens.items():
        t2 = t2.replace(ck, cv)

    return t2, tokens


def recover_math(text: str, tokens: Dict[str, str]) -> str:
    """
    【公式无损回填】
    将文本中的 MATHxZZZ 占位符精确还原为原始 LaTeX 公式。
    """
    def repl(m):
        key = _math_token(int(m.group(1)))
        return tokens.get(key, m.group(0))

    res = MATH_TOKEN_RE.sub(repl, text)
    for key, math_code in tokens.items():
        if key in res:
            res = res.replace(key, math_code)
    return res


def verify_and_recover_math(translated: str, tokens: Dict[str, str]) -> Tuple[str, int]:
    """
    【定界符零丢失校验与自愈】
    检查模型是否漏掉了某些公式占位符；若有遗漏，自动在末尾兜底补回，保证公式零丢失。
    返回: (已回填补全的译文, 丢失公式数)
    """
    restored = recover_math(translated, tokens)
    present_ids = {int(n) for n in MATH_TOKEN_RE.findall(translated)}

    missing = []
    for key, math_code in tokens.items():
        m = MATH_TOKEN_RE.match(key)
        if m and int(m.group(1)) in present_ids:
            continue
        if math_code in restored:
            continue
        missing.append((key, math_code))

    if missing:
        recovery = "\n\n".join(mc for _, mc in missing)
        restored = restored.rstrip() + "\n\n" + recovery + "\n\n"

    return restored, len(missing)


def formula_fingerprint(latex: str) -> str:
    """计算公式归一化指纹，用于跨系统公式去重与匹配"""
    if not latex:
        return ""
    s = re.sub(r'\s+', '', latex)
    s = s.replace('\\left', '').replace('\\right', '')
    s = s.replace('{', '').replace('}', '')
    return s


def sanitize_and_repair_markdown(text: str) -> str:
    """
    【结构安全清洗】
    1) 剔除空公式块 $$ $$ 与行内空公式 $ $
    2) 保守包裹裸露的 LaTeX 块级矩阵环境 (\\begin{array}, \\begin{pmatrix} 等)
    3) 规范连续空行
    """
    lines = text.split('\n')
    out = []
    i = 0
    in_math = False
    while i < len(lines):
        if lines[i].strip() == '$$':
            if not in_math:
                # 仅在数学块外部检测空公式对 ($$ 紧跟空行后闭合 $$)
                j = i + 1
                while j < len(lines) and lines[j].strip() == '':
                    j += 1
                if j < len(lines) and lines[j].strip() == '$$':
                    i = j + 1
                    continue
                in_math = True
                out.append(lines[i])
            else:
                # 正在数学块内部，当前 $$ 为闭合符，绝不与下一块的起始 $$ 误合并
                in_math = False
                out.append(lines[i])
            i += 1
            continue
        out.append(lines[i])
        i += 1
    text = '\n'.join(out)

    text = re.sub(r'(?<![\$\\])\$[ \t]+\$(?!\$)', '', text)

    def _looks_like_naked_formula(seg: str) -> bool:
        s = seg.strip()
        if not s or '$' in s:
            return False
        if re.search(r'[\u4e00-\u9fa5]', s):
            return False
        if any(env in s for env in ('\\begin{array}', '\\begin{matrix}', '\\begin{pmatrix}', '\\begin{bmatrix}')):
            return True
        if re.search(r'\\left[\[\(\|]', s) and re.search(r'\\right[\]\)\|]', s):
            return True
        return False

    paragraphs = text.split("\n\n")
    wrapped = ["$$\n" + p.strip() + "\n$$" if _looks_like_naked_formula(p) else p for p in paragraphs]
    text = "\n\n".join(wrapped)
    text = re.sub(r'\n{4,}', '\n\n\n', text)
    return text


def split_logical_blocks(text: str) -> List[str]:
    """
    按空行切分逻辑块，同时严格保护代码块 (```...```) 与块级公式 ($$...$$ / \\[...\\]) 内部空行不被误切。
    """
    if not text or not text.strip():
        return []
    raw_lines = text.splitlines()
    blocks: List[str] = []
    buf: List[str] = []
    in_code = False
    in_math = False

    for line in raw_lines:
        stripped = line.strip()
        if stripped.startswith("```"):
            in_code = not in_code
        elif not in_code:
            if stripped == "$$" or stripped == r"\[":
                in_math = not in_math
            elif stripped == r"\]" and in_math:
                in_math = False

        if stripped == "" and not in_code and not in_math:
            if buf:
                blk = "\n".join(buf).strip()
                if blk:
                    blocks.append(blk)
                buf = []
        else:
            buf.append(line)

    if buf:
        blk = "\n".join(buf).strip()
        if blk:
            blocks.append(blk)

    return blocks


def merge_fragmented_blocks(blocks: List[str], max_short_merge_chars: int = 900) -> List[str]:
    """
    智能合并碎片化逻辑块，避免双语对照模式下出现过多零散单行卡片：
    1. 修复 MinerU 跨栏/分页导致的句子中段断裂（前块无句末标点且后块以小写字母续接，或前块以介词/连词结尾）；
    2. 将章节标题（# / ## / ###）与其紧随的首段正文合并为同一对照单元（支持常规长段 <= 2400 字符）；
    3. 将论文顶部短块（页眉、标题、作者、单位、版权）、引言署名（<= 120 字符）及连续短列表项合并为紧凑语义块。
    """
    if not blocks:
        return []

    def _is_struct(b: str) -> bool:
        s = b.strip()
        if not s or s in ("---", "***", "___"):
            return True
        if s.startswith("$$") and s.endswith("$$"):
            return True
        if re.match(r'^!\[[^\]]*\]\([^)]+\)$', s):
            return True
        if s.startswith('<div class="page-marker"') or s.startswith("<table"):
            return True
        return False

    def _is_heading(b: str) -> bool:
        s = b.strip()
        return "\n" not in s and bool(re.match(r'^#{1,6}\s+\S', s))

    def _is_bullet(b: str) -> bool:
        s = b.strip()
        return bool(re.match(r'^(?:[-*+•]\s|\d+\.\s)', s))

    def _is_plain_prose(b: str) -> bool:
        s = b.strip()
        if _is_struct(s) or _is_heading(s):
            return False
        if re.match(r'^(?:[-*+•]\s|\d+\.\s|>\s|```)', s):
            return False
        return True

    _TRAILING_CONNECTOR_RE = re.compile(
        r'(?:^|\s)(?:for|of|in|to|and|or|the|a|an|with|by|from|as|on|at|into|that|which|where|when|via|using)$',
        re.IGNORECASE,
    )

    def _is_mid_sentence(cur: str, nxt: str) -> bool:
        if not (_is_plain_prose(cur) and _is_plain_prose(nxt)):
            return False
        c_end = cur.rstrip()
        n_start = nxt.lstrip()
        if not c_end or not n_start:
            return False
        if c_end[-1] in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ," and re.match(r'^[a-z(]', n_start):
            return True
        if _TRAILING_CONNECTOR_RE.search(c_end) and not re.match(r'^(?:Abstract|Keywords|Introduction|Conclusion)\b', n_start):
            return True
        return False

    # Pass 1: 先修复跨页/跨栏断句续接，避免残缺半句被后续短块规则误合并
    healed: List[str] = []
    idx = 0
    while idx < len(blocks):
        cur = blocks[idx]
        while idx + 1 < len(blocks) and _is_mid_sentence(cur, blocks[idx + 1]):
            cur = f"{cur.rstrip()} {blocks[idx + 1].lstrip()}"
            idx += 1
        healed.append(cur)
        idx += 1

    # Pass 2: 合并碎片化头部、标题与短块
    merged: List[str] = []
    i = 0
    while i < len(healed):
        cur = healed[i]
        if _is_struct(cur):
            merged.append(cur)
            i += 1
            continue

        while i + 1 < len(healed):
            nxt = healed[i + 1]
            if _is_struct(nxt):
                break
            # 1. 论文顶部极短标签（如 REVIEW ARTICLE）与主标题合并
            if len(cur) <= 80 and not _is_heading(cur) and nxt.strip().startswith("# ") and len(cur) + len(nxt) <= max_short_merge_chars:
                cur = f"{cur}\n\n{nxt}"
                i += 1
                continue
            # 2. 标题附着到紧随的正文/作者块（支持常规学术长段落）
            if _is_heading(cur) and not _is_heading(nxt) and len(cur) + len(nxt) <= 2400:
                cur = f"{cur}\n\n{nxt}"
                i += 1
                continue
            # 3. 紧随其后的极短署名/版权/标签（非完整长句）合并到当前块
            if not _is_heading(nxt) and len(nxt) <= 120 and (len(nxt) <= 45 or not nxt.strip().endswith((".", "。", "!", "！", "?", "？"))) and len(cur) + len(nxt) <= 1200:
                cur = f"{cur}\n\n{nxt}"
                i += 1
                continue
            # 4. 连续短非完整句块合并（如论文头部的标题+作者+单位，或连续短子条目）
            if len(cur) <= 450 and not _is_heading(nxt) and len(nxt) <= 260 and not nxt.strip().endswith((".", "。", "!", "！", "?", "？")) and len(cur) + len(nxt) <= max_short_merge_chars:
                cur = f"{cur}\n\n{nxt}"
                i += 1
                continue
            # 5. 连续中等长度列表子项合并（总长 <= 900）
            if _is_bullet(cur) and _is_bullet(nxt) and len(cur) + len(nxt) <= 900:
                cur = f"{cur}\n\n{nxt}"
                i += 1
                continue
            break

        merged.append(cur)
        i += 1

    return merged


def inject_paragraph_anchors(text: str, blocks: Optional[List[str]] = None) -> Tuple[str, List[str]]:
    """
    【双语对齐锚点注入】
    在每个原文段落（安全切分的逻辑块，或已合并的逻辑块列表）前插入 ASCII 锚点 PARAxZZZ。
    返回: (带锚点文本, 原文非空段落列表)
    """
    if blocks is None:
        blocks = split_logical_blocks(text)
    out = [f"{_para_anchor(idx)}\n{blk}" for idx, blk in enumerate(blocks)]
    return "\n\n".join(out), blocks


def split_by_paragraph_anchors(text: str, expected: int) -> Optional[List[str]]:
    """
    【按对齐锚点切分译文】
    若恢复出的段数与 expected 完全一致则返回 List[str]，否则返回 None 交由上层降级。
    """
    if expected <= 0:
        return None

    matches = list(PARA_ANCHOR_RE.finditer(text))
    if not matches:
        return None

    segments: Dict[int, str] = {}
    for idx, m in enumerate(matches):
        tid = int(m.group(1))
        start = m.end()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(text)
        seg = text[start:end].strip()
        if tid not in segments:
            segments[tid] = seg

    if set(segments.keys()) != set(range(expected)):
        return None

    return [segments[i] for i in range(expected)]


def align_by_paragraph_anchors(text: str, orig_blocks: List[str]) -> Optional[List[Tuple[str, str]]]:
    """
    【容错型段落锚点对齐】
    在 split_by_paragraph_anchors 基础上支持局部缺失锚点容错：
    - 若全部锚点完整，返回 1:1 [(orig_i, trans_i), ...]
    - 若仅个别锚点被模型合并/遗漏，仅将缺失锚点与前一个有效锚点局部合并，其余段落仍保持 1:1 对齐
    - 若完全未找到有效锚点，返回 None 交由上层块级降级
    """
    expected = len(orig_blocks)
    if expected <= 0:
        return None

    matches = list(PARA_ANCHOR_RE.finditer(text))
    if not matches:
        return None

    segments: Dict[int, str] = {}
    for idx, m in enumerate(matches):
        tid = int(m.group(1))
        if not (0 <= tid < expected):
            continue
        start = m.end()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(text)
        seg = text[start:end].strip()
        if tid not in segments:
            segments[tid] = seg

    if not segments:
        return None

    if set(segments.keys()) == set(range(expected)):
        return [(orig_blocks[i], segments[i]) for i in range(expected)]

    # 局部容错合并：按有序出现的锚点切分 orig_blocks 区间
    present_ids = sorted(segments.keys())
    pairs: List[Tuple[str, str]] = []
    if present_ids[0] > 0:
        # 开头有缺失锚点时，将 0..present_ids[0] 合并到第一个有效锚点
        merged_orig = "\n\n".join(orig_blocks[: present_ids[0] + 1])
        pairs.append((merged_orig, segments[present_ids[0]]))
        start_pos = 1
    else:
        start_pos = 0

    for idx in range(start_pos, len(present_ids)):
        cur_id = present_ids[idx]
        next_id = present_ids[idx + 1] if idx + 1 < len(present_ids) else expected
        merged_orig = "\n\n".join(orig_blocks[cur_id:next_id])
        pairs.append((merged_orig, segments[cur_id]))

    return pairs


def strip_paragraph_anchors(text: str) -> str:
    """移除残留的 PARAxZZZ 锚点"""
    text = PARA_ANCHOR_RE.sub("", text)
    text = re.sub(r'\n{3,}', '\n\n', text)
    return text.strip()
