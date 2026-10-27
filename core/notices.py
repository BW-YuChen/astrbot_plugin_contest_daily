# -*- coding: utf-8 -*-
"""
竞赛日报 · 日报附加通知

用户 2026-10-27 的需求原话：
  「增加日报附加通知功能，即正常日报后用 `---` 分割线隔开可附送通知，通知按表格形式
   可填写通知内容和时间范围，在范围内的日报推送时自动附加通知，多条通知间换行，
   不附加其他任何格式，也不要写『通知：』等字样。」

所以这里的全部职责就一句话：**在给定日期，返回该出现的那几行通知正文**。
格式上的要求都很硬，照着做就行：
  * 每条通知**单独一行**，条与条之间只换行，不加 `-`、`•`、序号、不写「通知：」；
  * 通知整体接在**正常日报之后**，与正文之间隔一条分割线（默认 `---`）；
  * 范围外的一条都不出现；全部不在范围内时，连分割线也不留（否则日报末尾会吊着
    一条孤零零的 `---`，比不加还难看）。

时间范围的写法（用户填在配置表格里，宽容收）
    2026-10-27      2026/10/27      2026.10.27      20261027      某一天
    10-27           10/27                                        今年某一天
    2026-10          2026/10                                      整月（首日 / 末日自动补）
    留空                                                          这一端不限
  * 首尾**都算**（写 10-27~10-29，29 号的日报也带）；
  * 开始晚于结束（填反了）会自动按两端对调理解，不会静默失效；
  * 日期填错（比如写成「下周」）按**该端不限**处理 —— 通知宁可多发一次，
    也不能因为一个错别字让该说的通知彻底消失。

「今天」的口径与日报一致：**北京时间的自然日**，取渲染那一刻的日期。

关于「日期不要手填」（1.8.10）
    AstrBot 的配置表单（`_conf_schema.json`）**没有日期控件** —— 未知类型一律退化成
    普通文本框，正是用户截图里那个要手打 `10.26` 的框。所以日期选择器做在插件自己的
    面板里（`views/panel` 第 ⑥ 区，原生 `<input type="date">` 日历），选完由
    `validate_items()` 校验、写回同一份 `daily_notices` 配置：
      * 面板存进去的值恒为 `YYYY-MM-DD` 或空串（空 = 这一端不限）；
      * 配置页手填的老写法（`10.26` / `2026-10` / 整月）照样认，打开面板时会先
        用 `to_input_date()` 翻译成日历能显示的形式，不会看着像「日期丢了」。
"""

from __future__ import annotations

import datetime

# 北京时间：日报里所有「今天」都按它算，不能用宿主机时区
TZ_CN = datetime.timezone(datetime.timedelta(hours=8))

# 单条通知的软上限：配置里手滑粘进一大段也不会把日报撑爆（超出部分截断加省略号）
MAX_NOTICE_LEN = 300

# 面板「加一条」的硬上限：再多日报末尾就该改成贴一张图了
MAX_ITEMS = 20


def today_of(now_ts) -> datetime.date:
    """把时间戳换算成北京时间的日期（公开版，面板要用同一个口径算「今天」）。"""
    return datetime.datetime.fromtimestamp(float(now_ts), TZ_CN).date()


# 老名字保留（内部到处在用），不额外造第二个实现
_today = today_of


def to_input_date(raw, ref: datetime.date, is_end: bool = False) -> str:
    """把一个边界日期规整成 `<input type="date">` 认的 `YYYY-MM-DD`。

    面板上的日期是**日历选出来的**，值恒为 `YYYY-MM-DD` 或空串；但老用户配置里
    可能还躺着 `10.26`、`2026-10`（整月）这类手填值 —— 打开面板时得先把它们
    翻译成日历能显示的形式，否则输入框会一片空白，看着像「日期丢了」。
    认不出来 -> 空串（= 这一端不限，和 `parse_bound` 的口径一致）。
    """
    d = parse_bound(raw, ref, is_end=is_end)
    return d.isoformat() if d else ""


