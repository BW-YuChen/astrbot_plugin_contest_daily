# -*- coding: utf-8 -*-
"""
竞赛日报 · 关键词自动回复（1.9.0）

用户 2026-12-01 的需求原话：
  「增加关键词回复：当群内出现关键词时，回复预设信息；该项可以在机器人管理员权限下，
   通过 qq 消息增删改查，也可以直接在设置里（以表格形式，允许多个关键词对一个回答，
   但不得关键词重复）；本功能的前提是开启机器人获取整个群的群聊信息！」

所以这个模块只管三件事，别的一概不管（发消息、权限、配置读写在 main.py）：

  1. **把配置/指令里的那份表清洗成可用的行**（`parse` / `validate`）；
  2. **判断一段群聊文本命中了哪一行**（`match`）；
  3. **查出关键词重复**（`duplicates`）——用户明确要求「不得关键词重复」，
     这是硬约束：同一个词挂两个回答，机器永远不知道该回哪句。

一行的形态（配置项 `keyword_replies`，`template_list`，与面板/指令共用这一份）：

    {"keywords": "牛客,nowcoder", "reply": "牛客比赛都在 ac.nowcoder.com 哦"}

一个关键词**列表**对一个回答 —— 正是用户要的「多个关键词对一个回答」。
关键词的分隔符收得比较宽（`,` `，` `、` `;` `；` `|` 换行都算），但不拿空格当分隔符：
「上号 打比赛」这种带空格的词是合法的，拿空格拆开反而是坑。

匹配口径（都写在这里，免得指令、面板、事件三处各写一套）：

  * 大小写不敏感、全角半角不敏感（NFKC + casefold）——「NowCoder」和「ｎｏｗｃｏｄｅｒ」等价；
  * **子串命中**：关键词出现在这句话里的任意位置就算（不是相等匹配）——
    用户说的是「出现关键词时回复」，不是「整句等于关键词」；
  * 一条消息**最多回一次**：多行同时命中时按**表格顺序取第一行**，绝不连发好几条
    （群聊里被机器刷屏比不回更让人烦）。

关键词之间的**逻辑关系**（用户 2026-12-01 追加要求）
    或（any，默认）  —— 任意一个词出现就算命中：「学分 或 绩点」→ 说到任意一个都回
    与（all）        —— 所有词**都**出现才算命中：「新生赛 与 地点」→ 只问新生赛不回，
                        必须同时问到地点才回（这样「新生赛在哪」能答、「新生赛什么时候」不会误答）
    一行一个模式，存在 `mode` 字段里：`any` / `all`（也认「或/与/且/and/or」这些写法）。
    回答内容支持 emoji 😀🎉 —— 原样发出去，不做任何转义或过滤。

前提提醒：本功能依赖机器人能收到**群里的普通消息**。QQ 官方机器人默认只把
「@机器人」的消息交给适配器，需要单独申请「群聊消息」权限；协议端（NapCat / aiocqhttp）
默认就能收到全部群消息。收不到消息时本功能不会报错，只是永远不触发 ——
日志与面板里都留了提示，别让用户对着配置干着急。

分词门槛（1.9.2）
    纯粹的**子串**匹配有个固有问题：它看不出「这两个字是不是一个词」，
    于是短关键词会被更长的词吞掉，机器在不相关的句子上答非所问。

    所以默认加了一道门槛：关键词的命中区间必须落在**词元边界**上，
    也就是「这个词要作为独立的词出现」。切词用内置词表做正向最大匹配
    （`core/segmenter.py`），零第三方依赖。单字关键词不做门槛 ——
    单字谈不上被吞掉，加上去等于把它废掉。

    这道门槛可以关（配置项 `keyword_word_gate`），关掉即退回纯子串匹配。

每行一个开关（2.0.1）
    用户 2026-12-02 的原话：「为关键词回复的每一条写一个开关，表示启用或禁用该项，
    这样比删除更方便。」

    所以每行多一个 `enabled` 字段（缺省 = 启用）。它只影响「这一行参不参与匹配」：

      * 运行路径（`parse()`）直接把禁用的行**过滤掉**，规则、语义兜底、命中复核
        三条路都看不到它 —— 关掉就是真的关掉，连一次模型调用都不会为它发生；
      * 编辑路径（`panel_rows()` / `inspect()` / 指令）仍然看得到，并且标明「已禁用」，
        否则用户就再也找不回来那一行了；
      * 关键词查重只在**启用的行之间**做：禁用行不参与匹配，两个都关掉的行撞词没有
        任何影响；但把一行**启用**时若与另一行撞词，会被明确拒绝（`set_enabled`）——
        否则一开就变成「同一个词挂两个回答」，机器又不知道该回哪句。

    ⚠️ 别把这个开关做成「解析时就丢掉」：丢了之后面板/指令都看不见，
    等于变相删除 —— 那正是用户想避免的事。

多行输出（2.0.2）
    用户 2026-12-21 的原话：「关键词回复要支持多行输出，这样条理清晰。」

    回答正文**原样保留换行**（`\\n`），发到群里就按多行显示：一条消息里分点列清，
    不用把几件事挤成一句。入口三处都要能写多行：
      * 面板 ⑦ 区的回答框是 **textarea**（回车换行，按内容自动长高）；
      * 配置页表格的 `reply` 是 text 类型，回车即可；
      * 群指令 `/关键词 加 词 = 第一行\n第二行`（PC QQ 用 Ctrl+Enter 换行）。
    清洗规则（`_clean_reply`）：统一 `\\r\\n` → `\\n`，去掉首行行首与末行行尾空白，
    中间行的缩进保留（用户自己敲的清单缩进要留着），行尾空白清掉。

行顺序 = 优先级（2.0.3）
    用户 2026-12-21 追加：「允许通过拖动条目的方式调整回复优先级。」
    命中口径本来就是**按表格顺序取第一条**，所以「优先级」就是行在表里的位置：
    越靠前越先命中。面板 ⑦ 区每行序号旁有拖动手柄（⋮⋮），拖完点「保存」即重排落盘；
    后端不存单独的 priority 字段 —— 数组顺序就是唯一真源，避免两份顺序对不上。
"""

