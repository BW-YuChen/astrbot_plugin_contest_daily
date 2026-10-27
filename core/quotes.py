# -*- coding: utf-8 -*-
"""
竞赛日报机器人 · 名言库（日报彩蛋）

给日报末尾那句「〖…〗」提供内容。三条要求决定了这里的实现方式：

  1. **同一天只出一条** —— 用「北京时间自然日」当随机种子，同一天无论渲染几次
     （定时推送、`/日报`、`/推送测试` 连点 10 次、多个群分别渲染）拿到的是**同一句**。
     否则同一个群里刷出不同名言、或者用户点两次测试看到两句不同的，会显得很随意。
  2. **归用户可管** —— 分类可关、可追加自己的句子（见 `pick_quote(cats=?, extra=?)`），
     内置库只当「默认值」用，不是硬编码的装饰。
  3. **纯文本、零依赖** —— 这里的句子会被塞进用户的日报模板里，所以每条都必须
     不含 `{` `}`（会与模板占位符打架）、不含换行、尽量短。

分类（cat）—— 表在 `core/quote_bank.py`，共 9 类、约 590 条
  classic    名家名言：中外哲学 / 科学 / 工程 + 古诗文（带出处）
  meme       圈内梗：算竞圈、OI 圈的顺口溜与自嘲（多数无出处）
  cheer      竞赛鸡汤：给正在掉分、正在补题的人
  sgs        三国杀：武将台词
  genshin    原神
  starrail   星铁（崩坏：星穹铁道）
  zzz        绝区零
  arknights  明日方舟
  endfield   终末地（明日方舟：终末地）

游戏台词**按作品归分类**（用户 2026-10-27：「游戏台词均分类至游戏名下」），
所以面板/配置里能单独关掉某一部作品，不是笼统的「游戏台词」一类。

1.8.6 澄清一条历史决定：早期版本刻意剔掉了《骗分过样例》《暴力出奇迹》这类顺口溜，
怕「面向样例编程」的调性和「认真补题」相冲。用户后来明确要求「算竞圈、OI 圈
会心一笑的梗也可以加」，所以这类顺口溜现在**收进 meme**（带自嘲属性，不是教程）——
但底线还在：不收鼓励作弊/抄袭的句子，也不收粗口（用户审稿时明确剔掉过带脏话的）。

用法
  from . import quotes
  q = quotes.pick_quote(now_ts)            # 同一天稳定；now_ts 为 None 时真随机
  quotes.format_quote(q)                   # "你的 rating 会掉，你会的东西不会。"
  quotes.format_quote(q, with_source=False)
  quotes.search("补题")                     # 关键词搜索（/名言 指令用）
  quotes.counts()                          # {"classic": 272, "meme": 68, ...}（按分类计数）

**可视化管理（1.6.0）**
  用户要求「名言库支持可视化管理，我要看到全部名言」。内置库在代码里改不动，所以
  管理的方式是「**屏蔽 + 自定义**」两条腿：

    * `items(custom, blocked)`  —— 全库清单（**含**被屏蔽的），每项带 `id` / `source` /
      `blocked`，供面板把全部内置（590+ 条）+ 用户自建的一条不落地列出来；
    * 屏蔽名单存 `data/quotes.json` 的 `blocked`（值就是 `quote_id(text)`），
      它只在抽取时起作用，**不改动代码里的内置库**，所以升级插件也不会丢；
    * 自定义名言也从同一个文件读，与配置项 `daily_quote_extra` 合成同一个池。

  抽取参数里 `blocked` 一路透传（`pick_quote(..., blocked=...)`），任何被屏蔽的句子
  都不会再出现在日报里；`id` 用正文的 sha1 前 10 位，正文不变则 id 不变 ——
  用下标当 id 的话，将来往库里插一句就会让所有屏蔽记录错位。
"""

from __future__ import annotations

import hashlib
import random
import unicodedata

# 条目与分类表都在 quote_bank.py（纯数据），这里只做逻辑。
# 对外仍然是 `quotes.CATEGORIES` / `quotes.QUOTES`，别处引用不用改。
from .quote_bank import CATEGORIES, DEFAULT_CATS, QUOTES  # noqa: F401

# 京东方自然日的秒偏移：算「今天」的种子用
_TZ_OFFSET = 8 * 3600
# 打散用的大奇数（Knuth 乘法散列常数），避免相邻日期抽到相邻下标
_HASH_MUL = 2654435761
_U32 = 0xFFFFFFFF

# 单条自定义名言的长度上限（跟群备注一个量级，防呆）
MAX_QUOTE_LEN = 60
# 出处（by）的长度上限
MAX_BY_LEN = 30
# 面板一次最多列出多少条（内置 590+ 条 + 自建最多 200 条都在这之内，纯属防呆）。
# ⚠️ 内置库扩容后**必须同步抬高**，否则面板「名言库」会静默截断（truncated=True 会提示，
# 但用户看到的仍然是残缺清单）。
MAX_LIST_ITEMS = 1200


