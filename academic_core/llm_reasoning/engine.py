# -*- coding: utf-8 -*-
"""
学术语义大模型推理与长文翻译中枢 (Academic LLM Engine)
支持：
- 多服务商：Qwen (DashScope) / DeepSeek / OpenAI (含自定义 base_url: OpenRouter, OneAPI, Ollama, vLLM) / Gemini / Mock
- 长文档智能分块 + 多线程并发 + 输出截断自动折半重试
- 数学公式物理哨兵隔离 (Math Sentinel) 防篡改、零幻觉
- 1:1 段落锚点精准双语对照 (PARAxZZZ)
"""

import os
import re
import time
import json
import random
import hashlib
import logging
import threading
import requests
from typing import Optional, List, Dict, Tuple
from concurrent.futures import ThreadPoolExecutor

from academic_core.config import (
    DASHSCOPE_API_KEY,
    DEEPSEEK_API_KEY,
    OPENAI_API_KEY,
    OPENAI_BASE_URL,
    GEMINI_API_KEY,
)
from academic_core.llm_reasoning.prompts import get_task_prompt
from academic_core.llm_reasoning.glossary import GlossaryManager
from academic_core.math_enhancer.sentinel import (
    isolate_math,
    verify_and_recover_math,
    split_logical_blocks,
    merge_fragmented_blocks,
    inject_paragraph_anchors,
    align_by_paragraph_anchors,
    strip_paragraph_anchors,
)

logger = logging.getLogger("academic_core.llm")

_NON_RETRYABLE_STATUS = {400, 401, 402, 403, 404}


class LLMTruncatedError(RuntimeError):
    """模型输出因长度限制被截断，触发自动折半分块重试"""


def _is_pure_structural_block(block: str) -> bool:
    """判断是否为纯公式、纯图片或纯分隔符块（双语模式下无需重复展示两次）"""
    s = block.strip()
    if not s:
        return True
    if s in ("---", "***", "___"):
        return True
    if s.startswith("$$") and s.endswith("$$"):
        return True
    if re.match(r'^!\[[^\]]*\]\([^)]+\)$', s):
        return True
    if re.match(r'^<div class="page-marker"', s):
        return True
    return False