from __future__ import annotations

import re
import unicodedata

from . import segmenter as _seg

# 表格的硬上限：再多就该改用固定回复模板了，面板/指令也会卡住
MAX_ROWS = 50
# 一行最多挂几个关键词
MAX_KEYWORDS = 10
# 单个关键词长度（清洗后），太长的「关键词」本质是一句话
MAX_KEYWORD_LEN = 30
# 一条回答的长度上限
MAX_REPLY_LEN = 500

# 关键词分隔符：中文逗号、顿号、分号、竖线、换行都算；**不含空格**（理由见模块头）
_SEP = re.compile(r"[,，、;；|\n\r]+")

# 逻辑关系：一行之间关键词怎么组合（1.9.0 追加）
MODE_ANY = "any"   # 或：任意一个词出现即可（默认，兼容老配置）
MODE_ALL = "all"   # 与：所有词都出现才算命中
MODES = (MODE_ANY, MODE_ALL)
# 面板 / 指令 / 配置页里可能出现的同义写法
_ALL_WORDS = {"all", "and", "与", "且", "和", "同时", "全部", "都要", "都得有", "&&", "&", "+"}


_ANY_WORDS = {"any", "or", "或", "任一", "任意", "只要"}


def is_all_word(raw) -> bool:
    """这个词是不是「与」的写法（供指令解析前缀用）。"""
    return str(raw or "").strip().lower() in _ALL_WORDS


def is_any_word(raw) -> bool:
    """这个词是不是「或」的写法。"""
    return str(raw or "").strip().lower() in _ANY_WORDS


# 行开关「关」的各种写法（2.0.1）。配置页的表格编辑器里这一格是文本框，
# 用户可能填 false / 0 / 否 / 禁用 中的任何一种；面板写的是真正的布尔。
_FALSE_WORDS = {"false", "0", "no", "off", "n", "否", "关", "关闭", "禁用", "停用", "不启用"}