# 内置库（QUOTES）与分类表都在 core/quote_bank.py —— 这里只剩逻辑。
# 想加句子/改分类：改 quote_bank.py，不要在本文件里再写一份数据。


# ============================ 查重 ============================

# 「全局不重复」的口径：**去掉标点、空白、全半角差异后**比正文。
# 只比字面是不够的 —— 实际遇到的重复都是这种形态：
#   「秩序，不可破。」 vs 「秩序不可破」
#   「山不厌高，海不厌深。」在古诗文和三国杀各写了一遍（出处不同，字面相同）
# 用户 2026-10-27 的要求是「全局的名言不得有重复」，所以口径要按**人眼看是否同一句**来定，
# 不能按字符串相等来定。
_PUNCT = set(
    " \t\r\n\u3000\u00a0"
    "，。！？；：、（）()【】[]《》〈〉「」『』“”‘’"
    "\"'`·…⋯—–-~～,.!?;:<>/\\|*_=+"
)


def dedupe_key(text) -> str:
    """一句话的查重键：NFKC 归一（全角→半角）+ 去掉标点空白 + 转小写。

    同一个键 = 人眼看来是同一句。内置库、自定义（配置与 `data/quotes.json`）都走这个键，
    所以「全局不重复」是在**整个池子上**成立的，不是各列表各管各的。
    """
    s = unicodedata.normalize("NFKC", str(text or ""))
    return "".join(c for c in s if c not in _PUNCT).lower()


def find_duplicate(text, extra=None, blocked=None) -> dict | None:
    """在**整个库**（内置 + 自定义，含被屏蔽的）里找有没有同一句，返回那一条。

    面板「新增名言」用它给出人话提示（「这句已经在库里了（名家名言）」），
    而不是闷头加进去让同一句在抽签池里出现两次、被抽中的概率翻倍。
    """
    key = dedupe_key(text)
    if not key:
        return None
    for d in items(extra, blocked):
        if dedupe_key(d["text"]) == key:
            return d
    return None


# ============================ 工具 ============================


def _clean_text(s) -> str:
    """把一条自定义名言洗成「能安全塞进模板」的样子。

    用户可能在配置框里粘进来带换行、带花括号、带首尾空格的句子：
      * 换行 -> 空格（日报模板里换行会撑开版面）
      * `{` `}` -> 全角 ｛｝（半角会跟模板占位符打架，轻则这句被吞、重则整条日报渲染出错）
    这两步不做的话，出问题的地方在渲染层，排查起来会很难看 —— 在这里掐掉最省事。
    """
    t = "" if s is None else str(s)
    t = t.replace("\r\n", " ").replace("\r", " ").replace("\n", " ").replace("\t", " ")
    t = t.replace("{", "｛").replace("}", "｝")
    t = " ".join(t.split())
    if len(t) > MAX_QUOTE_LEN:
        t = t[:MAX_QUOTE_LEN].rstrip() + "…"
    return t


def clean_text(s) -> str:
    """`_clean_text` 的公开别名（面板/指令层要拿它做去重键，别再各处重写一遍）。"""
    return _clean_text(s)


def quote_id(text, source: str = "builtin") -> str:
    """一条名言的稳定 id：`<来源>:<正文 sha1 前 10 位>`。

    为什么不用「第几条」当下标：屏蔽名单要长期有效，而内置库将来会增删句子 ——
    一旦插入一条，所有下标就整体错位，用户的屏蔽记录会莫名作用到别的句子上。
    用正文散列则「正文不变、id 不变」，增删互不影响。
    """
    h = hashlib.sha1(str(text or "").strip().encode("utf-8")).hexdigest()[:10]
    return f"{(source or 'builtin').strip()}:{h}"


def _norm_blocked(blocked) -> set:
    """把屏蔽名单归一成 set（None / 脏值一律安全跳过）。"""
    if not blocked:
        return set()
    if isinstance(blocked, str):
        blocked = [blocked]
    try:
        return {str(x).strip() for x in blocked if str(x).strip()}
    except TypeError:
        return set()


def _decorate(q: dict, source: str, blocked_ids: set) -> dict:
    """给一条名言加上 id / 来源 / 是否被屏蔽（面板列表用）。"""
    text = str(q.get("text") or "")
    d = {
        "text": text,
        "by": str(q.get("by") or ""),
        "cat": q.get("cat") or "custom",
        "source": source,
        "id": quote_id(text, source),
    }
    d["blocked"] = d["id"] in blocked_ids
    return d