def entry_state(start, end, today: datetime.date) -> dict:
    """一条通知相对「今天」的状态，供面板显示徽章、也供预览复算。

    返回 `{"state": ..., "lo": date|None, "hi": date|None, "reversed": bool, "bad": bool}`，
    `state` 取值：
      * `in`     —— 今天在范围内（日报会带上它）
      * `always` —— 两头都留空，不限时间（天天带）
      * `future` —— 还没开始
      * `past`   —— 已经结束
      * `bad`    —— 日期填了但认不出来（渲染时按「这一端不限」兜底，面板要标红提醒）
    填反了（开始晚于结束）会按对调理解并置 `reversed` —— 和 `resolve()` 完全同口径。
    """
    lo_raw = str(start or "").strip()
    hi_raw = str(end or "").strip()
    lo = parse_bound(lo_raw, today, is_end=False)
    hi = parse_bound(hi_raw, today, is_end=True)
    bad = bool((lo_raw and lo is None) or (hi_raw and hi is None))
    reversed_ = bool(lo and hi and lo > hi)
    if reversed_:
        lo, hi = hi, lo
    if bad:
        state = "bad"
    elif not lo and not hi:
        state = "always"
    elif lo and today < lo:
        state = "future"
    elif hi and today > hi:
        state = "past"
    else:
        state = "in"
    return {"state": state, "lo": lo, "hi": hi, "reversed": reversed_, "bad": bad}


def panel_items(raw, now_ts) -> list[dict]:
    """把配置里的通知整理成面板能直接渲染的行。

    每行：`{text, start, end, state, reversed, bad}`，`start` / `end` 都是
    `YYYY-MM-DD` 或空串 —— 日历控件拿它当 `value`，用户看到的日期就是实际生效的日期。
    """
    today = today_of(now_ts)
    out: list[dict] = []
    for text, start, end in _iter_entries(raw):
        st = entry_state(start, end, today)
        out.append(
            {
                # 面板里展示的是**清洗后**的正文（单行、去首尾空白），让人看到实际发出去的样子
                "text": _clean(text),
                "start": st["lo"].isoformat() if st["lo"] else "",
                "end": st["hi"].isoformat() if st["hi"] else "",
                "state": st["state"],
                "reversed": st["reversed"],
                "bad": st["bad"],
            }
        )
    return out


def validate_items(items, now_ts) -> tuple[list | None, str]:
    """面板点「保存」时的校验，返回 `(清洗后的条目, 错误文案)`；出错时条目为 None。

    为什么要这么严：面板存下去的就是日报实际要用的数据，**错一天就是早发一天 /
    晚发一天**，比在群里被问「怎么没看到通知」更难发现。所以这里不肯自动纠正，
    宁可拒掉让用户看一眼日期 —— 唯一例外是整行都空着的（当成「多加了一行」直接丢掉）。
    """
    today = today_of(now_ts)
    if not isinstance(items, (list, tuple)):
        return None, "通知列表格式不对（应当是一组「内容 + 起止日期」）"
    if len(items) > MAX_ITEMS:
        return None, f"最多只能有 {MAX_ITEMS} 条通知，请先删掉一些"
    out: list[dict] = []
    for i, it in enumerate(items, 1):
        if not isinstance(it, dict):
            return None, f"第 {i} 条格式不对"
        raw_text = str(it.get("text") or "")
        start_raw = str(it.get("start") or "").strip()
        end_raw = str(it.get("end") or "").strip()
        if not raw_text.strip():
            if start_raw or end_raw:
                return None, f"第 {i} 条只选了日期、没写通知内容"
            continue  # 整行空着 = 多加的一行，忽略掉
        if len(raw_text) > MAX_NOTICE_LEN:
            return None, f"第 {i} 条有 {len(raw_text)} 字，超过 {MAX_NOTICE_LEN} 字上限"
        lo = parse_bound(start_raw, today, is_end=False)
        hi = parse_bound(end_raw, today, is_end=True)
        if start_raw and lo is None:
            return None, f"第 {i} 条的开始日期「{start_raw}」认不出来"
        if end_raw and hi is None:
            return None, f"第 {i} 条的结束日期「{end_raw}」认不出来"
        if lo and hi and lo > hi:
            return None, f"第 {i} 条的开始日期（{lo:%Y-%m-%d}）晚于结束日期（{hi:%Y-%m-%d}）"
        out.append(
            {
                # 带上模板键，AstrBot 配置页的「表格」编辑器才不会把这行当成脏数据
                "__template_key": "notice",
                "text": _clean(raw_text),
                "start": lo.isoformat() if lo else "",
                "end": hi.isoformat() if hi else "",
            }
        )
    return out, ""


def _parts(raw) -> list[int]:
    """把各种日期写法拆成整数列表；拆不出来就返回空列表。

    统一分隔符后再拆，是为了让 `2026年10月27日` / `2026.10.27` / `2026/10/27`
    走同一条路 —— 用户填表时不会只用一种写法。
    """
    s = str(raw or "").strip()
    if not s:
        return []
    for ch in ("年", "月", "日", "/", ".", "\\"):
        s = s.replace(ch, "-")
    out: list[int] = []
    for seg in s.split("-"):
        seg = seg.strip()
        if not seg:
            continue
        if not seg.isdigit():
            return []
        out.append(int(seg))
    return out