def is_enabled(raw) -> bool:
    """这一行是不是启用状态。**缺省 = 启用** —— 老配置里没有这个字段。

    只有明确写成「关」的才算关：布尔 False、数字 0、或 `_FALSE_WORDS` 里的写法。
    认不出来的值一律按**启用**处理（宽松，等于 1.9.8 之前的行为）——
    一个写坏的开关不该让用户整行回复凭空消失。
    """
    if isinstance(raw, bool):
        return raw
    if raw is None:
        return True
    if isinstance(raw, (int, float)):
        return raw != 0
    s = str(raw).strip().lower()
    if not s:
        return True
    return s not in _FALSE_WORDS


def enabled_label(raw) -> str:
    """给面板/指令看的中文标签。"""
    return "启用" if is_enabled(raw) else "已禁用"


def take_mode_prefix(text) -> tuple[str, str]:
    """从 `与 词1,词2 = 回答` / `与:词1,词2=回答` 里剥掉逻辑关系前缀。

    返回 `(模式, 去掉前缀后的原文)`；没有前缀时返回 `("any", 原文)`（默认「或」）。
    只在指令解析里用 —— 配置表里是独立字段，不需要这种文本约定。
    """
    s = str(text or "").strip()
    # ① `与 词1,词2 = 回答`：只在第一个空格前**整个就是**模式词时才吃掉它，
    #    否则「与生俱来」这种以「与」开头的关键词会被误伤。
    head, sep, tail = s.partition(" ")
    if sep and (is_all_word(head) or is_any_word(head)):
        return (MODE_ALL if is_all_word(head) else MODE_ANY), tail.strip()
    # ② `与:词1,词2=回答`：冒号形式，冒号前同样必须是模式词
    pre, csep, after = s.partition(":")
    if csep and (is_all_word(pre) or is_any_word(pre)):
        return (MODE_ALL if is_all_word(pre) else MODE_ANY), after.strip()
    return MODE_ANY, s


def norm_mode(raw) -> str:
    """把「逻辑关系」归一成 `any` / `all`；认不出来一律按 `any`（宽松，等于老行为）。"""
    s = str(raw or "").strip().lower()
    if not s:
        return MODE_ANY
    return MODE_ALL if s in _ALL_WORDS else MODE_ANY


def mode_label(mode) -> str:
    """给面板/指令用的中文标签。"""
    return "与（全部命中）" if norm_mode(mode) == MODE_ALL else "或（任一命中）"


def normalize(text) -> str:
    """归一化：NFKC（全角→半角）+ 去首尾空白 + 压缩内部空白 + casefold（大小写）。

    只用于**比较**，不回写配置 —— 用户填的是「NowCoder」，表格里就该显示 NowCoder。
    """
    s = unicodedata.normalize("NFKC", str(text or ""))
    s = " ".join(s.split())
    return s.casefold()


def split_keywords(raw) -> list[str]:
    """把 `"牛客, nowcoder"` / `["牛客", "nowcoder"]` 拆成关键词列表（保留原样，只去空白）。

    * 兼容 list：配置被手改成 JSON 数组也认；
    * 空段直接丢掉（`"牛客,,nowcoder"` 不会产生空关键词）；
    * 同一行里重复的词只留第一次出现的那个（不是错误，只是没必要存两遍）。
    """
    if isinstance(raw, (list, tuple, set)):
        parts = [str(x) for x in raw]
    else:
        parts = _SEP.split(str(raw or ""))
    out: list[str] = []
    seen: set[str] = set()
    for p in parts:
        kw = " ".join(str(p).split())
        if not kw:
            continue
        key = normalize(kw)
        if not key or key in seen:
            continue
        seen.add(key)
        out.append(kw)
    return out