def items(extra=None, blocked=None, include_blocked: bool = True) -> list:
    """**全库清单**（内置 + 自定义），每项带 `id` / `source` / `blocked`。

    面板「名言库」用它把每一条都列出来（用户要求「我要看到全部名言」）。
    `include_blocked=False` 时只返回还能抽中的那些 —— 抽取池就是这么取的。

    **全局去重（2026-10-27 用户要求「全局的名言不得有重复」）**：
    这里是整个库的唯一出口 —— 面板清单、抽取池、`/名言 <词>` 搜索、面板统计全走它 ——
    所以查重也放在这里做，键是 `dedupe_key(text)`（去标点/空白/全半角差异）。
    内置库在前，先到先得：用户自定义里若抄了一句内置的（或自己在配置里贴了两遍），
    重复的那份**不会再进池**，否则同一句会被抽中的概率翻倍，看起来就像抽签坏了。
    """
    came = _norm_blocked(blocked)
    out: list = []
    seen: set = set()
    for q, source in [(q, "builtin") for q in QUOTES] + \
                     [(q, "custom") for q in _norm_extra(extra)]:
        d = _decorate(q, source, came)
        key = dedupe_key(d["text"])
        if key in seen:
            continue
        seen.add(key)
        out.append(d)
    if not include_blocked:
        out = [d for d in out if not d["blocked"]]
    return out


def prepare_custom(text, by="") -> tuple[dict | None, str | None]:
    """校验并清洗一条「新增」的名言，返回 `(条目, 错误文案)`。

    面板里加句子是**人直接打的**，所以在这里一次性把关：
      * 空 / 只有空白 -> 拒（否则日报会出现一对空〖〗）
      * 超长 -> 拒（而不是偷偷截断：用户看不到自己写的被砍了一半，最气人）
      * 花括号 / 换行 -> 按 `_clean_text` 的规则洗成安全形态
    """
    raw = " ".join(str(text or "").split())
    if not raw:
        return None, "名言正文不能为空"
    if len(raw) > MAX_QUOTE_LEN:
        return None, f"太长了：{len(raw)} 字，上限 {MAX_QUOTE_LEN} 字"
    cleaned = _clean_text(raw)
    if not cleaned:
        return None, "名言正文不能为空"
    return {
        "text": cleaned,
        "by": _clean_text(by)[:MAX_BY_LEN],
        "cat": "custom",
    }, None


def _norm_extra(extra) -> list:
    """把用户配置的自定义名言归一化成与内置库同构的条目。

    宽容收三种写法：`["句子", ...]`、`[{"text": ..., "by": ...}, ...]`、
    或者整个配置项被写成了一整段带换行的文本（按行拆）。
    """
    if not extra:
        return []
    items_ = extra
    if isinstance(items_, str):
        items_ = items_.split("\n")
    if isinstance(items_, dict):
        items_ = [items_]
    if not isinstance(items_, (list, tuple)):
        return []
    out = []
    for it in items_:
        by = ""
        if isinstance(it, dict):
            by = _clean_text(it.get("by") or it.get("source") or "")
            it = it.get("text") or it.get("quote") or ""
        text = _clean_text(it)
        if text:
            out.append({"text": text, "by": by, "cat": "custom"})
    return out


def _wanted(cats) -> set | None:
    """把配置里的分类项归一化成小写代号集合；非法/为空 -> None（= 不筛）。"""
    if not cats:
        return None
    if isinstance(cats, str):
        cats = [cats]
    want = set()
    for c in cats or []:
        key = str(c or "").strip().lower()
        if key in CATEGORIES:
            want.add(key)
        elif key in ("custom", "自定义"):
            want.add("custom")
    return want or None


def _pool(cats=None, extra=None, blocked=None) -> list:
    """取出候选池：分类筛「未被屏蔽的」内置库，再接上用户自定义。

    自定义是**加法**，不像内置三类那样会被分类开关关掉：用户自己打的句子被静默丢弃
    才是更糟的意外（1.4.0 的配置说明就是这么写的，但当时只有把 `custom` 也写进
    `daily_quote_cats` 才真的生效，等于默认不生效 —— 1.6.0 修正为「恒进池」；
    不想要某一句就在面板里删掉它）。

    兜底纪律（1.6.0 起更严）：分类筛空 / 某个分类全被屏蔽时，退回**未被屏蔽的全库**，
    而不是含屏蔽项的全库 —— 用户特意点过「屏蔽」的句子绝不偷偷回来。
    极端情况（全库都被屏蔽）返回空池，日报那一段自然不显示，符合预期。
    """
    want = _wanted(cats)
    allow_custom = want is None or "custom" in want or bool(want & set(CATEGORIES))
    picked = [
        d
        for d in items(extra, blocked, include_blocked=False)
        if (d["cat"] == "custom" and allow_custom)
        or (d["cat"] != "custom" and (want is None or d["cat"] in want))
    ]
    if not picked:
        picked = items(extra, blocked, include_blocked=False)
    return [{"text": d["text"], "by": d["by"], "cat": d["cat"]} for d in picked]