def parse_bound(raw, ref: datetime.date, is_end: bool = False) -> datetime.date | None:
    """解析一个边界日期；空 / 认不出来 -> None（表示这一端不限）。

    `ref` 用来补缺失的年份（写 `10-27` 时按 `ref` 的年份算）。
    `is_end` 只在「整月 / 整年」这种粗粒度写法里有意义 —— 结尾要取到最后一天。
    """
    ps = _parts(raw)
    if not ps:
        return None
    try:
        if len(ps) == 1:
            n = ps[0]
            text = str(raw or "").strip()
            digits = "".join(c for c in text if c.isdigit())
            if len(digits) == 8:                      # 20261027
                return datetime.date(n // 10000, (n // 100) % 100, n % 100)
            if len(digits) == 6:                      # 202610 -> 整月
                y, m = n // 100, n % 100
                return _month_edge(y, m, is_end)
            if len(digits) == 4 and n >= 1900:        # 2026 -> 整年
                return datetime.date(n, 12, 31) if is_end else datetime.date(n, 1, 1)
            return None
        if len(ps) == 2:
            a, b = ps
            if a >= 1900:                             # 2026-10 -> 整月
                return _month_edge(a, b, is_end)
            return datetime.date(ref.year, a, b)       # 10-27 -> 今年
        if len(ps) == 3:
            return datetime.date(ps[0], ps[1], ps[2])
    except ValueError:                                # 13 月 / 32 号这类，当没填
        return None
    return None


def _month_edge(year: int, month: int, is_end: bool) -> datetime.date:
    if is_end:
        nxt = datetime.date(year + (month == 12), month % 12 + 1, 1)
        return nxt - datetime.timedelta(days=1)
    return datetime.date(year, month, 1)


def resolve(raw, now_ts) -> list[str]:
    """取出**今天该显示**的通知正文（已清洗、已按范围过滤、保持配置顺序）。

    `raw` 宽容收三种形态：
      * `template_list` 存下来的 `[{"text": ..., "start": ..., "end": ...}, ...]`
      * 纯字符串列表 `["10-27~10-29 周六晚七点例会", ...]`（老版本/手改配置）
      * 一整段带换行的文本（一行一条）
    认不出的条目直接跳过，不抛异常 —— 这是渲染路径，任何时候都不能因为配置
    写坏了导致日报发不出去。
    """
    today = _today(now_ts)
    out: list[str] = []
    for entry in _iter_entries(raw):
        text, start, end = entry
        text = _clean(text)
        if not text:
            continue
        lo = parse_bound(start, today, is_end=False)
        hi = parse_bound(end, today, is_end=True)
        if lo and hi and lo > hi:                    # 填反了就按对调理解
            lo, hi = hi, lo
        if lo and today < lo:
            continue
        if hi and today > hi:
            continue
        if text not in out:                          # 同一条重复填了只出一次
            out.append(text)
    return out


def _iter_entries(raw):
    """把各种形态的配置摊平成 `(text, start, end)` 三元组。"""
    if not raw:
        return
    if isinstance(raw, str):
        raw = [ln for ln in raw.replace("\r\n", "\n").split("\n")]
    elif isinstance(raw, dict):
        raw = [raw]
    if not isinstance(raw, (list, tuple)):
        return
    for item in raw:
        if isinstance(item, dict):
            yield (
                item.get("text") or item.get("content") or item.get("notice") or "",
                item.get("start") or item.get("from") or item.get("begin") or "",
                item.get("end") or item.get("to") or item.get("stop") or "",
            )
        else:
            # 一条纯文本：允许写成「内容 || 开始 ~ 结束」，但更常见的是只写内容
            yield (item, "", "")


def _clean(text) -> str:
    """一条通知洗成「单行、首尾无空白、长度可控」的样子。

    换行拍成空格 —— 日报里每条通知必须占一行，用户粘进来带换行的文本
    会把「多条通知间换行」这件事搞乱，分不清是一条还是两条。
    """
    t = " ".join(str(text or "").replace("\u3000", " ").split())
    if len(t) > MAX_NOTICE_LEN:
        t = t[:MAX_NOTICE_LEN].rstrip() + "…"
    return t


def block(lines: list[str], divider: str = "---") -> str:
    """把通知拼成可以直接接在日报末尾的一段；没有通知时返回空串。

    形态（严格照用户要求，不加任何多余格式）：
        <日报正文>

        ---
        第一条通知
        第二条通知
    """
    if not lines:
        return ""
    body = "\n".join(lines)
    d = str(divider if divider is not None else "---").strip()
    if d:
        return "\n\n" + d + "\n" + body
    return "\n\n" + body