def _clean_reply(text) -> str:
    """回答正文：保留换行（多行输出，2.0.2），去掉首行行首与末行行尾的空白。

    中间行只去行尾 —— 用户自己敲的缩进（比如列个清单）要留着；
    但第一行行首的空白必须去掉：`/关键词 加 词 = 回答` 里等号后面那个空格
    不该变成回答的一部分（否则发到群里会莫名其妙缩进一格）。

    换行一律归一成 `\\n`（Windows 粘贴进来的 `\\r\\n` 也要认），
    首尾的空行删掉、中间的空行保留（空一行 = 段落间隔，是用户排版意图）。
    注意这里**不做**「字面量 `\\n` 转换行」：竞赛群里贴代码片段很常见，
    把 `printf("a\\n")` 里的 `\\n` 当换行会改坏回答原文。
    """
    s = str(text or "").replace("\r\n", "\n").replace("\r", "\n")
    lines = [ln.rstrip() for ln in s.split("\n")]
    while lines and not lines[0].strip():
        lines.pop(0)
    while lines and not lines[-1].strip():
        lines.pop()
    if lines:
        lines[0] = lines[0].lstrip()
    return "\n".join(lines)


def _row_of(item) -> tuple[list[str], str, str, bool]:
    """把配置里的一行摊平成 `(关键词列表, 回答, 逻辑关系, 是否启用)`（不校验，容忍任何形态）。"""
    if isinstance(item, dict):
        kws = split_keywords(
            item.get("keywords")
            if item.get("keywords") is not None
            else item.get("keyword")
            if item.get("keyword") is not None
            else item.get("words")
        )
        reply = _clean_reply(item.get("reply") if item.get("reply") is not None else item.get("answer"))
        mode = norm_mode(item.get("mode") if item.get("mode") is not None else item.get("relation"))
        # 开关（2.0.1）：没有这个字段 = 启用，升级不会把用户已有的行一口气关掉
        on = is_enabled(item.get("enabled") if "enabled" in item else True)
        return kws, reply, mode, on
    # 纯字符串行：“词1,词2=回答” / 没有 `=` 就当整行都是关键词
    # 前缀写 `与:` / `all:` 可以指定逻辑关系（`与:新生赛,地点=101 教室`）
    text = str(item or "")
    mode = MODE_ANY
    head, sep, tail = text.partition(":")
    if sep and norm_mode(head) == MODE_ALL:
        mode = MODE_ALL
        text = tail
    if "=" in text:
        left, right = text.split("=", 1)
        return split_keywords(left), _clean_reply(right), mode, True
    return split_keywords(text), "", mode, True


def parse(raw, include_disabled: bool = False) -> list[dict]:
    """把配置里的任意形态摊平成 `[{"keywords": "a,b", "reply": "...", "mode": "any"}]`。

    这是**运行路径**用的：配置被手改坏了也不能让功能崩掉，坏行（缺词或缺回答）直接跳过 ——
    没有回答的行本来就发不出去，留在表里只会让「命中却不回」更难查。
    面板要看到这些半成品行走 `panel_rows()`。

    `include_disabled=False`（默认）时**跳过被禁用的行**：规则匹配、语义兜底、
    命中复核拿到的都是「真正会回话的行」。指令与面板要连禁用的行一起看，
    传 `include_disabled=True`。

    每行带一个 `no`（1 起）= 它在**整张表**里的行号。为什么需要它：禁用的行被
    过滤掉之后，列表下标就和用户看到的行号对不上了，「命中第 3 行」会指错行。
    """
    out: list[dict] = []
    for i, item in enumerate(_iter_items(raw), 1):
        kws, reply, mode, on = _row_of(item)
        if not kws or not reply:
            continue
        if not on and not include_disabled:
            continue
        out.append({"keywords": ",".join(kws), "reply": reply, "mode": mode, "enabled": on, "no": i})
    return out


def _iter_items(raw):
    """把配置摊成一个可迭代的条目序列（dict / 列表 / 多行文本都认）。"""
    if not raw:
        return []
    if isinstance(raw, dict):
        return [raw]
    if isinstance(raw, str):
        return [ln for ln in raw.replace("\r\n", "\n").split("\n") if ln.strip()]
    if isinstance(raw, (list, tuple)):
        return list(raw)
    return []