def date_seed(ts) -> int:
    """把一个时间戳换算成「北京时间的第几天」—— 同一天同一个数。"""
    try:
        return int((float(ts) + _TZ_OFFSET) // 86400)
    except (TypeError, ValueError):
        return 0


def pick_quote(seed=None, cats=None, extra=None, blocked=None) -> dict | None:
    """抽一条名言。

    `seed` 传时间戳时按「当天」抽（同一天稳定）；传 None 表示真随机。
    `blocked` 是屏蔽名单（`quote_id` 的集合），命中者不参与抽取。
    """
    pool = _pool(cats, extra, blocked)
    if not pool:
        return None
    if seed is None:
        return dict(random.choice(pool))
    n = len(pool)
    # 先乘法散列打散（否则「同一天 = 同一下标」在 pool 变长时会前后扎堆），
    # 再用 MT 取下标：python 的 Random(seed) 跨版本/跨平台输出稳定，可写进测试。
    hashed = (int(seed) * _HASH_MUL) & _U32
    return dict(pool[random.Random(hashed).randrange(n)])


def format_quote(q: dict | None, with_source: bool = True) -> str:
    """渲染成一行文本；`with_source` 为真且有条目出处时附上「—— 出处」。"""
    if not q:
        return ""
    text = str(q.get("text") or "").strip()
    by = str(q.get("by") or "").strip()
    if with_source and by:
        return f"{text} —— {by}"
    return text


def search(keyword: str, limit: int = 10, extra=None, blocked=None) -> list:
    """按关键词（不区分大小写）搜正文与出处，`/名言 <词>` 用。

    只搜「还能抽中的」那些 —— 已经被屏蔽的句子搜出来也没法用，反而让人以为屏蔽没生效。
    """
    kw = str(keyword or "").strip().lower()
    if not kw:
        return []
    hits = [
        q for q in all_quotes(extra, blocked)
        if kw in q["text"].lower() or kw in str(q["by"]).lower()
    ]
    return hits[: max(1, int(limit or 10))]


def all_quotes(extra=None, blocked=None) -> list:
    """内置库 + 自定义（**已剔除屏蔽项**）的副本，外部改动不会污染模块状态。"""
    return [
        {"text": d["text"], "by": d["by"], "cat": d["cat"]}
        for d in items(extra, blocked, include_blocked=False)
    ]


def counts(cats=None, extra=None, blocked=None) -> dict:
    """候选池里各分类各有多少条（面板/文档展示用，含用户自定义、不含被屏蔽的）。"""
    pool = _pool(cats, extra, blocked)
    out = {k: 0 for k in CATEGORIES}
    out["custom"] = 0
    for q in pool:
        out[q.get("cat") or "custom"] = out.get(q.get("cat") or "custom", 0) + 1
    return out


def stats(cats=None, extra=None, blocked=None) -> dict:
    """名言库体检：总数 / 被屏蔽数 / 真能抽中的数 / 分类分布（面板顶部摘要用）。

    这里刻意把「被屏蔽」与「分类没启用」分开统计：面板要能一眼看出
    「这条为什么没被推送」到底是屏蔽了，还是它的分类被关了。
    """
    all_items = items(extra, blocked)
    want = _wanted(cats)
    by_cat = {k: {"total": 0, "blocked": 0, "enabled": 0} for k in list(CATEGORIES) + ["custom"]}
    for d in all_items:
        bucket = by_cat.setdefault(d["cat"], {"total": 0, "blocked": 0, "enabled": 0})
        bucket["total"] += 1
        if d["blocked"]:
            bucket["blocked"] += 1
    eligible = 0
    for q in _pool(cats, extra, blocked):
        bucket = by_cat.setdefault(q.get("cat") or "custom", {"total": 0, "blocked": 0, "enabled": 0})
        bucket["enabled"] += 1
        eligible += 1
    return {
        "total": len(all_items),
        "blocked": sum(1 for d in all_items if d["blocked"]),
        "custom": sum(1 for d in all_items if d["source"] == "custom"),
        "eligible": eligible,
        "byCat": by_cat,
        # 保持展示顺序（不是 sorted，否则面板上分类会跳来跳去）
        "enabledCats": [c for c in list(CATEGORIES) + ["custom"] if want is None or c in want],
    }


def cat_label(cat: str) -> str:
    """分类代号 -> 中文名（未知分类原样返回）。"""
    return CATEGORIES.get(str(cat or "").lower(), "自定义")


def cat_choices() -> list:
    """面板筛选下拉用：`[["", "全部分类"], ["classic", "名家名言"], ...]`（含自定义）。"""
    out = [["", "全部分类"]]
    out += [[k, v] for k, v in CATEGORIES.items()]
    out.append(["custom", "自定义"])
    return out
