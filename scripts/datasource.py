# -*- coding: utf-8 -*-
"""小翠额度看板娘 —— 用户自配数据源读取与归一化。

合规边界（对照《WorkBuddy 开放平台开发者公约》2.8.2 / 2.8.3）：
  - 只读用户显式配置的单个本地 JSON 文件，或向用户显式配置的 HTTP(S) 地址发起一次 GET；
  - 不读取任何其他本地文件、不接触浏览器/客户端凭证、不携带 Cookie 或鉴权头；
  - 不写入任何注册表、计划任务、后台常驻服务，不调用任何第三方私有接口；
  - 任何示例/模拟数据必须带 is_demo=True，由上层显著标注「示例数据」。

数据契约（归一化输出）：
  {"ok": bool, "ts": float, "loading": False, "error": str,
   "available": float, "used": float, "ratio": float, "dailyRate": float,
   "packageName": str, "isPaid": bool,
   "next": {"credits": float, "expireAtLocal": str, "daysRemaining": float} | None,
   "sourceLabel": str, "isDemo": bool}
"""
import json
import os
import time
import urllib.request
from urllib.parse import urlparse

DEFAULT_FIELDS = {
    "available": "available",
    "used": "used",
    "ratio": "ratio",
    "dailyRate": "dailyRate",
    "packageName": "packageName",
    "isPaid": "isPaid",
    "next": "next",
}
MAX_BYTES = 256 * 1024


def _num(v, default=0.0):
    try:
        if v is None or isinstance(v, bool):
            return default
        return float(v)
    except (TypeError, ValueError):
        return default


def _pick(obj, key):
    """先查顶层，再查 summary 子对象，避免要求用户必须嵌套。"""
    if not isinstance(obj, dict):
        return None
    if key in obj:
        return obj[key]
    sub = obj.get("summary")
    if isinstance(sub, dict) and key in sub:
        return sub[key]
    return None


def _normalize_next(raw):
    if not isinstance(raw, dict):
        return None
    return {
        "credits": _num(raw.get("credits")),
        "expireAtLocal": str(raw.get("expireAtLocal") or ""),
        "daysRemaining": _num(raw.get("daysRemaining"), None) if raw.get("daysRemaining") is not None else None,
    }


def normalize(payload, fields=None, source_label="", is_demo=False, now=None):
    """把用户数据源的原始 JSON 归一化为面板契约。纯函数，无 I/O。"""
    f = dict(DEFAULT_FIELDS)
    if isinstance(fields, dict):
        f.update({k: v for k, v in fields.items() if k in DEFAULT_FIELDS and isinstance(v, str)})

    def get(canonical):
        return _pick(payload, f[canonical])

    available = _num(get("available"), None)
    used = _num(get("used"), None)
    ratio = _num(get("ratio"), None)
    if available is None and used is None and ratio is None:
        return {"ok": False, "ts": now or time.time(), "loading": False,
                "error": "数据中缺少 available / used / ratio 字段", "sourceLabel": source_label,
                "isDemo": bool(is_demo)}
    if available is None:
        available = 0.0
    if used is None:
        used = 0.0
    if ratio is None:
        total = available + used
        ratio = (available / total * 100.0) if total > 0 else 0.0
    ratio = max(0.0, min(100.0, ratio))
    paid_raw = get("isPaid")
    return {
        "ok": True,
        "ts": now or time.time(),
        "loading": False,
        "error": "",
        "available": available,
        "used": used,
        "ratio": ratio,
        "dailyRate": _num(get("dailyRate")),
        "packageName": str(get("packageName") or ""),
        "isPaid": paid_raw is True or str(paid_raw).lower() in ("true", "1", "yes"),
        "next": _normalize_next(get("next")),
        "sourceLabel": source_label,
        "isDemo": bool(is_demo),
    }


def error_result(msg, source_label="", is_demo=False):
    return {"ok": False, "ts": time.time(), "loading": False, "error": str(msg)[:180],
            "sourceLabel": source_label, "isDemo": bool(is_demo)}


def validate_config(cfg):
    """返回 (normalized_cfg, error)。只接受 file / http 两类显式配置。"""
    if not isinstance(cfg, dict):
        return None, "配置必须是 JSON 对象"
    source = str(cfg.get("source") or "").lower()
    if source == "file":
        path = str(cfg.get("path") or "").strip()
        if not path:
            return None, "source=file 时必须配置 path"
        if not os.path.isabs(path):
            path = os.path.abspath(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), path))
        return {"source": "file", "path": path, "timeout": min(30.0, max(1.0, _num(cfg.get("timeout"), 8.0))),
                "fields": cfg.get("fields") if isinstance(cfg.get("fields"), dict) else DEFAULT_FIELDS}, None
    if source == "http":
        url = str(cfg.get("url") or "").strip()
        p = urlparse(url)
        if p.scheme not in ("http", "https") or not p.netloc:
            return None, "source=http 时必须配置合法的 http(s) URL"
        return {"source": "http", "url": url, "timeout": min(30.0, max(1.0, _num(cfg.get("timeout"), 8.0))),
                "fields": cfg.get("fields") if isinstance(cfg.get("fields"), dict) else DEFAULT_FIELDS}, None
    return None, "source 仅支持 file 或 http"


def read_once(cfg, demo=False):
    """按用户配置读取一次数据源；任何异常都返回结构化错误，不抛出。"""
    nc, err = validate_config(cfg)
    if err:
        return error_result(err)
    label = "本地文件" if nc["source"] == "file" else "自定义接口"
    try:
        if nc["source"] == "file":
            if not os.path.isfile(nc["path"]):
                return error_result("未找到数据文件：" + nc["path"], label)
            with open(nc["path"], "rb") as f:
                raw = f.read(MAX_BYTES + 1)
        else:
            req = urllib.request.Request(nc["url"], method="GET")
            req.add_header("Accept", "application/json")
            with urllib.request.urlopen(req, timeout=nc["timeout"]) as resp:
                raw = resp.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            return error_result("数据超过 256 KB 上限", label)
        payload = json.loads(raw.decode("utf-8"))
        is_demo = bool(demo) or (isinstance(payload, dict) and payload.get("_demo") is True)
        result = normalize(payload, nc["fields"], label, is_demo)
        result["error"] = result.get("error", "")
        return result
    except Exception as e:  # noqa: BLE001 - 面向用户的数据源错误需结构化展示
        return error_result("%s: %s" % (type(e).__name__, e), label)