def validate(items) -> tuple[list | None, str]:
    """面板 / 指令保存前的严格校验，返回 `(清洗后的行, 错误文案)`；出错时行为 None。

    拒绝的情况（宁可拒掉让人看一眼，也不静默改数据）：
      * 行数超过 `MAX_ROWS`、一行挂的关键词超过 `MAX_KEYWORDS`；
      * 有关键词没回答 / 有回答没关键词 / 整行空白（整行空着 = 多加的一行，直接丢掉）；
      * 关键词或回答超长；
      * **关键词重复**（跨行、跨行内，归一化后比较）—— 用户要求的硬约束。

    查重只在**启用的行之间**做（2.0.1）：禁用行不参与匹配，两个都关着的行撞词没有影响；
    但一行启用、一行禁用时撞词也放过 —— 等用户真去启用那一行时由 `set_enabled()`
    当场拒绝，比在这里逼他先处理一行看不见的冲突更合理。

    返回的行带 `__template_key`，AstrBot 配置页的表格编辑器才不会当成脏数据。
    """
    if items is None:
        return [], ""
    if not isinstance(items, (list, tuple)):
        return None, "关键词表格式不对（应当是一组「关键词 + 回答」）"
    if len(items) > MAX_ROWS:
        return None, f"最多只能有 {MAX_ROWS} 行，请先删掉一些"

    rows: list[dict] = []
    where: dict[str, int] = {}  # 归一化关键词 -> 第一次出现的行号（1 起，只记启用行）
    for i, it in enumerate(items, 1):
        if not isinstance(it, dict):
            return None, f"第 {i} 行格式不对"
        kws = split_keywords(it.get("keywords"))
        reply = _clean_reply(it.get("reply"))
        mode = norm_mode(it.get("mode") if it.get("mode") is not None else it.get("relation"))
        on = is_enabled(it.get("enabled") if "enabled" in it else True)
        if not kws and not reply:
            continue  # 整行空白 = 多加的一行
        if not kws:
            return None, f"第 {i} 行只写了回答、没填关键词"
        if not reply:
            return None, f"第 {i} 行只填了关键词、没写回答"
        if len(kws) > MAX_KEYWORDS:
            return None, f"第 {i} 行有 {len(kws)} 个关键词，超过 {MAX_KEYWORDS} 个上限"
        for kw in kws:
            if len(kw) > MAX_KEYWORD_LEN:
                return None, f"第 {i} 行的关键词「{kw[:12]}…」太长（上限 {MAX_KEYWORD_LEN} 字）"
            if not on:
                continue  # 禁用行不查重，也不占位
            key = normalize(kw)
            if key in where:
                return None, (
                    f"关键词「{kw}」重复了：第 {where[key]} 行和第 {i} 行都有 —— "
                    "同一个词不能挂两个回答，请合并到一行（或把其中一行关掉）"
                )
            where[key] = i
        if len(reply) > MAX_REPLY_LEN:
            return None, f"第 {i} 行的回答有 {len(reply)} 字，超过 {MAX_REPLY_LEN} 字上限"
        rows.append(
            {
                "__template_key": "keyword",
                "keywords": ",".join(kws),
                "reply": reply,
                # 与/或：一行一个模式；只有「与」才值得写进配置，但显式写出来更自解释
                "mode": mode,
                # 行开关（2.0.1）：显式写出来，配置页手改时看得见（缺省也算启用）
                "enabled": on,
            }
        )
    return rows, ""


def duplicates(rows, only_enabled: bool = True) -> dict[str, list[int]]:
    """关键词重复情况：`{归一化词: [行下标(0 起), ...]}`，只返回出现 >1 次的那种。

    面板拿它标红 —— 用户可能绕过面板直接手改配置，那里没有 `validate()` 拦着。

    `only_enabled=True`（默认）时只看启用的行：禁用行不参与匹配，
    它和别的行撞词不会造成「不知道该回哪句」，标红只会让人白紧张。
    """
    seen: dict[str, list[int]] = {}
    for i, row in enumerate(rows or []):
        if only_enabled and not is_enabled(row.get("enabled")):
            continue
        for kw in split_keywords(row.get("keywords")):
            seen.setdefault(normalize(kw), []).append(i)
    return {k: v for k, v in seen.items() if len(v) > 1}