class AcademicLLMEngine:
    def __init__(
        self,
        provider: str = "dashscope",
        model: str = "qwen-plus",
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        max_chunk_chars: int = 5000,
        max_workers: int = 4,
        chunk_cache_dir: str = "cache_chunks",
    ):
        self.provider = provider.lower().strip()
        self.model = model
        self.max_chunk_chars = max(1000, int(max_chunk_chars))
        self.max_workers = max(1, int(max_workers))
        self.chunk_cache_dir = chunk_cache_dir
        self._thread_local = threading.local()

        if self.provider in ("mock", "test"):
            self.api_url = ""
            self.api_key = "mock-key"
        elif self.provider == "dashscope":
            root = (base_url or "https://dashscope.aliyuncs.com/compatible-mode/v1").rstrip("/")
            self.api_url = f"{root}/chat/completions"
            self.api_key = api_key or DASHSCOPE_API_KEY or os.environ.get("DASHSCOPE_API_KEY", "")
        elif self.provider == "deepseek":
            root = (base_url or "https://api.deepseek.com/v1").rstrip("/")
            self.api_url = f"{root}/chat/completions"
            self.api_key = api_key or DEEPSEEK_API_KEY or os.environ.get("DEEPSEEK_API_KEY", "")
        elif self.provider == "openai":
            root = (base_url or OPENAI_BASE_URL or "https://api.openai.com/v1").rstrip("/")
            self.api_url = root if root.endswith("/chat/completions") else f"{root}/chat/completions"
            self.api_key = api_key or OPENAI_API_KEY or os.environ.get("OPENAI_API_KEY", "")
        elif self.provider == "gemini":
            self.api_url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent"
            self.api_key = api_key or GEMINI_API_KEY or os.environ.get("GEMINI_API_KEY", "")
        else:
            raise ValueError(f"未知的 LLM Provider: {provider} (支持: dashscope, deepseek, openai, gemini, mock)")

    @staticmethod
    def _split_into_chunks(text: str, max_chars: int = 5000) -> List[str]:
        """
        按自然段落安全切分长文档，确保不截断代码块 (```) 与块级公式 ($$)
        """
        text = text.strip()
        if len(text) <= max_chars:
            return [text] if text else []

        # 将文本按空行切分为逻辑块，同时保护多行代码块与 $$ 块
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
                    blocks.append("\n".join(buf))
                    buf = []
            else:
                buf.append(line)
        if buf:
            blocks.append("\n".join(buf))

        chunks: List[str] = []
        cur_blocks: List[str] = []
        cur_len = 0

        for blk in blocks:
            blk_len = len(blk) + 2
            if cur_blocks and (cur_len + blk_len > max_chars):
                chunks.append("\n\n".join(cur_blocks))
                cur_blocks = [blk]
                cur_len = blk_len
            else:
                cur_blocks.append(blk)
                cur_len += blk_len

        if cur_blocks:
            chunks.append("\n\n".join(cur_blocks))

        return chunks

    def _get_session(self) -> requests.Session:
        """线程级 HTTP 连接池复用"""
        sess = getattr(self._thread_local, "session", None)
        if sess is None:
            sess = requests.Session()
            self._thread_local.session = sess
        return sess

    @staticmethod
    def _compute_backoff(attempt: int, resp: Optional[requests.Response] = None) -> float:
        if resp is not None:
            retry_after = resp.headers.get("Retry-After")
            if retry_after:
                try:
                    return min(60.0, max(1.0, float(retry_after)))
                except ValueError:
                    pass
        return min(30.0, (2 ** attempt) * 2.0 + random.uniform(0.2, 1.5))

    def _call_llm_raw(self, system_prompt: str, user_text: str) -> str:
        """执行单次大模型请求（连接池复用 + 429/503 指数退避重试 + 截断检测）"""
        if not self.api_key:
            raise ValueError(f"未配置 {self.provider} 的 API 密钥，请在 .env 或环境变量中设置！")

        session = self._get_session()
        max_attempts = 4

        if self.provider == "gemini":
            url = f"{self.api_url}?key={self.api_key}"
            payload = {
                "contents": [{"parts": [{"text": f"{system_prompt}\n\n{user_text}"}]}],
                "generationConfig": {"temperature": 0.1},
            }
            for attempt in range(max_attempts):
                try:
                    resp = session.post(url, json=payload, timeout=(15, 150))
                    if resp.status_code == 200:
                        data = resp.json()
                        cand = (data.get("candidates") or [{}])[0]
                        if cand.get("finishReason") == "MAX_TOKENS":
                            raise LLMTruncatedError("Gemini 输出触及 MAX_TOKENS 上限")
                        parts = cand.get("content", {}).get("parts", [])
                        if parts:
                            return parts[0].get("text", "").strip()
                        raise RuntimeError("Gemini 返回空内容")
                    elif resp.status_code in _NON_RETRYABLE_STATUS:
                        raise RuntimeError(f"Gemini HTTP {resp.status_code}: {resp.text}")
                    else:
                        time.sleep(self._compute_backoff(attempt, resp))
                except requests.exceptions.RequestException as e:
                    if attempt == max_attempts - 1:
                        raise e
                    time.sleep(self._compute_backoff(attempt))
            raise RuntimeError("Gemini 请求重试耗尽")

        # OpenAI / DashScope / DeepSeek 兼容格式
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_text},
            ],
            "temperature": 0.1,
        }

        for attempt in range(max_attempts):
            try:
                resp = session.post(self.api_url, headers=headers, json=payload, timeout=(15, 300))
                if resp.status_code == 200:
                    choice = resp.json()["choices"][0]
                    if choice.get("finish_reason") == "length":
                        raise LLMTruncatedError("模型输出达到单次最大长度被截断")
                    content = (choice.get("message", {}).get("content") or "").strip()
                    if content:
                        return content
                    raise RuntimeError("大模型返回空学术内容！")
                elif resp.status_code in _NON_RETRYABLE_STATUS:
                    raise RuntimeError(f"LLM HTTP {resp.status_code}: {resp.text}")
                else:
                    time.sleep(self._compute_backoff(attempt, resp))
            except requests.exceptions.RequestException as e:
                if attempt == max_attempts - 1:
                    raise e
                time.sleep(self._compute_backoff(attempt))

        raise RuntimeError(f"大模型 API 重试 {max_attempts} 次均失败")

    @staticmethod
    def _strip_code_fence(content: str) -> str:
        content = content.strip()
        if content.startswith("```markdown"):
            content = content[11:].strip()
        elif content.startswith("```md"):
            content = content[5:].strip()
        elif content.startswith("```"):
            content = content[3:].strip()
        if content.endswith("```"):
            content = content[:-3].strip()
        return content

    @staticmethod
    def _split_paper_references(text: str) -> Tuple[str, str]:
        """
        将学术论文末尾的 References / Bibliography 章节分离出来，避免送入大模型浪费 Token 或误译作者/期刊名。
        仅在文档后半段（>= 35% 位置）匹配独立参考文献标题，防止误伤正文或目录。
        """
        m = re.search(
            r'(?im)^(#{1,3}\s*(?:References|Bibliography|Works\s+Cited|参考文献)\s*)$',
            text,
        )
        if not m:
            return text, ""
        if m.start() < int(len(text) * 0.35):
            return text, ""
        body = text[: m.start()].rstrip()
        refs = text[m.start() :].strip()
        return body, refs

    @staticmethod
    def _extract_paper_global_context(text: str, max_chars: int = 450) -> str:
        """
        为多切片并发翻译提取轻量全局论文语境（标题/摘要首段 + 高频英文缩写），提升跨节指代与缩写一致性。
        """
        blocks = [b for b in split_logical_blocks(text[:3000]) if not _is_pure_structural_block(b)]
        summary_snippet = " ".join(blocks[:2]).strip()
        if len(summary_snippet) > max_chars:
            summary_snippet = summary_snippet[:max_chars] + "..."
        acronyms = sorted(set(re.findall(r'\b[A-Z]{2,6}\b', text[:8000])))[:15]
        parts = []
        if summary_snippet:
            parts.append(f"论文主旨：{summary_snippet}")
        if acronyms:
            parts.append(f"常见缩写（请保持前后译法/保留方式一致）：{', '.join(acronyms)}")
        return "\n".join(parts)

    @staticmethod
    def _extract_tail_context(text: str, max_chars: int = 220) -> str:
        """提取上一分块末尾的非结构性自然语言文本，作为只读上下文指代参考"""
        blocks = [b for b in split_logical_blocks(text) if not _is_pure_structural_block(b)]
        if not blocks:
            return ""
        tail = blocks[-1]
        if len(tail) > max_chars:
            tail = "..." + tail[-max_chars:]
        return tail

    def _process_single_chunk(
        self,
        chunk_text: str,
        system_prompt: str,
        doc_name: str,
        chunk_idx: int,
        total_chunks: int,
        use_math_sentinel: bool,
        bilingual: bool,
        glossary: Optional[dict] = None,
        prev_context: str = "",
        depth: int = 0,
    ) -> str:
        """处理单个语义块：支持公式哨兵隔离、结构块前置剥离、容错段落锚点双语对齐、以及截断自动折半重试"""
        if self.provider in ("mock", "test"):
            if bilingual:
                blocks = merge_fragmented_blocks(split_logical_blocks(chunk_text))
                interleaved = []
                for b in blocks:
                    if _is_pure_structural_block(b):
                        interleaved.append(b)
                    else:
                        interleaved.append(
                            f'<div class="bilingual-pair">\n'
                            f'<div class="bilingual-orig">\n\n{b}\n\n</div>\n'
                            f'<div class="bilingual-trans">\n\n[译文] {b}\n\n</div>\n'
                            f'</div>'
                        )
                return "\n\n".join(interleaved)
            return chunk_text

        chunk_prompt = system_prompt
        if glossary:
            rel_glossary = GlossaryManager.filter_relevant_glossary(glossary, chunk_text)
            if rel_glossary:
                terms_lines = "\n".join([f"- {k} -> {v}" for k, v in rel_glossary.items()])
                chunk_prompt += f"\n\n【专业术语强制规范表（必须严格遵循）】：\n{terms_lines}"

        all_blocks: List[str] = []
        trans_indices: List[int] = []
        trans_orig_blocks: List[str] = []

        # 1. 双语模式：合并碎片化短块与标题，前置剥离纯公式/纯图片等结构块，再注入 1:1 段落对齐锚点
        if bilingual:
            all_blocks = merge_fragmented_blocks(split_logical_blocks(chunk_text))
            trans_indices = [i for i, b in enumerate(all_blocks) if not _is_pure_structural_block(b)]
            if not trans_indices:
                return "\n\n".join(all_blocks)
            trans_orig_blocks = [all_blocks[i] for i in trans_indices]
            working_text, trans_orig_blocks = inject_paragraph_anchors("", blocks=trans_orig_blocks)
        else:
            working_text = chunk_text

        # 2. 公式物理哨兵隔离（在锚点之后，防止破坏公式）
        math_tokens: Dict[str, str] = {}
        if use_math_sentinel:
            working_text, math_tokens = isolate_math(working_text)

        chunk_tag = f"（第 {chunk_idx + 1}/{total_chunks} 部分）" if total_chunks > 1 else ""
        ctx_prefix = ""
        if prev_context:
            ctx_prefix = (
                f"=== 前文只读语境（仅供代词指代与术语衔接参考，严禁重复翻译输出） ===\n"
                f"{prev_context}\n\n"
            )
        user_msg = f"{ctx_prefix}=== 原始学术素材（文档：{doc_name}{chunk_tag}） ===\n{working_text}"

        try:
            out = self._call_llm_raw(chunk_prompt, user_msg)
        except LLMTruncatedError:
            # 截断自动折半重试（最多递归拆 3 次）
            if depth < 3 and len(chunk_text) > 800:
                logger.warning(f"分块 {chunk_idx + 1} 输出截断，自动折半重试 (depth={depth + 1})...")
                sub_chunks = self._split_into_chunks(chunk_text, max_chars=len(chunk_text) // 2)
                if len(sub_chunks) > 1:
                    parts = []
                    sub_prev = prev_context
                    for sc in sub_chunks:
                        parts.append(
                            self._process_single_chunk(
                                sc, system_prompt, doc_name, chunk_idx, total_chunks,
                                use_math_sentinel, bilingual, glossary=glossary,
                                prev_context=sub_prev, depth=depth + 1
                            )
                        )
                        sub_prev = self._extract_tail_context(sc)
                    return "\n\n".join(parts)
            raise

        out = self._strip_code_fence(out)

        # 3. 无损回填并校验公式
        if use_math_sentinel and math_tokens:
            out, missing = verify_and_recover_math(out, math_tokens)
            if missing > 0:
                logger.warning(f"分块 {chunk_idx + 1} 检测到 {missing} 处公式被模型遗漏，已自动兜底找回。")

        # 4. 组装 1:1 精准双语对照 (左右分栏卡片 + 结构块原位回插 + 局部缺失锚点容错)
        if bilingual and trans_orig_blocks:
            aligned_pairs = align_by_paragraph_anchors(out, trans_orig_blocks)
            if aligned_pairs is not None:
                result_parts: List[str] = []
                trans_set = set(trans_indices)
                pair_idx = 0
                trans_cursor = 0
                skip_trans = 0
                all_present = len(aligned_pairs) == len(trans_orig_blocks)
                for idx, blk in enumerate(all_blocks):
                    if idx not in trans_set:
                        result_parts.append(blk)
                    else:
                        if skip_trans > 0:
                            skip_trans -= 1
                            continue
                        if pair_idx < len(aligned_pairs):
                            orig_p, trans_p = aligned_pairs[pair_idx]
                            pair_idx += 1
                            if all_present:
                                skip_trans = 0
                                trans_cursor += 1
                            else:
                                consumed = 1
                                acc = trans_orig_blocks[trans_cursor]
                                while acc != orig_p and trans_cursor + consumed < len(trans_orig_blocks):
                                    acc = acc + "\n\n" + trans_orig_blocks[trans_cursor + consumed]
                                    consumed += 1
                                trans_cursor += consumed
                                skip_trans = consumed - 1
                            if not trans_p.strip() and result_parts and '<div class="bilingual-pair">' in result_parts[-1]:
                                result_parts[-1] = result_parts[-1].replace(
                                    '</div>\n<div class="bilingual-trans">',
                                    f'\n\n{orig_p}\n\n</div>\n<div class="bilingual-trans">',
                                    1,
                                )
                            else:
                                result_parts.append(
                                    f'<div class="bilingual-pair">\n'
                                    f'<div class="bilingual-orig">\n\n{orig_p}\n\n</div>\n'
                                    f'<div class="bilingual-trans">\n\n{trans_p}\n\n</div>\n'
                                    f'</div>'
                                )
                return "\n\n".join(result_parts)
            else:
                # 兜底降级：锚点完全丢失时对非结构段落做块级对照，结构块仍单独保留
                clean_trans = strip_paragraph_anchors(out)
                orig_prose = "\n\n".join(trans_orig_blocks)
                struct_blocks = [b for i, b in enumerate(all_blocks) if i not in set(trans_indices)]
                out_parts = [
                    f'<div class="bilingual-pair">\n'
                    f'<div class="bilingual-orig">\n\n{orig_prose}\n\n</div>\n'
                    f'<div class="bilingual-trans">\n\n{clean_trans}\n\n</div>\n'
                    f'</div>'
                ]
                out_parts.extend(struct_blocks)
                return "\n\n".join(out_parts)

        return strip_paragraph_anchors(out)

    def process_academic_task(
        self,
        raw_content: str,
        task: str = "note",
        doc_name: str = "",
        glossary: Optional[dict] = None,
        bilingual: bool = False,
        target_lang: str = "zh-CN",
        use_math_sentinel: Optional[bool] = None,
        resume: bool = True,
    ) -> str:
        """
        统一学术语义推理与长文档翻译入口：
        - 短文档自动单块处理；长文档（论文/教材）自动语义分块并发处理。
        - 支持切片级原子断点续传（chunk checkpointing），网络中断或重跑秒级恢复已完成切片。
        - paper/textbook 默认开启公式哨兵物理隔离，note 默认允许大模型修复手写 OCR 断裂公式。
        """
        if not raw_content or not raw_content.strip():
            return ""

        task_key = task.lower().strip()
        is_paper = task_key in ("paper", "academic_paper")
        if use_math_sentinel is None:
            use_math_sentinel = is_paper or task_key in ("textbook", "textbook_translation")

        refs_section = ""
        working_content = raw_content
        if is_paper:
            working_content, refs_section = self._split_paper_references(raw_content)
            if refs_section:
                logger.info("检测到论文参考文献章节，已自动剥离并原样保留以节省 Token 并防止作者/期刊名误译。")

        if not working_content.strip():
            return refs_section

        is_mock = self.provider in ("mock", "test")
        system_prompt = get_task_prompt(task_key, target_lang=target_lang) if not is_mock else ""

        if bilingual and not is_mock:
            system_prompt += (
                "\n\n【双语锚点规范】：输入文本包含 `PARA0ZZZ`、`PARA1ZZZ` 等段落锚点。"
                "你只需要输出目标语言译文，并在每段译文正上方原样保留对应的 `PARAxZZZ` 锚点，严禁遗漏、合并或复述英文原文。"
            )

        chunks = self._split_into_chunks(working_content, max_chars=self.max_chunk_chars)
        total_chunks = len(chunks)
        if is_paper and total_chunks > 1 and not is_mock:
            global_ctx = self._extract_paper_global_context(working_content)
            if global_ctx:
                system_prompt += f"\n\n【全篇只读语境（仅供术语与缩写对齐，严禁重复输出）】：\n{global_ctx}"
        glossary_sig = json.dumps(glossary or {}, sort_keys=True, ensure_ascii=False)

        def _execute_with_chunk_cache(idx: int, txt: str) -> str:
            prev_ctx = self._extract_tail_context(chunks[idx - 1]) if idx > 0 else ""
            chunk_hash = hashlib.sha256(
                f"{self.provider}_{self.model}_{target_lang}_{bilingual}_{use_math_sentinel}_{doc_name}_{idx}_{txt}_{system_prompt}_{glossary_sig}".encode("utf-8")
            ).hexdigest()[:16]
            cache_file = os.path.join(self.chunk_cache_dir, f"{doc_name or 'doc'}_chunk_{idx:03d}_{chunk_hash}.json")
            if resume and os.path.exists(cache_file):
                try:
                    with open(cache_file, "r", encoding="utf-8") as fp:
                        cdata = json.load(fp)
                        if "result" in cdata:
                            logger.info(f"分块 {idx + 1}/{total_chunks} 命中切片检查点，秒级复用。")
                            return cdata["result"]
                except Exception:
                    pass

            res = self._process_single_chunk(
                txt, system_prompt, doc_name, idx, total_chunks,
                use_math_sentinel, bilingual,
                glossary=None if is_mock else glossary,
                prev_context="" if is_mock else prev_ctx,
            )

            try:
                os.makedirs(self.chunk_cache_dir, exist_ok=True)
                with open(cache_file, "w", encoding="utf-8") as fp:
                    json.dump({"doc": doc_name, "chunk_idx": idx, "hash": chunk_hash, "result": res}, fp, ensure_ascii=False)
            except Exception:
                pass

            return res

        if total_chunks == 1:
            result = _execute_with_chunk_cache(0, chunks[0])
        else:
            logger.info(f"长文档检测到 {len(raw_content)} 字符，已智能切分为 {total_chunks} 块并发推理...")
            def _worker(args):
                idx, txt = args
                return idx, _execute_with_chunk_cache(idx, txt)

            ordered: Dict[int, str] = {}
            with ThreadPoolExecutor(max_workers=min(self.max_workers, total_chunks)) as pool:
                for idx, res in pool.map(_worker, enumerate(chunks)):
                    ordered[idx] = res
            result = "\n\n".join(ordered[i] for i in range(total_chunks))


        # 通用去噪：清除可能残留的客套结束语（限定整行匹配，避免误伤正文词句）
        result = re.sub(r'(?m)^[ \t]*>\s*📝\s*\*\*下节预告\*\*.*$', '', result)
        result = re.sub(r'(?m)^[ \t]*\*?[（(]?讲义完[)）]?\*?[ \t]*$', '', result)

        if refs_section:
            result = f"{result.strip()}\n\n{refs_section}".strip()

        return result.strip()
