# -*- coding: utf-8 -*-
"""
竞赛日报机器人 · 渲染层（S2）

全部文案都做成模板，可在 AstrBot 插件配置里直接改，不需要动代码。
模板里用 {占位符}，渲染时替换；模板被改坏会自动回退，不会导致消息发不出去。

可用占位符
  赛前提醒 remind_template
    {platform}      平台显示名（如 Codeforces）
    {title}         比赛名称
    {datetime}      完整时间 2026-10-14 22:35
    {date}          仅日期   2026-10-14
    {time}          仅时间   22:35
    {minutes}       时长，单位【分钟】（如 120）
    {duration}      时长，人类可读（如 2h15m）
    {url}           比赛链接
    {minutes_ahead} 提前量（如 15）

  每日日报 daily_title / daily_section / daily_item / daily_empty / daily_empty_done
    {platform}      平台显示名        {items}  该平台下的条目（已按行拼好）
    {count}         该平台的比赛数量   {total}  今日比赛总场次
    {time}          比赛时间 22:35    {title}  比赛名称
    {end_time}      结束时间 01:05（1.8.0）      {running} 进行中标记（1.8.0）
    {url}           比赛链接          {date}   日报日期
    （daily_item 默认在比赛下一行附 `🔗{url}`；链接为空时该行自动消失）
    {quote}         今天的名言（已拼成一行，含出处，如「AC 一时爽 —— 算法竞赛圈」）
    {quote_text}    名言正文（不含出处）  {quote_by}  出处
    {quote_cat}     分类中文名（名家名言 / 圈内梗 / 竞赛鸡汤 / 自定义）

  日报的时间口径（1.8.0，用户要求「比赛到点后立即更新日报」）
    * **归属天 = 开赛时刻所在的自然日（北京时间）**，与结束时刻无关（1.8.5，用户 2026-10-27 定）：
      10-26 22:35 开、10-27 01:50 结束的 CF 场属于 **10-26**；10-27 中午正文为空时
      说「今日没有比赛」，而不是「今日比赛已经全部结束啦」
    * **daily_empty_done 只准手动查询用**（1.8.5，用户 2026-10-27 追加）：`/日报`（manual=True）
      才说「今日比赛已经全部结束啦」；主动推送正文为空一律走 daily_empty，
      但**正在进行的场次照常列出并标 running_tag**（与手动一致）
    * 正文只列**还没结束**的比赛：已结束的到点即从日报里消失，改成显示 daily_empty_done
      （「今天已经没有比赛了」）。过滤发生在**渲染时**，所以缓存的赛程不用重抓，
      `/日报` 一查就是最新的 —— 结束时间由 `contest_end_ts()` 现算（endAt 优先，
      其次 startAt + durationMinutes；见 core/sources.py）
    * 正在进行的那条后面自动补一行 `running_tag`（默认 `>正在进行中<`，留空 = 不标）；
      想在别的位置标就把 {running} 写进条目模板
    * 昨天开赛、此刻仍在进行的比赛也会列出来（CF 常在北京时间 22:35 开、次日凌晨结束，
      跨天时段的日报不该把它吞掉）—— 但它只进正文，**不改变归属天**
    * 「明日赛事」区块（daily_tomorrow_section / daily_tomorrow_item /
      daily_tomorrow_empty）**已在 1.8.9 整块移除** —— 用户 2026-10-27：
      「删掉这个明日赛事的模块，后面有未来 N 天就足够了」。想看明天的场次用
      daily_upcoming_section：它天然从明天起算，口径一致，不必再维护两套模板

  名言彩蛋 daily_quote（1.4.0，默认 `〖{quote}〗`，追加在日报最末尾）
    * 内容来自 core/quotes.py 的内置库，按**北京时间当天**抽 —— 同一天刷几次都一样，
      换一天自动换一句（`quote_fixed_daily=False` 时改成每条都重抽）
    * `quote_blocked`（1.6.0）是在面板「名言库」里被屏蔽的 id，命中的句子不会出现
    * 留空 = 整块不显示；也可以把 {quote} 写进 daily_title / daily_empty 换个位置
    * daily_title / daily_section / daily_empty 里都能用上面那四个占位符
      （daily_item 不带 —— 每条比赛后面重复同一句名言没有意义）

  用户战绩 profile_template / profile_week_section / profile_week_item
    {handle}        昵称 / handle      {platform} 平台显示名
    {rating}        当前 Rating        {max_rating} 历史最高 Rating
    {solved}        总过题数           {rank_title} 段位称号（CF 有，牛客为空）
    {url}           个人主页链接       {week}    本周战绩区块（已拼好）
    {days}          统计天数           {week_label} 「本周」等标签

  战绩里的单场比赛 profile_week_item
    {name}          比赛名称           {solved}  过题数
    {total}         总题数             {rank}    排名
    {date} {time}   比赛日期 / 时间     {url}     比赛链接
    {rating_change} Rating 变化（带正负号）

  日报「未来 N 天」里的单场比赛（daily_upcoming_item 与 daily_item 同一套占位符）
    {date} {time}   日期 / 时间         {when}    今日/明日/后天/周六
    {platform}      平台名             {duration} 时长
    {title}         比赛名称           {url}     比赛链接
    {short_date}    10-17（月-日，赛程列表默认用它）

  /赛程 列表 upcoming_title / upcoming_item / upcoming_empty
    {days}          查了几天            {count}  实际列出几场
    {limit}         一次最多列几场       {index}  条目序号（从 1 开始）
    {emoji}         平台小图标          {max_days} 可查天数上限（夹紧提示用）
    其余占位符与 daily_item 完全相同（{title} {time} {date} {weekday} {duration} {url} …）

  /赛程 末尾的「数据获取时间」upcoming_fetch_time（1.8.1，用户要求）
    {fetched_at}    上一次抓到赛程的时刻（22:00；不是今天就带日期 10-15 13:28）
    {fetched_ago}   相对现在多久（刚刚 / 11 分钟前 / 1 小时 20 分钟前 / 1 天 3 小时前）
    {interval_minutes} 后台抓取周期（默认 30 分钟），做「每 {interval_minutes} 分钟自动更新」用
    * 「按照循环的写法」—— 抓取是每隔 refresh_minutes 分钟跑一次的，所以这里给相对时间，
      一眼就能看出这份赛程是刚抓的还是旧的；一般不会超过半小时
    * 数据来自赛程缓存的 meta.generatedAt；某次抓取失败时缓存不覆盖，时间就停在上一次成功那次
    * 留空 = 不显示这行；老缓存里读不到时间也**不显示**（不会冒出 `--:--` 这种噪音）
    * 其余占位符（{days} {count} {limit}）与 upcoming_title 一致

⚠️「未来 N 天」在**两个地方故意不一样**（用户 2026-10-16 明确要求「区分开」）：

  | 地方 | 起算日 | 天数配置 | 理由 |
  |---|---|---|---|
  | 日报末尾的「未来 N 天」区块 | **不含今天**，明天算第 1 天 | `lookahead_days` | 今天的比赛正文里已按平台列过，重复没意义 |
  | `/赛程 N` 指令 | **含今天剩余**，今天算第 1 天 | `upcoming_days` | 手动查赛程时最关心「今晚还有没有比赛」 |

  两者都是**自然日、左闭右开**窗口，实现在 `_daily_future_window()` /
  `_query_future_window()` 里；不要合并成一个函数，那正是被分开的原因。

  （1.8.0 曾让日报区块在「明日赛事」开着时从**后天**起算；1.8.9 删掉那个区块后
  又回到「一律从明天起算」，`_daily_future_window()` 只剩一种口径。）

提示：模板里的占位符同时支持**全角大括号**（｛rating｝）和**中文名**（｛最高Rating｝），
      直接照着手机上看到的格式抄进配置即可，不需要记英文名。
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

try:  # 插件包内导入
    from . import quotes as _quotes
except ImportError:  # 单独 import 这个文件（无包上下文）时的兜底
    import quotes as _quotes  # type: ignore[no-redef]

try:  # 插件包内导入
    from . import notices as _notices
except ImportError:  # 单独 import 这个文件（无包上下文）时的兜底
    import notices as _notices  # type: ignore[no-redef]

TZ_CN = timezone(timedelta(hours=8))

PLATFORM_EMOJI = {"cf": "🔵", "nowcoder": "🟠", "atcoder": "🟣", "luogu": "🟢"}
WEEKDAY_CN = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]

# 全部默认文案。AstrBot 插件配置里的同名项会覆盖这里的值。
DEFAULT_TEMPLATES = {
    "platform_emoji": dict(PLATFORM_EMOJI),
    "platform_names": {
        "cf": "Codeforces",
        "nowcoder": "牛客竞赛",
        "atcoder": "AtCoder",
        "luogu": "洛谷",
    },
    # 赛前提醒：单场时的整条消息模板
    "remind_template": (
        "⏰ {platform} 比赛即将开始\n"
        "🏷 {title}\n"
        "🕐 {datetime}（北京时间）\n"
        "⌛️时长{minutes}分钟\n"
        "🔗 {url}\n"
        "🚩大家加油哦"
    ),
    # 赛前提醒（1.9.7）：**同一轮扫描里要发给同一个群的多场比赛合并成一条**。
    # 撞点是常态 —— CF / 牛客 / 其它平台经常整点同时开赛，原来一个群会连收好几条，
    # 群里像被刷屏。下面四个键只在「多场」时生效；**单场仍然只认 remind_template**，
    # 所以升级不会改变单场提醒的观感，用户自定义的 remind_template 也照旧。
    "remind_group_title": "⏰ 有 {count} 场比赛即将开始",          # 留空 = 不加标题
    "remind_group_item": (
        "{emoji} {platform}\n"
        "🏷 {title}\n"
        "🕐 {datetime}（北京时间）\n"
        "⌛️时长{minutes}分钟\n"
        "🔗 {url}"
    ),
    "remind_group_divider": "\n\n",                              # 条目之间（留空 = 单换行）
    "remind_group_footer": "🚩大家加油哦",                        # 只出现一次（留空 = 不加）
    # 每日日报（每条比赛后面换行附上链接，和赛前提醒保持一致的观感）
    "daily_title": "🌅 今日比赛日报",
    "daily_section": "— {platform} —\n{items}",
    "daily_item": "⏰{time} {title}\n🔗{url}",
    "daily_empty": "今日没有Codeforces与牛客的竞赛，但依旧要坚持学习哦(*^-^)ﾉ🎉",
    # 今天的比赛**都结束了**时用它（1.8.0）：比赛到点就从正文消失，全没了就换这句话
    "daily_empty_done": "今日比赛已经全部结束啦，明天继续加油哦(*^-^)ﾉ🎉",
    # 正在进行的比赛，在条目后面补一行（1.8.0；留空 = 不标）
    "running_tag": ">正在进行中<",
    # （1.8.9 移除了「明日赛事」daily_tomorrow_*：和下面的「未来 N 天」重复，
    #   用户要的就是后者 —— 它从明天起算，本来就把明天含在里面）
    # 可选：要不要在日报末尾追加「未来 N 天」。留空 = 不显示（默认）
    "daily_upcoming_section": "",
    "daily_upcoming_item": "{date} {time} {platform} {title}\n🔗{url}",
    # 日报名言彩蛋（1.4.0）：默认追加在日报最末尾，形如 〖AC 一时爽，一直 AC 一直爽〗
    # 留空 = 整块不显示；想换位置就把 {quote} 直接写进 daily_title / daily_empty / daily_section
    "daily_quote": "〖{quote}〗",
    # 日报附加通知的分割线（1.8.8）：通知接在**整条日报最后**，与正文隔一条线。
    # 留空 = 不加线，通知直接接在最后一行后面（清空这个键是**有意义**的，
    # 所以它登记在 EMPTY_MEANINGFUL 里，不会被「留空即用默认」的规则吃掉）
    "daily_notice_divider": "---",
    # ---- /赛程 指令（未来 N 天列表）----
    "upcoming_title": "📅 未来 {days} 天 · 共 {count} 场",
    "upcoming_item": "{short_date} {time} {weekday}  {emoji} {title}  {duration}\n🔗{url}",
    "upcoming_empty": "📅 未来 {days} 天没有找到比赛",
    "upcoming_nodata": "📭 还没有赛程数据，正在抓取，请稍后再试",
    "upcoming_capped_note": "\n\nℹ️ 最多只能查看 {max_days} 天内的赛程，已按 {days} 天显示",
    # 1.8.1：回复末尾报一句「这份赛程是什么时候抓的」（留空 = 不显示）
    "upcoming_fetch_time": "☁️💡🎈数据获取时间：{fetched_at}（{fetched_ago}）",
    # ---- 用户战绩查询（/cf、/nk）----
    "profile_template": (
        "💡{handle}\n"
        "🎈Rating：{rating}\n"
        "☁️最高Rating：{max_rating}\n"
        "🔺总过题：{solved}\n"
        "{week}"
    ),
    "profile_week_section": "— 本周比赛战绩 —\n{items}",
    "profile_week_item": "🔸{name}\n✅{solved}/{total}🚩排名：{rank}",
    # 留空 = 本周没比赛时不显示整块（默认）
    "profile_week_empty": "",
    # 可选：底部小字（如数据来源、更新时间）。留空 = 不显示（默认）
    "profile_note": "",
}

# 留空「有意义」的模板项 —— 合并配置时不回退成默认值
EMPTY_MEANINGFUL = {
    "daily_upcoming_section",
    "daily_empty_done",
    "running_tag",
    "daily_quote",
    "profile_week_empty",
    "profile_note",
    "upcoming_capped_note",
    "upcoming_fetch_time",
    "daily_notice_divider",
    # 1.9.7：合并提醒的标题 / 分隔 / 结尾，留空都是**有意义**的（不加这一块）
    "remind_group_title",
    "remind_group_footer",
    "remind_group_divider",
}

# 全部标准占位符名。模板里写这些名字（任意大小写）时原样保留，不做别名转换。
STANDARD_KEYS = {
    "handle", "uid", "platform", "source", "rating", "max_rating", "solved",
    "rank_title", "url", "days", "week_label", "week", "items", "count", "date",
    "title", "time", "datetime", "minutes", "duration", "minutes_ahead", "total",
    "when", "weekday", "short_date", "emoji", "index", "max_days", "limit",
    "name", "rank", "rating_change",
    # 1.8.0：结束时间 / 进行中标记
    "end_time", "running",
    # 1.8.1：/赛程 末尾的「数据获取时间」
    "fetched_at", "fetched_ago", "interval_minutes",
    # 日报名言彩蛋（daily_quote / daily_title 等）
    "quote", "quote_text", "quote_by", "quote_cat",
    # 权限拒绝文案（deny_template）用
    "cmd", "user", "user_id", "level", "need",
}

# 占位符别名：**只收中文名和明确变体**，标准英文名一律不列（避免 {time} 被误映射）。
# 这样用户可以直接把手机里看到的 ｛最高Rating｝ 原样抄进配置。
PLACEHOLDER_ALIASES = {
    "handle": ("昵称", "用户名", "姓名", "用户", "选手"),
    "rating": ("分数", "当前分数", "当前rating", "rating值"),
    "max_rating": ("maxrating", "最高rating", "最高分", "历史最高"),
    "solved": ("problems", "过题数", "总过题", "通过数", "已通过", "ac数", "解题数"),
    "total": ("总题数", "题目总数", "problemcount", "题目数"),
    "rank": ("排名", "名次", "ranking", "rating排名"),
    "name": ("比赛名称", "赛事名称", "比赛名", "contest", "contestname", "比赛"),
    "date": ("日期", "day"),
    "platform": ("平台", "站点"),
    "rank_title": ("段位", "称号", "头衔"),
    "url": ("链接", "主页", "地址"),
    "week": ("战绩", "比赛战绩", "本周战绩"),
    "week_label": ("标签",),
    "days": ("天数",),
    "items": ("条目", "列表"),
    "count": ("数量", "场次"),
    "rating_change": ("分数变化", "rating变化", "变化"),
    "duration": ("时长",),
    "minutes": ("分钟数",),
    "end_time": ("结束时间", "打完时间"),
    "running": ("进行中标记", "比赛状态"),
    # 1.8.1：/赛程 末尾的「数据获取时间」
    "fetched_at": ("数据获取时间", "抓取时间", "数据时间", "更新时间", "数据更新时间"),
    "fetched_ago": ("距今多久", "多久前", "数据新鲜度", "抓取于"),
    "interval_minutes": ("抓取周期", "刷新周期", "更新间隔"),
    "datetime": ("完整时间",),
    "when": ("是哪天", "相对日期"),
    "weekday": ("星期", "周几"),
    "minutes_ahead": ("提前量",),
    # 日报名言彩蛋
    "quote": ("名言", "金句", "句子"),
    "quote_text": ("名言正文", "金句正文", "名言内容"),
    "quote_by": ("名言出处", "出处", "作者"),
    "quote_cat": ("名言分类",),
    # 权限拒绝文案（deny_template）
    "cmd": ("指令", "命令", "指令名"),
    "user_id": ("用户id", "qq号", "id"),
    "user": ("用户名",),
    "level": ("权限等级",),
    "need": ("所需权限", "权限要求"),
}

_ALIAS_TO_STD: dict = {}
for _std, _names in PLACEHOLDER_ALIASES.items():
    for _n in _names:
        _ALIAS_TO_STD[_n.lower()] = _std

_FULLWIDTH_BRACES = str.maketrans({"｛": "{", "｝": "}"})
_RE_ANY_PLACEHOLDER = re.compile(r"\{([^{}]{1,24})\}")

# 字面量转义序列 -> 真字符。只处理这三个，绝不动其他反斜杠
# （用户文案里可能有正常反斜杠，比如路径或颜文字）。
_UNESCAPES = {"\\n": "\n", "\\r": "\r", "\\t": "\t"}
# 双层转义优先匹配（WebUI 会把用户写的 \n 再转义一层变成 \\n），
# 交替分支保证 \\n 一次换干净，不会残留孤立的反斜杠
_RE_ESCAPE = re.compile(r"\\\\[nrt]|\\[nrt]")
_ESCAPE_MAX_PASSES = 3  # 少数 WebUI 会把反斜杠再转义一层（\\n），多跑两遍兜住


def _unescape_newlines(text: str) -> str:
    r"""把配置里写死的**字面量** `\n` 转成真换行。

    为什么需要：AstrBot 的配置框存的是原样字符串 —— 用户在里面打 `\n` 得到的是
    两个字符（反斜杠 + n），不是换行符。直接渲染就会在群里外显成一行里的 `\n`
    （实测已出现：`— 本周比赛战绩 —\n这周还没参加比赛哦`）。

    处理范围很窄，只认 \n \r \t（含双层转义的 \\n）；其他反斜杠一律原样保留。
    """
    if not isinstance(text, str) or "\\" not in text:
        return text
    for _ in range(_ESCAPE_MAX_PASSES):
        new = _RE_ESCAPE.sub(lambda m: _UNESCAPES["\\" + m.group(0)[-1]], text)
        if new == text:
            break
        text = new
    return text


def _normalize_tpl(tpl: str) -> str:
    """把模板归一化（用户怎么写都能正确渲染）：

    - 字面量 `\n` / `\r` / `\t` -> 真换行/制表符（配置框里打 `\n` 不会外显）
    - 全角括号 ｛｝ -> 半角 {}（用户从手机格式里直接抄过来也能用）
    - 中文名 / 变体 -> 标准占位符名（｛最高Rating｝ -> {max_rating}、{problems} -> {solved}）
    - 标准名本身优先，原样保留（保证 {time} 不会被当成「日期」）
    - 认不出的占位符原样保留，交给 _safe_format 的降级分支处理
    """
    if not isinstance(tpl, str) or not tpl:
        return tpl
    normalized = _unescape_newlines(tpl).translate(_FULLWIDTH_BRACES)

    def _sub(m: re.Match) -> str:
        raw = m.group(1).strip()
        if not raw:
            return m.group(0)
        low = raw.lower()
        if raw in STANDARD_KEYS:
            return "{" + raw + "}"
        if low in STANDARD_KEYS:
            return "{" + low + "}"
        std = _ALIAS_TO_STD.get(low)
        if std is None:
            return "{" + raw + "}"
        return "{" + std + "}"

    return _RE_ANY_PLACEHOLDER.sub(_sub, normalized)


def _dt(ts: int) -> datetime:
    return datetime.fromtimestamp(ts, TZ_CN)


def _fmt_duration(minutes) -> str:
    if not minutes:
        return ""
    h, m = divmod(int(minutes), 60)
    if h and m:
        return f"{h}h{m:02d}m"
    if h:
        return f"{h}h"
    return f"{m}m"


_RE_PLACEHOLDER = _RE_ANY_PLACEHOLDER  # 兼容中文占位符名

_RE_MULTI_NL = re.compile(r"\n{3,}")


def _fmt_num(v, dash: str = "—") -> str:
    """数字显示：None 显示占位符，浮点整数去掉 .0（牛客 rating 是 4017.0）。"""
    if v is None or v == "":
        return dash
    if isinstance(v, bool):
        return str(v)
    if isinstance(v, float):
        return str(int(v)) if v.is_integer() else f"{v:g}"
    return str(v)


def _tidy(text: str) -> str:
    """可选区块（如「本周战绩」）关闭时，模板里会残留空行，这里压掉。"""
    return _RE_MULTI_NL.sub("\n\n", (text or "").replace("\r\n", "\n")).strip()


def _safe_format(tpl: str, **kw) -> str:
    """安全格式化：模板被改坏（多写了 `{` 之类）也不抛异常。

    先用 str.format；失败则退化为正则替换，缺失的占位符替换成空串。
    """
    if not isinstance(tpl, str):
        return ""
    try:
        return tpl.format(**kw)
    except Exception:  # noqa: BLE001 模板写坏属于用户输入问题，不能让它炸掉消息
        return _RE_PLACEHOLDER.sub(lambda m: str(kw.get(m.group(1).strip(), "")), tpl)


def merge_templates(user_tpl: dict | None) -> dict:
    """合并用户配置与默认模板，并把占位符归一化。

    空串 / 空 dict 视为「没填」，回退默认值。
    例外见 EMPTY_MEANINGFUL —— 那些项留空是**有意义**的（表示关闭该区块）。
    """
    t = dict(DEFAULT_TEMPLATES)
    if user_tpl:
        for k, v in user_tpl.items():
            if v is None:
                continue
            if k in EMPTY_MEANINGFUL:
                t[k] = v if isinstance(v, str) else ""
                continue
            if isinstance(v, str) and not v.strip():
                continue
            if isinstance(v, dict) and not v:
                continue
            t[k] = v
    for k, v in list(t.items()):
        if isinstance(v, str) and v:
            t[k] = _normalize_tpl(v)
    return t


def render_text(tpl: str, **kw) -> str:
    """渲染一条**自定义文案**（非赛程/战绩对象），供权限拒绝提示这类模板使用。

    与消息模板同样宽容：字面量 `\\n` 会变成真换行、全角括号 ｛｝ 可用、
    中文占位符（｛指令｝｛用户ID｝）会自动映射到标准名；模板写坏也不抛异常。
    """
    if not isinstance(tpl, str) or not tpl:
        return ""
    return _safe_format(_normalize_tpl(tpl) or "", **kw)


def render_config_text(tpl: dict | None, key: str, **kw) -> str:
    """按配置项名渲染一条独立文案（如 /赛程 的「夹紧提示」）。

    为什么要单独一个入口：main.py 拿到的 `tpl` 是**未合并**的原始配置
    （没填的项是 None，合并发生在各 render_* 内部）。直接 `tpl.get(key)` 会拿到
    None，配置里没填的文案就永远不显示 —— 这里统一先与默认值合并再渲染。
    留空（EMPTY_MEANINGFUL 里的项）依然表示「不显示」。
    """
    t = merge_templates(tpl)
    return render_text(t.get(key) or "", **kw)


def _platform_name(t: dict, source: str) -> str:
    names = t.get("platform_names") or {}
    try:
        return names.get(source) or source
    except AttributeError:
        return source


# 「区块模板里必须有 {items}」的兜底：认英文名与常见中文别名
_RE_ITEMS_KEY = re.compile(r"\{\s*(items|entry|列表|条目|条目列表|赛程|比赛列表|内容)\s*\}")


def _with_items(tpl: str) -> str:
    """区块模板漏写 {items} 时自动补上，避免「只有标题、一条内容都没有」。

    实测踩坑（2026-10-16 用户反馈「设置了明日赛事但回答里没有」）：
    `daily_upcoming_section` 填成 `— 明日赛事 Tomorrow —`，漏了 {items}，
    渲染出来就只有一个标题，比赛一条都不显示 —— 数据其实是好的，找半天找不到原因。
    这类「看着像坏了、其实少个占位符」的坑不值得让用户自己排查，直接兜住：
    模板非空但没有 {items}（或中文别名）时，在末尾补一行 {items}。
    """
    tpl = tpl or ""
    if not tpl.strip() or _RE_ITEMS_KEY.search(tpl):
        return tpl
    return tpl.rstrip() + "\n{items}"


# 「只有标签没有值」的残行：链接为空时 `🔗{url}` 会剩下一行光秃秃的 🔗。
# 这类行直接删掉，比让用户去写条件模板省事（默认日报模板末尾就是 🔗{url}）。
_RE_LINK_ONLY_LINE = re.compile(r"^[ \t]*(?:🔗|🔗️|🖇|链接|link)[:：]?[ \t]*$", re.IGNORECASE)

# 「条目模板里有没有链接占位符」的判定（中文别名在归一化阶段已转成 url）
_RE_URL_KEY = re.compile(r"\{\s*url\s*\}")


def _with_url(tpl: str, attach: bool = True) -> str:
    """条目模板漏写 `{url}` 时自动补一行 `🔗{url}`。

    为什么要兜：老版本安装的配置里 `daily_item` 存着旧默认值 `⏰{time} {title}`，
    升级后不会自动变成新的默认值，用户会觉得「说好的链接呢」——和当初
    `daily_upcoming_section` 漏写 {items} 是同一类坑，直接兜住最省事。

    `daily_item_attach_url` 设为 false 时完全不插手，模板怎么写就怎么输出。
    """
    tpl = tpl or ""
    if not attach or not tpl.strip() or _RE_URL_KEY.search(tpl):
        return tpl
    return tpl.rstrip() + "\n🔗{url}"


def _clean_item(text: str) -> str:
    """清掉比赛条目里的空链接残行，压掉首尾空行。"""
    if not text:
        return ""
    lines = [ln for ln in text.replace("\r\n", "\n").split("\n") if not _RE_LINK_ONLY_LINE.match(ln)]
    return "\n".join(lines).strip()


def _render_item(
    t: dict, key: str, c: dict, now_ts: int | None = None, extra_kw: dict | None = None
) -> str:
    """渲染一条比赛条目：套模板 + 自动补链接 + 清掉空链接残行 + 进行中标记。

    进行中的标记（1.8.0，用户要求「正在进行的那项后面加一行 >正在进行中<」）：
    模板里**没写** `{running}` 时自动补一行；写了就用模板里的位置，不重复补。
    判定同样走 `is_running()`（绝对时间戳，跨天场次也算得准）。

    extra_kw 给调用方补额外占位符（/赛程 的 {emoji} / {index}）。
    """
    tpl = _with_url(t.get(key) or "", bool(t.get("item_attach_url", True)))
    kw = _item_kwargs(c, t, now_ts)
    if extra_kw:
        kw.update(extra_kw)
    text = _clean_item(_safe_format(tpl, **kw))
    # 自动补标记：模板里没写 {running} 时才补。
    # 这里用 strip() 只影响**自动补**的那一行（用户可能给 running_tag 写了首尾空格
    # 来配 `{title}{running}` 这种内联写法，占位符值必须原样保留，不能提前洗掉）。
    tag = (kw.get("running") or "").strip()
    if tag and tag not in text:
        text = f"{text}\n{tag}"
    return text


def _item_kwargs(c: dict, t: dict, now_ts: int | None = None) -> dict:
    """渲染单条比赛时可用的占位符。now_ts 作为 {when} 的相对日期基准。"""
    dt = _dt(c["startAt"]) if c.get("startAt") else None
    minutes = c.get("durationMinutes")
    end = contest_end_ts(c)
    return {
        "title": c.get("title", ""),
        "time": dt.strftime("%H:%M") if dt else "--:--",
        "date": dt.strftime("%Y-%m-%d") if dt else "--",
        "short_date": dt.strftime("%m-%d") if dt else "--",
        "datetime": dt.strftime("%Y-%m-%d %H:%M") if dt else "--",
        "weekday": WEEKDAY_CN[dt.weekday()] if dt else "--",
        "when": _when_label(dt, now_ts) if dt else "--",
        "minutes": minutes if minutes else "未知",
        "duration": _fmt_duration(minutes),
        "end_time": _dt(end).strftime("%H:%M") if end else "--:--",
        # 正在进行时的标记文本（不在进行中/模板留空 -> 空串）。
        # 原样给，不 strip —— 用户可能在 running_tag 里留首尾空格做内联排版。
        "running": (str(t.get("running_tag") or "") if now_ts and is_running(c, now_ts) else ""),
        "url": c.get("url", ""),
        "platform": _platform_name(t, c.get("source", "")),
        "source": c.get("source", ""),
        # 1.9.7：合并提醒里用平台方块 emoji 打头，一眼能分清哪几场是哪个平台。
        # 单场模板里写 {emoji} 同样可用（以前写它只会得到空串）。
        "emoji": (t.get("platform_emoji") or {}).get(c.get("source", ""), ""),
    }


def _when_label(dt, now_ts: int | None = None) -> str:
    """相对日期标签：今日 / 明日 / 后天 / 周六（更远的就报星期）。

    「未来 N 天」区块里每条都带一下日期归属，用户一眼知道是哪天，
    不用去看 {date} 的具体数字。

    基准**必须**用渲染时传进来的 now_ts，不能用真实时钟：日报是按某个时间点
    渲染的，两者在跨天边界会不一致（实测：15:03 的条目被判成「明日」）。
    """
    if dt is None:
        return "--"
    base = _dt(now_ts) if now_ts else datetime.now(TZ_CN)
    delta = (dt.date() - base.date()).days
    if delta == 0:
        return "今日"
    if delta == 1:
        return "明日"
    if delta == 2:
        return "后天"
    return WEEKDAY_CN[dt.weekday()]


def _midnight(ts: int, plus_days: int = 0) -> int:
    """ts 所在自然日的零点（北京时区），再往后推 plus_days 天。"""
    d = _dt(ts).replace(hour=0, minute=0, second=0, microsecond=0)
    return int((d + timedelta(days=plus_days)).timestamp())


# ------------------------------------------------------------------ 比赛时间口径（1.8.0）

# 时长未知时的兜底：CF / 牛客正常都会给时长，真缺了就按常见场次估一个，
# 免得这场比赛永远「不结束」、一直挂在日报正文里。
DEFAULT_DURATION_MINUTES = 180


def contest_end_ts(c: dict) -> int | None:
    """比赛的**结束时间**（UTC 秒）；算不出来返回 None。

    优先用抓取时写好的 `endAt`（core/sources.py 1.8.0 起会填），没有就现算
    `startAt + durationMinutes * 60`（老缓存里没 endAt，但有时长，同样能用）；
    时长也缺就按 `DEFAULT_DURATION_MINUTES` 估。

    ⚠️ **一律用绝对时间戳比较，绝不按自然日截断**：CF 的场次常在北京时间 22:35 开、
    次日凌晨才结束（用户 2026-10-16 特别提到「注意 cf 的 utc+8 时区可能跨越天数」）。
    谁想判断「结束了没」，都请调 `is_ended()` / `is_running()`，不要自己拿 date() 比。
    """
    st = c.get("startAt")
    if not st:
        return None
    end = c.get("endAt")
    if end:
        try:
            return int(end)
        except (TypeError, ValueError):
            pass
    mins = c.get("durationMinutes")
    try:
        mins = int(mins) if mins else DEFAULT_DURATION_MINUTES
    except (TypeError, ValueError):
        mins = DEFAULT_DURATION_MINUTES
    return int(st) + max(1, mins) * 60


def is_running(c: dict, now_ts: int) -> bool:
    """此刻是否**正在进行**（已开赛、还没结束）。"""
    st = c.get("startAt")
    end = contest_end_ts(c)
    if not st or not end:
        return False
    return int(st) <= int(now_ts) < end


def is_ended(c: dict, now_ts: int) -> bool:
    """此刻是否**已经结束**（到点后就不该再出现在日报里）。"""
    end = contest_end_ts(c)
    return bool(end) and int(now_ts) >= end


def _daily_future_window(now_ts: int, days: int) -> tuple[int, int]:
    """**日报「未来 N 天」区块**的窗口：`[明天 00:00, 明天 00:00 + N 天)`。

    不含今天，明天算第 1 天（用户口径）。今天的比赛日报正文里已经按平台列过了，
    这里再出现一次就是重复，所以从明天零点起算。

    （1.8.0 曾有 `start_offset=2` 的写法，让窗口在产品内置的「明日赛事」区块
    开着时从后天起算，避免明天被列两遍；1.8.9 把那个区块整块删掉后，
    这里也就只剩「从明天起算」一种口径。）

    窗口按自然日切、左闭右开；不能从当前时刻往后推 N×24 小时——那样最后一天
    会被截断（23:00 查「未来 1 天」，明天 23:59 的比赛反而看不到）。
    """
    lo = _midnight(now_ts, 1)
    return lo, lo + max(0, int(days)) * 86400


def _query_future_window(now_ts: int, days: int) -> tuple[int, int]:
    """**`/赛程 N` 指令**的窗口：`[现在, 明天 00:00 + (N-1) 天)`。

    与日报区块**故意区别对待**（用户 2026-10-16 要求「区分开」）：
    `/赛程` 是用户当场手动查的，最关心的就是**今晚**那场，所以含今天剩余场次。
    计数方式 = 从今天起共 N 个自然日，今天只算还没开赛的
      * N=1 -> 今天剩下的（到今晚 24:00 为止）
      * N=2 -> 今天剩下的 + 明天一整天
      * N=7 -> 今天剩下的 + 明天起 6 天
    已开赛/已结束的自然被 `now_ts` 挡在外面。
    """
    hi = _midnight(now_ts, 1) + max(0, int(days) - 1) * 86400
    return now_ts, hi


# ======================= 赛前提醒 =======================

def render_reminder(c: dict, now_ts: int, lead_minutes: int = 15, tpl: dict | None = None) -> str:
    """赛前提醒。默认格式：

        ⏰ Codeforces 比赛即将开始
        🏷 Educational Codeforces Round 195 (Rated for Div. 2)
        🕐 2026-10-14 22:35（北京时间）
        ⌛️时长120分钟
        🔗 https://codeforces.com/contest/2276
        🚩大家加油哦
    """
    t = merge_templates(tpl)
    kw = _item_kwargs(c, t, now_ts)
    kw["minutes_ahead"] = lead_minutes
    return _safe_format(t["remind_template"], **kw)


def render_reminder_group(
    contests: list[dict], now_ts: int, lead_minutes: int = 15, tpl: dict | None = None
) -> str:
    """多场比赛的赛前提醒 —— **同一时刻开赛的几场合并成一条消息**（1.9.7）。

    为什么需要它：CF / 牛客 / 其它平台整点撞车是常态，原来的实现是「一场一条」，
    同一个群会连收 3~4 条几乎一样的提醒，等于自己刷自己的屏。

    **只有 1 场时直接走 `render_reminder`** —— 单场观感与旧版逐字节一致，
    用户自定义的 `remind_template` 继续生效，升级不会让常见情形变样。

    多场时是三段结构，都可以单独改、也可以留空（见 EMPTY_MEANINGFUL）：

        {remind_group_title}     默认「⏰ 有 3 场比赛即将开始」
        {remind_group_item}      每场一段，平台 emoji 打头
        {remind_group_footer}    默认「🚩大家加油哦」，整条消息里只出现一次

    条目按「开赛时刻 → 平台 → 标题」排序：同一批的顺序稳定，群里每次看到一致。
    """
    items = [c for c in (contests or []) if isinstance(c, dict)]
    if not items:
        return ""
    if len(items) == 1:
        return render_reminder(items[0], now_ts, lead_minutes, tpl=tpl)

    t = merge_templates(tpl)
    ordered = sorted(
        items,
        key=lambda c: (
            int(c.get("startAt") or 0),
            str(c.get("source") or ""),
            str(c.get("title") or ""),
        ),
    )
    blocks = [_safe_format(t.get("remind_group_item") or "{title}", **_item_kwargs(c, t, now_ts))
              for c in ordered]

    sep = t.get("remind_group_divider")
    # 留空（EMPTY_MEANINGFUL 里）表示「不要空行」，退回单换行 —— 而不是把条目粘成一坨
    body = (sep if isinstance(sep, str) and sep else "\n").join(blocks)

    parts: list[str] = []
    title = _safe_format(t.get("remind_group_title") or "", count=len(blocks)).strip()
    if title:
        parts.append(title)
    parts.append(body)
    footer = (t.get("remind_group_footer") or "").strip()
    if footer:
        parts.append(footer)
    return "\n\n".join(parts)


# ======================= 每日日报 =======================


def _quote_kwargs(
    now_ts: int,
    *,
    quote=None,
    pool=None,
    cats=None,
    blocked=None,
    with_source: bool = True,
    fixed_daily: bool = True,
) -> dict:
    """日报名言彩蛋的四个占位符。

    * `quote` 显式给了字符串就直接用它（用户指定 / 测试用固定值）。
    * 否则按**北京时间自然日**抽一条 —— 同一天稳定：定时推送、`/日报`、
      `/推送测试` 连点、多个群分别渲染，看到的都是同一句；换一天自动换。
      `fixed_daily=False` 时改成真正的「每次渲染都重抽」（用户要求「每条都不同」时用）。
    * `blocked` 是用户在面板里屏蔽掉的名言 id（1.6.0）—— 被屏蔽的句子不参与抽取。
    * 抽不到时四个键都给空串（不是不给键）—— 模板里写了 `{quote}` 却拿不到键，
      `str.format` 会抛 KeyError，虽然 `_safe_format` 能兜住，但那条路会顺手把
      其它缺失占位符也吞成空串，代价太高，不如这里保证键始终存在。
    """
    if isinstance(quote, str) and quote.strip():
        q = {"text": quote.strip(), "by": "", "cat": "custom"}
    else:
        seed = _quotes.date_seed(now_ts) if fixed_daily else None
        q = _quotes.pick_quote(seed, cats=cats, extra=pool, blocked=blocked)
    if not q:
        return {"quote": "", "quote_text": "", "quote_by": "", "quote_cat": ""}
    return {
        "quote": _quotes.format_quote(q, with_source),
        "quote_text": q.get("text") or "",
        "quote_by": q.get("by") or "",
        "quote_cat": _quotes.cat_label(q.get("cat")),
    }


def render_daily(
    contests: list[dict],
    now_ts: int,
    generated_at: str = "",
    tpl: dict | None = None,
    platform_order: list | None = None,
    lookahead_days: int = 7,
    quote: str | None = None,
    quote_pool: list | None = None,
    quote_cats: list | None = None,
    quote_blocked: list | None = None,
    quote_source: bool = True,
    quote_fixed_daily: bool = True,
    notices: list | None = None,
    manual: bool = False,
) -> str:
    """每日日报。按平台分组，**没有比赛的平台不显示**。

        🌅 今日比赛日报
        — Codeforces —
        ⏰22:35 Educational Codeforces Round 195 (Rated for Div. 2)
        🔗https://codeforces.com/contest/2276

        — 牛客竞赛 —
        ⏰19:00 牛客周赛165
        🔗https://ac.nowcoder.com/acm/contest/90001

        〖你的 rating 会掉，你会的东西不会。〗

    今天完全没有比赛时，只输出 daily_empty 那一段（名言照常追加）；
    **今天的比赛已经全部结束**时改用 daily_empty_done（1.8.0，用户要求：
    「已经结束的比赛不该再出现在日报里，然后回一句今天已经没有比赛了」）
    —— 但这句**只给手动查询**（`manual=True`，即 `/日报`），主动推送永远不用它（1.8.5）。
    平台顺序遵循配置的 sources 顺序（默认 cf -> nowcoder）。

    `manual` 的两个口径（用户 2026-10-27 追加的规则，1.8.5）：
      * `manual=True`（`/日报` 手动 @ 触发）：今天开赛的场次**都已在缓存里且都已结束**时，
        才敢说「今日比赛已经全部结束啦」；今天还有进行中的 → 正常日报 + 正在进行中标记；
        今天压根没排比赛 → 「今日没有比赛」。
      * `manual=False`（默认；定时推送 `_push_daily_to_subscribers`、`/推送测试`、面板测试）：
        **不允许**说「今日比赛已经全部结束啦」—— 正文为空一律走 daily_empty。
        主动消息不能替群里宣布「今天到此为止」：漏抓一场 / 临时加一场，那句话就是错的。
        有进行中的比赛照常列出来并标 running_tag（这条与手动一致）。

    「比赛归属哪一天」的唯一口径（用户 2026-10-27 定，1.8.5 落地）：
      **按开赛时刻的自然日（北京时间）认定，与结束时刻无关。**
      所以 10-26 22:35 开、10-27 01:50 结束的 CF 场属于 **10-26**；
      10-27 中午的日报正文为空时，说「今日没有比赛」，不是「今日比赛已经全部结束啦」。

    1.8.0 的时间口径（用户要求「到点立即更新日报」）：
      * 正文只列**还没结束**的比赛（未开始 + 正在进行），已结束的到点即消失 ——
        过滤发生在**渲染时**，所以缓存的赛程不用重新抓，`/日报` 一查就是最新的；
      * 正在进行的那条后面会补一行 running_tag（默认 `>正在进行中<`）；
      * 昨天开赛、此刻仍在进行的（CF 22:35 开、次日凌晨结束）也会列出来，
        否则跨天时段查日报会把正在进行的那场凭空吞掉。**但它不改变归属天**
        （1.8.5）：只进正文，不参与「今天有没有过比赛」的判定；
      * 正文之后可选接「未来 N 天」（daily_upcoming_section，从**明天**起算）。
        1.8.0 曾另有一块内置的「明日赛事」，1.8.9 已整块删掉 —— 用户 2026-10-27：
        「删掉这个明日赛事的模块，后面有未来 N 天就足够了」。
    """
    t = merge_templates(tpl)
    order = list(platform_order or ["cf", "nowcoder"])
    today = _dt(now_ts).date()
    date_cn = f"{today.month}月{today.day}日"
    qk = _quote_kwargs(
        now_ts,
        quote=quote,
        pool=quote_pool,
        cats=quote_cats,
        blocked=quote_blocked,
        with_source=quote_source,
        fixed_daily=quote_fixed_daily,
    )

    # 「今天有过比赛」（用来区分「本来就没有」和「都比完了」）：
    #   **只看开赛时刻是不是今天**，与结束时刻无关 —— 归属天口径（1.8.5）。
    #
    #   ⚠️ 1.8.2 曾经把「结束时刻落在今天」也算成今天有比赛，用来给「昨天 22:35 开、
    #   今天凌晨 01:05 结束」的 CF 跨天场兜底。这条**已被 2026-10-27 的口径推翻**：
    #   那种场次属于**昨天**，不属于今天。原来的写法会让每场 CF 跨天场都把第二天
    #   默认成「今天有比赛」，于是第二天中午（比赛早打完了、今天也没有新场）的日报
    #   会说「今日比赛已经全部结束啦」——用户实测撞上，要的是「今日没有比赛」。
    today_all = [
        c for c in contests if c.get("startAt") and _dt(c["startAt"]).date() == today
    ]
    # 正文 = 今天开赛、还没结束的（未开始 + 正在进行）
    body = [c for c in today_all if not is_ended(c, now_ts)]
    # 跨天场次：昨天开赛、此刻仍在进行 —— 也要显示（CF 常见）。
    # 用户 2026-10-27 确认：这类场次**保留显示**（「比赛还在打」这个事实不能丢），
    # 但归属天仍算昨天，所以它只进正文，**不**参与上面的「今天有没有过比赛」判定。
    crossing = [
        c
        for c in contests
        if c.get("startAt")
        and _dt(c["startAt"]).date() != today
        and is_running(c, now_ts)
    ]
    body.extend(crossing)
    body.sort(key=lambda x: x["startAt"])

    head = _safe_format(t["daily_title"], date=date_cn, total=len(body), **qk)

    if body:
        # 按平台分组；平台顺序遵循配置，未登记的源追加在后面
        groups: dict = {}
        for c in body:
            groups.setdefault(c.get("source", ""), []).append(c)
        ordered = [s for s in order if s in groups] + [s for s in groups if s not in order]

        sections = []
        for src in ordered:
            items = groups[src]
            item_text = "\n".join(_render_item(t, "daily_item", c, now_ts) for c in items)
            sections.append(
                _safe_format(
                    _with_items(t["daily_section"]),
                    platform=_platform_name(t, src),
                    source=src,
                    count=len(items),
                    items=item_text,
                    **qk,
                )
            )
        out = head + "\n" + "\n\n".join(sections)
    else:
        # 「今天压根没有比赛」和「今天的都比完了」说不同的话 —— 但**只有手动查询**才准这么说
        # （用户 2026-10-27 追加，1.8.5）：
        #   * 手动 `/日报`（manual=True）：今天开赛的场次都在缓存里、且都已经结束 →
        #     用 daily_empty_done（「今日比赛已经全部结束啦」）。这句话等于替群里
        #     「宣布今天到此为止」，只有用户主动问了、插件才能确信地答；
        #   * 主动推送（manual=False，**默认**）：一律 daily_empty。定时消息不该替用户
        #     下这个结论 —— 漏抓一场、临时加一场，那句话就是错的，而且没法撤回。
        # 走到这条分支 = 正文为空 = 没有「未开始 / 正在进行」的场次，
        # 所以「有进行中的就标正在进行中」的情况自然落在上面的正常日报里。
        if manual and today_all:
            empty_tpl = t.get("daily_empty_done") or t["daily_empty"]
        else:
            empty_tpl = t["daily_empty"]
        out = head + "\n" + _safe_format(empty_tpl, date=date_cn, total=0, **qk)

    # 正文之后的区块：两条路径（有比赛 / 没比赛）都要接上。
    # ⚠️ 曾经这里是 `if not body: ... return`，一提前返回就把「未来 N 天」
    # 全跳过了 —— 1.8.0 加了「到点即从正文消失」之后，21:00 之后查日报就会连明天的
    # 赛程一起看不到。所以改成统一往后走。

    # 可选：追加「未来 N 天」（默认模板留空 -> 不渲染）
    # 口径：不含今天，明天算第 1 天；今天的比赛上面已经列过了，不重复。
    up_tpl = t.get("daily_upcoming_section") or ""
    if up_tpl.strip() and lookahead_days > 0:
        lo, hi = _daily_future_window(now_ts, lookahead_days)
        futures = [
            c for c in contests if c.get("startAt") and lo <= c["startAt"] < hi
        ]
        futures.sort(key=lambda x: x["startAt"])
        if futures:
            rows = [
                _render_item(t, "daily_upcoming_item", c, now_ts)
                for c in futures
            ]
            out += "\n\n" + _safe_format(
                _with_items(up_tpl),
                platform="",
                count=len(futures),
                items="\n".join(rows),
                days=lookahead_days,
                **qk,
            )

    return _append_notices(_append_quote(out, t, qk, now_ts), t, notices, now_ts)


def _append_notices(out: str, t: dict, notices, now_ts: int) -> str:
    """把「附加通知」接在**整条日报的最末尾**（1.8.8）。

    用户 2026-10-27：「正常日报后用 `---` 分割线隔开可附送通知，通知按表格形式可填写
    通知内容和时间范围，在范围内的日报推送时自动附加通知，多条通知间换行，
    **不附加其他任何格式**，也不要写『通知：』等字样。」
      * 所以这里只做两件事：按日期筛、按行拼 —— 不加前缀、不加符号、不加序号；
      * 分割线取 `daily_notice_divider`（默认 `---`），清空 = 不加线；
      * 一条通知都没命中时**整体返回原样**（连分割线都不留），
        否则日报末尾会吊着一条孤零零的 `---`，比不加还难看。
    手动 `/日报` 与定时推送走同一条路径、同一份模板，两边看到的通知完全一致。
    """
    lines = _notices.resolve(notices, now_ts)
    block = _notices.block(lines, t.get("daily_notice_divider", "---"))
    return out + block if block else out


def _append_quote(out: str, t: dict, qk: dict, now_ts: int) -> str:
    """把 daily_quote 那一段追加到日报末尾。

    两个「不显示」的判据：模板留空（用户主动关闭），或者名言本身为空
    （比如分类被筛空了）。后者尤其重要 —— 否则会留下一个空的 `〖〗`，
    看着像插件坏了。
    """
    tpl = (t.get("daily_quote") or "").strip()
    if not tpl or not qk.get("quote"):
        return out
    block = _safe_format(tpl, date=_dt(now_ts).strftime("%Y-%m-%d"), **qk)
    return out + "\n\n" + block



# ======================= 手动查询（/赛程） =======================


def _fmt_ago(seconds: int) -> str:
    """把「已经过去多少秒」说成口语化的相对时间。

    粒度随跨度自动放粗，避免出现「1439 分钟前」这种读不出量级的写法：
      < 1 分钟 -> 刚刚        < 1 小时 -> N 分钟前
      < 1 天   -> N 小时 M 分钟前（整点就省掉分钟）
      >= 1 天  -> N 天 M 小时前（整天就省掉小时）
    """
    s = int(seconds)
    if s < 0:  # 时钟回拨 / 缓存里的时间在未来 —— 一律当「刚刚」，不显示负数
        s = 0
    if s < 60:
        return "刚刚"
    m = s // 60
    if m < 60:
        return f"{m} 分钟前"
    h, mm = divmod(m, 60)
    if h < 24:
        return f"{h} 小时 {mm} 分钟前" if mm else f"{h} 小时前"
    d, hh = divmod(h, 24)
    return f"{d} 天 {hh} 小时前" if hh else f"{d} 天前"


def parse_fetched_ts(meta: dict | None) -> int | None:
    """从赛程缓存的 meta 里取出「上一次抓到赛程的时间」（UTC 秒）。

    缓存里存的是 `generatedAt`（ISO 8601、带 +08:00，由 core/sources.py 的
    fetch_all 写入）；老版本缩写成 `lastSuccess` 的也认。取不到（缓存很旧 /
    文件被手改坏 / 格式不认识）一律返回 None —— 调用方据此**不显示**那一行，
    而不是显示一个 `--:--` 去污染消息。
    """
    if not isinstance(meta, dict):
        return None
    raw = meta.get("generatedAt") or meta.get("lastSuccess")
    # 只认 ISO 字符串。数字（哪怕是合法时间戳）也一律当没给 —— 缓存里存的就是字符串，
    # 真出现数字说明文件被人手改过，宁可少显示一行，也别把 123 渲染成「56 年前」。
    if not isinstance(raw, str) or not raw.strip():
        return None
    try:
        dt = datetime.fromisoformat(raw.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=TZ_CN)  # 没带时区就按北京时间理解
    return int(dt.timestamp())


def fetch_time_line(
    t: dict, meta: dict | None, now_ts: int, interval_minutes: int = 0, **extra
) -> str:
    """「数据获取时间」那一行（/赛程 回复末尾，2026-10-16 用户需求）。

    用户原话：「当赛程询问的回复末尾加一句『☁️💡🎈数据获取时间：{上一次抓取的
    时间，一般是半个小时内，按照循环的写法}』」。

    「按照循环的写法」= 顺着**抓取循环**来表达新鲜度：赛程是后台每隔
    refresh_minutes（默认 30）分钟刷一次的，所以这里报的是相对时间
    （`刚刚` / `11 分钟前`），一眼就能看出手上这份赛程是刚抓的还是旧的，
    正常情况下不会超过半小时。

    时间取自缓存 meta.generatedAt —— 某次抓取失败时缓存**不覆盖**，
    这个时间就停在上一次成功那一次，正是用户想知道的「上一次抓取时间」。
    """
    tpl = t.get("upcoming_fetch_time")
    if not isinstance(tpl, str) or not tpl.strip():
        return ""  # 留空 = 不显示这行（EMPTY_MEANINGFUL）
    ts = parse_fetched_ts(meta)
    if not ts:
        return ""
    now = int(now_ts)
    same_day = _dt(ts).date() == _dt(now).date()
    kw = {
        # 同一天只报时刻（22:00）；跨天了才补上日期，否则「22:00 前」会看不出是哪天
        "fetched_at": _dt(ts).strftime("%H:%M" if same_day else "%m-%d %H:%M"),
        "fetched_ago": _fmt_ago(now - ts),
        "interval_minutes": max(0, int(interval_minutes or 0)),
    }
    kw.update(extra)
    return _tidy(_safe_format(tpl, **kw))


def _append_note(base: str, note: str) -> str:
    """把一段可选小字接在正文末尾（`note` 为空则原样返回）。"""
    if not note:
        return base
    return _tidy(f"{base}\n\n{note}")


def render_upcoming(
    contests: list[dict],
    now_ts: int,
    days: int = 7,
    limit: int = 15,
    tpl: dict | None = None,
    meta: dict | None = None,
    interval_minutes: int = 0,
) -> str:
    """ /赛程 N：未来 N 天全部**还没结束**的比赛（**含今天剩余场次**，今天算第 1 天）。

    与日报的「未来 N 天」区块**故意不同**（用户 2026-10-16 要求区分开）：
    手动查询时最有用的是「今晚还有没有比赛」，所以不从明天起算。
    详见 `_query_future_window()`。

    1.8.0：过滤条件从「还没开赛」改成「**还没结束**」（`is_ended`）——
      * 正在进行的那场会**列在最前面**，并在后面补一行 running_tag（>正在进行中<）；
      * 已经比完的到点即消失，不必等下一次抓取。
      这正是「今晚还有没有比赛」该有的答案：正在打的那场当然算「还有」。

    1.8.1：末尾追加一句 `upcoming_fetch_time`（数据获取时间）—— `meta` 是
      `Store.load_contests()` 一起返回的缓存元信息，`interval_minutes` 是后台
      抓取周期（配置 refresh_minutes）。查空了的回复**也带**这句：用户看到
      「没有比赛」时正好需要知道这份「没有」是什么时候的数据。

    全部文案可在配置里改（upcoming_title / upcoming_item / upcoming_empty /
    upcoming_fetch_time）。条目之间自动空一行；每条比赛默认在下一行附
    🔗链接（与日报一致的兜底规则）。
    """
    t = merge_templates(tpl)
    _, hi = _query_future_window(now_ts, days)
    items = [
        c
        for c in contests
        if c.get("startAt") and c["startAt"] < hi and not is_ended(c, now_ts)
    ]
    items.sort(key=lambda x: x["startAt"])
    items = items[:limit]

    def _note(count: int) -> str:
        return fetch_time_line(
            t, meta, now_ts, interval_minutes, days=days, count=count, limit=limit
        )

    if not items:
        body = _safe_format(t["upcoming_empty"], days=days, count=0, limit=limit)
        return _append_note(body, _note(0))

    emoji_map = t.get("platform_emoji") or PLATFORM_EMOJI
    rows = [
        _render_item(
            t,
            "upcoming_item",
            c,
            now_ts,
            {"emoji": emoji_map.get(c.get("source", ""), "⚪"), "index": i},
        )
        for i, c in enumerate(items, 1)
    ]
    head = _safe_format(
        t["upcoming_title"], days=days, count=len(items), total=len(items), limit=limit
    )
    out = _tidy(head + "\n\n" + "\n\n".join(rows))
    return _append_note(out, _note(len(items)))


# ======================= 用户战绩（/cf、/nk）=======================

def _profile_kwargs(p: dict, t: dict) -> dict:
    """渲染用户档案时可用的占位符。"""
    now = datetime.now(TZ_CN)
    return {
        "handle": p.get("handle") or p.get("uid") or "",
        "uid": p.get("uid") or "",
        "platform": _platform_name(t, p.get("platform", "")),
        "source": p.get("platform", ""),
        "rating": _fmt_num(p.get("rating"), "未定级"),
        "max_rating": _fmt_num(p.get("max_rating")),
        "solved": _fmt_num(p.get("solved")),
        "rank_title": p.get("rank_title") or "",
        "url": p.get("url") or "",
        "days": p.get("week_days", 7),
        "week_label": "本周",
        "date": now.strftime("%Y-%m-%d"),
        "week": "",
        "items": "",
        "count": len(p.get("week") or []),
        "total": len(p.get("week") or []),
    }


def _week_item_kwargs(c: dict, platform: str, t: dict) -> dict:
    """渲染战绩里单场比赛时可用的占位符。"""
    start = c.get("start_at")
    dt = _dt(start) if start else None
    cid = c.get("contest_id") or ""
    if platform == "cf":
        url = f"https://codeforces.com/contest/{cid}" if cid else ""
    else:
        url = f"https://ac.nowcoder.com/acm/contest/{cid}" if cid else ""
    chg = c.get("rating_change")
    if chg is None:
        chg_str = ""
    else:
        chg_str = f"{int(chg):+d}" if float(chg).is_integer() else f"{chg:+g}"
    return {
        "name": c.get("name", ""),
        "solved": _fmt_num(c.get("solved")),
        "total": _fmt_num(c.get("total")),
        "rank": _fmt_num(c.get("rank")),
        "date": dt.strftime("%m-%d") if dt else "--",
        "time": dt.strftime("%H:%M") if dt else "--",
        "datetime": dt.strftime("%Y-%m-%d %H:%M") if dt else "--",
        "url": url,
        "platform": _platform_name(t, platform),
        "rating_change": chg_str,
    }


def render_profile(profile: dict, tpl: dict | None = None) -> str:
    """用户战绩卡片。默认格式：

        💡tourist
        🎈Rating：3343
        ☁️最高Rating：4009
        🔺总过题：1630
        — 本周比赛战绩 —
        🔸DeepInfra Round 1 (Codeforces Round 1126, Div. 1 + Div. 2)
        ✅5/9🚩排名：12

    本周没有比赛时，`profile_week_empty` 默认留空 -> 整块不显示，
    只留上面四行（尾部空行会被压掉）。
    """
    t = merge_templates(tpl)
    kw = _profile_kwargs(profile, t)
    platform = profile.get("platform", "")
    week = profile.get("week") or []

    if week:
        rows = [
            _safe_format(t["profile_week_item"], **_week_item_kwargs(c, platform, t))
            for c in week
        ]
        item_text = "\n".join(rows)
        section = t.get("profile_week_section") or ""
        if section.strip():
            week_text = _safe_format(
                _with_items(section),
                items=item_text,
                count=len(week),
                week_label=kw["week_label"],
                days=kw["days"],
            )
        else:
            # 区块模板被清空，但用户仍想看到战绩 -> 直接输出条目
            week_text = item_text
    else:
        week_text = _safe_format(t.get("profile_week_empty") or "", **kw)

    kw["week"] = week_text
    kw["items"] = week_text
    out = _safe_format(t["profile_template"], **kw)

    note = t.get("profile_note") or ""
    if note.strip():
        out += "\n" + _safe_format(note, **kw)
    return _tidy(out)