def make_boundary(hay: str, gate: bool = True):
    """为一段文本建词边界索引；返回 None 表示「不用门槛」（走子串匹配）。

    三种情况会退化成子串：
      * 调用方显式关了门槛（配置项 `keyword_word_gate`）；
      * 词表没加载成功（文件缺失 / 损坏）—— 不能因为词表坏了就整个功能不工作；
      * 文本为空。

    一条消息只调一次，把结果传给 `row_matches`，不要在关键词循环里重复切词。
    """
    if not gate or not hay:
        return None
    try:
        if not _seg.available():
            return None
        return _seg.Boundary(_seg.cut(hay))
    except Exception:  # noqa: BLE001 切词出岔子也不该让关键词功能崩掉
        return None


def gate_status() -> dict:
    """诊断用：分词门槛现在是开是关、词表有多少词。"""
    try:
        st = _seg.status()
    except Exception as e:  # noqa: BLE001
        return {"available": False, "words": 0, "error": f"{type(e).__name__}: {e}"}
    return st


def row_matches(row, hay: str, boundary=None) -> bool:
    """单行是否命中（`hay` 必须是已 `normalize()` 的文本）。

    与 / 或两种口径：
      * `any`（默认）：任意一个关键词出现即可；
      * `all`：**所有**关键词都要出现（顺序不限、位置不限）——
        「新生赛 与 地点」这样配，只问「新生赛什么时候」不会误答。

    `boundary` 是 `make_boundary()` 的返回值：给了就要求关键词落在词边界上，
    不给则退回纯子串匹配。
    """
    words = [normalize(k) for k in split_keywords(row.get("keywords"))]
    words = [w for w in words if w]
    if not words:
        return False
    if boundary is None:
        hits = [w in hay for w in words]
    else:
        hits = [boundary.contains(hay, w) for w in words]
    if norm_mode(row.get("mode")) == MODE_ALL:
        return all(hits)
    return any(hits)


def match(text, rows, gate: bool = True) -> tuple[int, dict] | None:
    """一段群聊文本命中了哪一行？返回 `(行下标, 行)`；没命中返回 None。

    口径：归一化后匹配（大小写 / 全角半角不敏感），按逻辑关系（与/或）判断，
    按表格顺序取第一个命中的行（一条消息最多回一次）。

    `gate=True`（默认）时要求关键词作为独立的词出现，避免被更长的词吞掉；
    `gate=False` 退回纯子串匹配。空文本 / 空表直接 None，不抛异常。
    """
    hay = normalize(text)
    if not hay:
        return None
    boundary = make_boundary(hay, gate)
    for i, row in enumerate(rows or []):
        if row_matches(row, hay, boundary):
            return i, row
    return None


def match_disabled(text, rows, gate: bool = True) -> tuple[int, dict] | None:
    """只看**被禁用**的行：这句话本来会命中哪一行？没命中返回 None。

    用途只有一个 —— 解释「为什么没回」。「第 3 行本来会命中，但它被禁用了」
    比「没有命中任何一行」有用得多：用户关了一行，过两天忘了，正是这套开关
    最容易踩的坑。`rows` 要传**含禁用行**的整表（`parse(include_disabled=True)`）。
    """
    hay = normalize(text)
    if not hay:
        return None
    boundary = make_boundary(hay, gate)
    for i, row in enumerate(rows or []):
        if is_enabled(row.get("enabled")):
            continue
        if row_matches(row, hay, boundary):
            return i, row
    return None


def find(rows, needle) -> list[int]:
    """按关键词查行：返回命中的行下标列表（先精确、没有再模糊）。

    指令 `/关键词 删 <词>` 用它定位。精确匹配（归一化后相等）优先，
    避免「牛客」把「牛客练习赛」也一起删掉；只有精确找不到时才做子串匹配。
    """
    key = normalize(needle)
    if not key:
        return []
    exact = [i for i, row in enumerate(rows or []) if any(normalize(k) == key for k in split_keywords(row.get("keywords")))]
    if exact:
        return exact
    return [i for i, row in enumerate(rows or []) if any(key in normalize(k) for k in split_keywords(row.get("keywords")))]


