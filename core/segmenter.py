# -*- coding: utf-8 -*-
"""关键词匹配的「分词门槛」（1.9.2）

问题出在哪
----------
子串匹配只看字符是否连续出现，看不出「这两个字是不是一个词」。
于是短关键词会被更长的词吞掉：某个看似平白的句子里，它只是长词的中间两字，
机器却当成用户在说它，答非所问。

这条门槛要解决的就是这个：**关键词必须作为一个词出现在句子里**，
不能只是某段更长文字的内部片段。

怎么判断
--------
对句子做**正向最大匹配**（FMM）切出词元，然后要求关键词的命中区间
起点和终点都落在词元边界上。举例：

    关键词「AB」，句子「X ABC」——若 ABC 是词，则 AB 落在 ABC 内部，不命中；
    句子「AB C」——AB 本身是词，命中。

英文和数字按「连续字母数字块」处理，所以 `abc` 不会命中 `abcx`，
`2077` 不会命中 `12077` —— 这符合直觉，也顺带修掉了子串匹配在这类场景的老毛病。

为什么不依赖 jieba
------------------
AstrBot 会为插件的 `requirements.txt` 自动 pip install，但**装失败会让整个插件
安装失败并回滚**。把一个 20MB 的分词库设成硬依赖，等于给「升级插件」这件事
加了一个单点故障，而本功能只需要判断词边界，用不上完整分词的全部能力。

所以这里内置一份精简词表（`wordlist.xz`，约 3 万条 2~4 字常用词，125 KB），
由 `_tools/gen_wordlist.py` 从 jieba 词典（MIT License）裁剪而来，零第三方依赖。
"""

from __future__ import annotations

import os
import threading

# 词表里最长收录 4 字；更长的词本场景收益不大，反而拖慢匹配
MAX_WORD_LEN = 4

# 词表文件与本体同目录
_WORDLIST_NAME = "wordlist.xz"

_lock = threading.Lock()
_words: frozenset[str] | None = None
_load_error: str = ""


def _is_han(ch: str) -> bool:
    """是否汉字（CJK 基本区）。扩充区罕用字按「非汉字」处理，不影响断词。"""
    return "\u4e00" <= ch <= "\u9fff"


def _read_wordlist() -> frozenset[str]:
    """读词表。文件缺失 / 损坏时抛异常，由 `_load` 兜住转成降级状态。"""
    import lzma

    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), _WORDLIST_NAME)
    if not os.path.exists(path):
        raise FileNotFoundError(f"词表不存在: {path}")
    with lzma.open(path, "rt", encoding="utf-8") as fh:
        # 一次性读完再切分：3 万行逐行读的开销大于直接 split，且这里只在启动时跑一次
        return frozenset(line.strip() for line in fh if line.strip())


def _load() -> frozenset[str]:
    global _words, _load_error
    if _words is not None:
        return _words
    with _lock:
        if _words is not None:
            return _words
        try:
            _words = _read_wordlist()
            _load_error = ""
        except Exception as e:  # noqa: BLE001 词表坏了不能让关键词功能整体挂掉
            _words = frozenset()
            _load_error = f"{type(e).__name__}: {e}"
    return _words


def available() -> bool:
    """分词门槛是否可用（词表加载成功）。"""
    return bool(_load())


def status() -> dict:
    """诊断用：词表条数与加载错误。"""
    words = _load()
    return {
        "available": bool(words),
        "words": len(words),
        "error": _load_error,
    }


def cut(text: str) -> list[str]:
    """把文本切成词元列表。切分结果按顺序拼回去**等于原文**，不丢字符。"""
    words = _load()
    if not text:
        return []
    out: list[str] = []
    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        if not _is_han(ch):
            if ch.isalnum():
                # 连续的字母 / 数字当成一块：nowcoder、2077、abc123
                j = i + 1
                while j < n and not _is_han(text[j]) and text[j].isalnum():
                    j += 1
                out.append(text[i:j])
                i = j
            else:
                # 空白与标点逐个字符成元 —— 它们本身就是天然边界
                out.append(ch)
                i += 1
            continue
        matched = False
        if words:
            # 正向最大匹配：从长到短试，命中就切走
            for size in range(min(MAX_WORD_LEN, n - i), 1, -1):
                seg = text[i:i + size]
                if seg in words:
                    out.append(seg)
                    i += size
                    matched = True
                    break
        if not matched:
            out.append(ch)
            i += 1
    return out


def bounds(tokens: list[str]) -> tuple[set[int], set[int]]:
    """词元的起点集合与终点集合（字符下标）。"""
    starts: set[int] = set()
    ends: set[int] = set()
    pos = 0
    for t in tokens:
        starts.add(pos)
        pos += len(t)
        ends.add(pos)
    return starts, ends


class Boundary:
    """一句话的词边界索引。

    一条消息要对几十个关键词各判一次，边界只需要算一遍 —— 所以把它封成对象，
    由调用方创建一次、反复使用。别在判断每个关键词时重新切词或重算边界。
    """

    __slots__ = ("starts", "ends")

    def __init__(self, tokens: list[str]) -> None:
        self.starts, self.ends = bounds(tokens)

    def contains(self, hay: str, word: str) -> bool:
        """`word` 是否作为**完整的词**出现在 `hay` 里。

        `word` 长度为 1 时不做门槛：单字本身谈不上「被吞掉」，用户配单字
        就是想广泛命中，加上门槛等于把它废掉。
        """
        if not hay or not word:
            return False
        if len(word) <= 1:
            return word in hay
        idx = hay.find(word)
        while idx >= 0:
            if idx in self.starts and (idx + len(word)) in self.ends:
                return True
            idx = hay.find(word, idx + 1)
        return False


def contains(hay: str, word: str, tokens: list[str] | None = None) -> bool:
    """便捷入口：一次性判断（内部自行切词）。批量判断请用 `Boundary`。"""
    if not hay or not word:
        return False
    if len(word) <= 1:
        return word in hay
    return Boundary(cut(hay) if tokens is None else tokens).contains(hay, word)
