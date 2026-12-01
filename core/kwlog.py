# -*- coding: utf-8 -*-
"""关键词 · 语义兜底的调用记录（1.9.5）

为什么要留记录
--------------
接了模型就意味着「会花钱、会慢半拍」。出了问题必须能回看：这句话到底问了没有、
模型怎么判的、花了多久、是不是一直在失败。所以每次**真实调用**都落一行 JSONL，
保留 **7 天**，过期自动清掉 —— 既不无限长大，也能覆盖「上周三那句为什么没回」。

记什么、不记什么
----------------
只记判断所需的最小信息：时间、来源（群 / 面板测试 / 命中复核）、消息（截断）、行号、
耗时、是否拦下（`keep`）、失败原因、模型名。**不记**密钥、请求头、完整回答 ——
排错用不上，留下反而是负担。

文件位置
--------
`<AstrBot data>/plugin_data/astrbot_plugin_contest_daily/kwllm_calls.jsonl`

写入策略
--------
追加为主；每小时最多剪枝一次，文件超过 `MAX_BYTES` 时立刻剪。剪枝 = 先按时间丢掉
超过 7 天的，再按体积从旧往新丢，保证任何情况下都不会把磁盘写满。
"""

from __future__ import annotations

import json
import os
import threading
import time

# 用户要求：调用记录保留 7 天
RETENTION_DAYS = 7
# 单文件上限：正常量级下 7 天远用不到，超了说明有人在刷，从最旧的开始丢
MAX_BYTES = 2 * 1024 * 1024
# 一条记录里消息最多存多少字：回看够用，不必把整段群聊留在磁盘上
MAX_TEXT = 120
# 每小时最多扫一次文件做剪枝，别每来一条消息就读一遍全文件
PRUNE_INTERVAL = 3600

_lock = threading.Lock()
_last_prune = 0.0


def _cutoff() -> float:
    return time.time() - RETENTION_DAYS * 86400


def _dump(rec: dict) -> str:
    return json.dumps(rec, ensure_ascii=False, separators=(",", ":")) + "\n"


def _prune_locked(path: str) -> int:
    """按时间 + 体积剪枝；返回保留下来的条数。调用方必须已持锁。"""
    cutoff = _cutoff()
    kept: list[str] = []
    try:
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    rec = json.loads(line)
                    ts = float(rec.get("ts") or 0)
                except (ValueError, TypeError):
                    continue  # 坏行直接丢掉，别让它一直留在文件里
                if ts >= cutoff:
                    kept.append(line + "\n")
    except FileNotFoundError:
        return 0
    except OSError:
        return 0

    # 时间筛完还超限：从最新往回留，凑够预算为止（旧记录先走）
    budget = MAX_BYTES
    tail: list[str] = []
    for line in reversed(kept):
        size = len(line.encode("utf-8"))
        if size > budget:
            break
        budget -= size
        tail.append(line)
    tail.reverse()

    tmp = path + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8", newline="") as fh:
            fh.writelines(tail)
        os.replace(tmp, path)
    except OSError:
        try:
            os.remove(tmp)
        except OSError:
            pass
        return len(kept)
    return len(tail)


def prune(path: str) -> int:
    """手动剪枝（启动时调一次）。失败不抛。"""
    global _last_prune
    with _lock:
        try:
            n = _prune_locked(path)
            _last_prune = time.time()
            return n
        except Exception:  # noqa: BLE001 记录功能坏了也不能影响主流程
            return 0


def record(path: str, rec: dict) -> bool:
    """追加一条调用记录。**永不抛异常**，返回是否写成功。

    记录失败只是少了一条排错线索，绝不能让关键词回复本身失败。
    """
    global _last_prune
    try:
        parent = os.path.dirname(path)
        if parent:
            os.makedirs(parent, exist_ok=True)
    except OSError:
        return False

    now = time.time()
    payload = dict(rec or {})
    payload["ts"] = int(payload.get("ts") or now)
    text = str(payload.get("text") or "")
    payload["text"] = text[:MAX_TEXT]

    with _lock:
        try:
            need = now - _last_prune >= PRUNE_INTERVAL
            if not need:
                try:
                    need = os.path.getsize(path) > MAX_BYTES
                except OSError:
                    need = False
            if need:
                _prune_locked(path)
                _last_prune = now
            with open(path, "a", encoding="utf-8", newline="") as fh:
                fh.write(_dump(payload))
            return True
        except Exception:  # noqa: BLE001
            return False


def tail(path: str, limit: int = 20) -> list[dict]:
    """读最近 `limit` 条（新的在后）。文件不存在 / 坏行都安静跳过。"""
    if limit <= 0:
        return []
    try:
        with _lock:
            with open(path, encoding="utf-8") as fh:
                lines = fh.readlines()
    except (OSError, ValueError):
        return []
    out: list[dict] = []
    for line in lines[-limit:]:
        line = line.strip()
        if not line:
            continue
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if isinstance(rec, dict):
            out.append(rec)
    return out


def summary(path: str) -> dict:
    """7 天窗口内的汇总。**兜底 / 复核 / 面板测试分开记**，别混成一个「命中率」。

      * 兜底（`src=group`）：hit 命中 / miss 未命中；
      * 复核（`src=review`）：review 通过 / veto 拦下；
      * 面板测试（`src=test` / `test_review`）：只计 `tested`，不进群里的命中率 ——
        否则用户自己在面板上点几次，就会把「兜底命中率」搅得看不懂；
      * 失败（任何 src 的 `error`）：err。

    复核的 `keep=None`（模型没给 1/0，按规则回）既不算通过也不算拦下 —— 那实质上
    就是「这次白问了」，归到 err 里更贴近用户看到的「失败」次数。
    """
    cutoff = _cutoff()
    total = hit = miss = err = reviewed = veto = tested = 0
    last_ts = 0
    try:
        with _lock:
            with open(path, encoding="utf-8") as fh:
                for line in fh:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        rec = json.loads(line)
                    except ValueError:
                        continue
                    try:
                        ts = float(rec.get("ts") or 0)
                    except (TypeError, ValueError):
                        continue
                    if ts < cutoff:
                        continue
                    total += 1
                    last_ts = max(last_ts, int(ts))
                    src = str(rec.get("src") or "")
                    if rec.get("error"):
                        err += 1
                    elif src in ("test", "test_review"):
                        tested += 1
                    elif src == "review":
                        if rec.get("keep") is True:
                            reviewed += 1
                        elif rec.get("keep") is False:
                            veto += 1
                        else:
                            err += 1
                    elif rec.get("index") is None:
                        miss += 1
                    else:
                        hit += 1
    except OSError:
        pass
    return {
        "days": RETENTION_DAYS,
        "total": total,
        "hit": hit,
        "miss": miss,
        "error": err,
        "review": reviewed,
        "veto": veto,
        "tested": tested,
        "lastTs": last_ts,
    }


def fmt_ts(ts) -> str:
    """时间戳 -> 「12-01 23:41」这种短格式，给诊断/记录列表用。"""
    try:
        return time.strftime("%m-%d %H:%M", time.localtime(int(ts)))
    except (TypeError, ValueError, OSError):
        return "?"