def summary_rows(rows) -> list[dict]:
    """面板要的数据：每行带上「有没有重复」「关键词个数」「是否启用」，前端好标红/统计。"""
    dup = duplicates(rows)
    out: list[dict] = []
    for row in rows or []:
        kws = split_keywords(row.get("keywords"))
        dup_keys = [k for k in kws if normalize(k) in dup]
        out.append(
            {
                "keywords": row.get("keywords") or "",
                "reply": row.get("reply") or "",
                "mode": norm_mode(row.get("mode")),
                "enabled": is_enabled(row.get("enabled")),
                "no": row.get("no"),
                "count": len(kws),
                "duplicated": dup_keys,
            }
        )
    return out


def panel_rows(raw) -> list[dict]:
    """面板编辑区要的行：**保留没写完的行**，否则用户手改配置留下的半行会在面板里"消失"。

    与 `parse()` 的区别有两个：
      * 不丢掉缺回答的行，而是标 `incomplete`，让面板能提示「这一行还差个回答」；
      * **不丢掉被禁用的行** —— 那是用户在面板上亲手关掉的，必须能再打开。
    """
    out: list[dict] = []
    for i, item in enumerate(_iter_items(raw), 1):
        kws, reply, mode, on = _row_of(item)
        if not kws and not reply:
            continue
        out.append(
            {
                "keywords": ",".join(kws),
                "reply": reply,
                "mode": mode,
                "enabled": on,
                # 整张表里的行号：禁用的行被跳过时，面板上的「第 N 行」也不会错位
                "no": i,
                "incomplete": (not kws) or (not reply),
            }
        )
    marked = summary_rows(out)
    for row, m in zip(out, marked):
        row["count"] = m["count"]
        row["duplicated"] = m["duplicated"]
    return out


def inspect(raw) -> dict:
    """诊断用：这份表到底有几行能用、每行为什么不能用（1.9.1）。

    `parse()` 会**静默丢掉**坏行 —— 运行路径上这是对的（不能因为一行没写完就崩），
    但用户排查时就变成了「我明明填了，怎么不回」。所以启动日志和 `/关键词 诊断`
    都要能把「第几行少了什么」说出来。

    2.0.1 起多一类：**被禁用**的行。它不是坏行，但同样「填了却不回」，
    诊断里必须点名，否则用户会以为是自己词写错了。
    """
    usable: list[dict] = []
    problems: list[tuple[int, str]] = []
    disabled: list[int] = []
    total = 0
    for i, item in enumerate(_iter_items(raw), 1):
        total += 1
        kws, reply, mode, on = _row_of(item)
        if not on:
            disabled.append(i)  # 用户自己关的，不算「不完整」
            continue
        if not kws and not reply:
            problems.append((i, "整行空白"))
            continue
        if not kws:
            problems.append((i, "只写了回答、没填关键词"))
            continue
        if not reply:
            problems.append((i, "只填了关键词、没写回答"))
            continue
        usable.append({"keywords": ",".join(kws), "reply": reply, "mode": mode, "no": i})
    dup = duplicates(usable)
    return {
        "total": total,
        "usable": usable,
        "problems": problems,
        "disabled": disabled,
        # 有重复也照常生效（取靠前那行），但要说出来，否则用户以为两行都在工作
        "duplicated": {k: v for k, v in dup.items()},
    }


def _visible(raw) -> list[tuple[int, object]]:
    """`(原始下标, 条目)` 列表，口径与 `panel_rows()` 一致（整行空白的跳过）。

    面板按下标改开关、指令按关键词改开关，两边必须落在**同一串行**上，
    所以这张映射只写一次。
    """
    out: list[tuple[int, object]] = []
    for i, item in enumerate(_iter_items(raw)):
        kws, reply, _mode, _on = _row_of(item)
        if not kws and not reply:
            continue
        out.append((i, item))
    return out


def _conflicts(items_meta, target: int) -> list[tuple[int, str]]:
    """把第 target 行启用后，会与哪些**已启用**行撞词：`[(行下标, 原词), ...]`。

    `items_meta` = `_visible()` 的结果。行下标是 `items_meta` 的下标（0 起）。
    """
    kws, _reply, _mode, _on = _row_of(items_meta[target][1])
    mine = {normalize(k) for k in kws}
    hits: list[tuple[int, str]] = []
    for j, (_raw_i, item) in enumerate(items_meta):
        if j == target:
            continue
        okws, _r, _m, on = _row_of(item)
        if not on:
            continue
        for k in okws:
            if normalize(k) in mine:
                hits.append((j, k))
    return hits


def set_enabled(raw, target, enabled: bool) -> tuple[list | None, str, dict | None]:
    """改一行的开关，返回 `(整张新表, 错误文案, 那一行)`。

    `target` 两种给法：
      * `int` —— `panel_rows(raw)` 里的下标（面板用，与界面上看到的顺序一致）；
      * `str` —— 关键词（指令用，归一化后比较；必须**唯一**命中一行）。

    **只改这一个字段，其它行原样保留** —— 包括没写完的行。这里不做整表 `validate()`：
    用户只是拨个开关，不该因为表里另有一行半成品就整次失败，更不该顺手被清理掉。

    启用时先查重（`_conflicts`）：同一个词挂两个能回话的行，机器不知道该回哪句，
    这种状态必须在**打开的那一刻**拦住，而不是等群里问起来才发现。
    """
    items_meta = _visible(raw)
    if not items_meta:
        return None, "表里还是空的", None

    pos: int | None = None
    if isinstance(target, bool):
        return None, "行号不对", None
    if isinstance(target, int):
        if target < 0 or target >= len(items_meta):
            return None, f"行号超出范围（表里共 {len(items_meta)} 行，可能已经刷新过）", None
        pos = target
    else:
        key = normalize(target)
        if not key:
            return None, "关键词是空的", None
        exact = [j for j, (_i, item) in enumerate(items_meta) if any(normalize(k) == key for k in _row_of(item)[0])]
        if not exact:
            loose = [
                j
                for j, (_i, item)
                in enumerate(items_meta)
                if any(key in normalize(k) for k in _row_of(item)[0])
            ]
            exact = loose
        if not exact:
            return None, f"表里没有含「{target}」的关键词", None
        if len(exact) > 1:
            where = "、".join(
                f"第 {items_meta[j][0] + 1} 行【{_row_of(items_meta[j][1])[0][0]}…】" for j in exact
            )
            return None, f"「{target}」匹配到 {len(exact)} 行（{where}），请用更完整的词", None
        pos = exact[0]

    item = items_meta[pos][1]
    kws, reply, mode, on = _row_of(item)
    if bool(on) == bool(enabled):
        row = {
            "keywords": ",".join(kws),
            "reply": reply,
            "mode": mode,
            "enabled": bool(enabled),
            "no": items_meta[pos][0] + 1,
        }
        return list(_iter_items(raw)), "", row  # 状态没变，原样返回（别白写一次配置）

    if enabled:
        clash = _conflicts(items_meta, pos)
        if clash:
            j, word = clash[0]
            return (
                None,
                f"关键词「{word}」和第 {items_meta[j][0] + 1} 行重复了 —— "
                "同一个词不能挂两个会回话的行，先改掉重复再启用",
                None,
            )

    # 保留原行的其它字段（用户可能手写了额外键），只覆盖开关
    new_row = dict(item) if isinstance(item, dict) else {}
    if not isinstance(item, dict):
        new_row = {"keywords": ",".join(kws), "reply": reply, "mode": mode}
    new_row["enabled"] = bool(enabled)

    items = list(_iter_items(raw))
    items[items_meta[pos][0]] = new_row
    return items, "", {
        "keywords": ",".join(kws),
        "reply": reply,
        "mode": mode,
        "enabled": bool(enabled),
        "no": items_meta[pos][0] + 1,
    }

