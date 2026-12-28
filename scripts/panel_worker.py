# -*- coding: utf-8 -*-
"""小翠额度看板娘 · 合规版面板 —— 离线合成（深色扁平卡片风格，原创设计）。
用法: python panel_worker.py <data.json> <out_dir>
输出: out_dir/panel.bin  (各变体 premul BGRA 顺序拼接)
      out_dir/panel.json (尺寸、变体偏移、命中矩形、抽屉动画几何)
由悬浮窗主程序在数据更新时以后台子进程调用，UI 线程只做字节切片与上传。
"""
import json
import math
import os
import sys
import time
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
FONT_DIR = r"C:\Windows\Fonts"
F_CH = os.path.join(FONT_DIR, "msyh.ttc")
F_CH_B = os.path.join(FONT_DIR, "msyhbd.ttc")
F_LAT = os.path.join(FONT_DIR, "segoeui.ttf")
F_LAT_SB = os.path.join(FONT_DIR, "seguisb.ttf")
F_LAT_B = os.path.join(FONT_DIR, "segoeuib.ttf")

# ---- 布局常量（逻辑 px）
PPAD = 0           # 无阴影留白：单一平面容器，窗口边界即卡片边界
PW = 304           # 卡片宽
PAD = 12
CW = PW - 2 * PAD  # 280
SS = 2             # 烘焙超采样（相对逻辑像素）
SC = 1.0           # 输出缩放（DPI 比例）
BODY_H = 4 * 24 + 8  # 抽屉展开新增高度（逻辑 px）
KS = SS            # 当前烘焙像素/逻辑像素

# ---- 配色（深色扁平单平面卡片，翡翠绿主色）
BG = (28, 31, 34, 255)
BORDER = (255, 255, 255, 28)
TEXT = (237, 242, 239, 255)
DIM = (150, 160, 156, 255)
SUB = (200, 211, 206, 255)
LINE = (255, 255, 255, 15)
TRACK = (255, 255, 255, 26)
ACCENT = (62, 230, 176, 255)
ACCENT_HI = (158, 255, 224, 255)
ACCENT_SOFT = (62, 230, 176, 30)
CARD_BG = (255, 255, 255, 11)
CARD_BORDER = (255, 255, 255, 23)
CHIP_BG = (255, 255, 255, 20)
DANGER = (255, 107, 91, 255)
DANGER_BG = (255, 107, 91, 34)
WARN = (247, 161, 75, 255)
WARN_BG = (247, 161, 75, 30)

_fonts = {}


def set_scale(sc):
    global SC, KS
    SC = float(sc) if sc and sc > 0.5 else 1.0
    KS = SS * SC


def F(path, px):
    key = (path, max(1, int(round(px * KS))))
    f = _fonts.get(key)
    if f is None:
        try:
            if path in (F_CH, F_CH_B):
                f = ImageFont.truetype(path, key[1], index=1)
            else:
                f = ImageFont.truetype(path, key[1])
        except Exception:
            f = ImageFont.truetype(F_CH, key[1], index=1)
        _fonts[key] = f
    return f


def TL(text, font):
    """文字宽度（逻辑 px）。"""
    return font.getlength(text) / KS


def fit_text(text, font, maxw):
    if TL(text, font) <= maxw:
        return text
    while text and TL(text + "…", font) > maxw:
        text = text[:-1]
    return text + "…" if text else ""


def fmt_credits(v):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return "—"
    s = f"{v:,.2f}".rstrip("0").rstrip(".")
    return s or "0"


def fmt_expiry_short(nxt):
    raw = str((nxt or {}).get("expireAtLocal") or "")
    try:
        datepart, timepart = raw.split(" ")
        _y, mo, d = datepart.split("/")
        hh, mm = timepart.split(":")[:2]
        return f"{int(mo):02d}-{int(d):02d} {hh}:{mm}"
    except Exception:
        return raw


def energy_lit(d):
    """6 格电量：0 -> 0；其余按比例四舍五入，至少 1 格。offline/loading 返回 None（全暗）。"""
    if not d.get("ok"):
        return None
    try:
        r = max(0.0, min(1.0, float(d.get("ratio") or 0) / 100.0))
    except (TypeError, ValueError):
        return None
    if r <= 0.0:
        return 0
    return max(1, min(6, int(round(r * 6.0))))


def layout(d, expanded):
    L = {}
    y = 12
    banner = None
    ok = bool(d.get("ok"))
    loading = bool(d.get("loading")) and not ok
    stale = bool(d.get("stale"))
    try:
        ratio = float(d.get("ratio") or 0)
    except (TypeError, ValueError):
        ratio = 0.0
    if d.get("isDemo"):
        banner = ("warn", "示例数据 · 非真实额度")
    elif ok and stale:
        hm = time.strftime("%H:%M", time.localtime(d.get("ts") or time.time()))
        banner = ("warn", f"刷新失败 · 显示 {hm} 的数据")
    elif (not ok) and (not loading):
        banner = ("danger", "额度读取失败 · 稍后自动重试")
    elif ok and ratio <= 20.0:
        if ratio <= 0.0:
            banner = ("danger", "额度已用尽")
        else:
            banner = ("danger", f"额度偏低 · 仅剩 {ratio:.1f}%")
    if banner:
        L["banner"] = (y, y + 24)
        y += 24 + 8
    L["head"] = y
    y += 26 + 10
    L["hero_lab"] = y
    y += 16
    L["big_top"] = y
    L["big_base"] = y + 30
    y += 34
    L["bar"] = y
    y += 4 + 8
    L["foot"] = y + 7
    y += 14 + 10
    L["cards"] = y
    y += 56 + 10
    L["drawer_top"] = y
    y += 34
    L["body_top"] = y
    body_h = BODY_H if expanded else 0
    y += body_h
    L["drawer_bot"] = y
    y += 10
    L["footer"] = y + 8
    y += 16
    y += 10
    L["ph"] = y
    L["body_h"] = body_h
    L["banner_spec"] = banner
    return L


def _rrect(d, x0, y0, x1, y1, r, **kw):
    d.rounded_rectangle([x0 * KS, y0 * KS, x1 * KS, y1 * KS], radius=r * KS, **kw)


def _text(d, x, y, text, font, fill, anchor="lm"):
    d.text((x * KS, y * KS), text, font=font, fill=fill, anchor=anchor)


def draw_tracked(d, x, y, text, font, fill, tracking, anchor="lm"):
    widths = [font.getlength(ch) / KS for ch in text]
    total = sum(widths) + tracking * max(0, len(text) - 1)
    if anchor[0] == "m":
        x -= total / 2.0
    elif anchor[0] == "r":
        x -= total
    for ch, w in zip(text, widths):
        d.text((x * KS, y * KS), ch, font=font, fill=fill, anchor="l" + anchor[1])
        x += w + tracking


def render_panel(d, expanded=False):
    L = layout(d, expanded)
    PH = L["ph"]
    W, H = int(round((PW + 2 * PPAD) * KS)), int(round((PH + 2 * PPAD) * KS))
    ok = bool(d.get("ok"))
    loading = bool(d.get("loading")) and not ok
    ratio = 0.0
    try:
        ratio = max(0.0, min(100.0, float(d.get("ratio") or 0)))
    except (TypeError, ValueError):
        pass
    lit = energy_lit(d)
    open_accent = expanded

    ox, oy = PPAD * KS, PPAD * KS

    def X(v):
        return ox + v * KS

    def Y(v):
        return oy + v * KS

    # ---- 单一平面容器：实色不透明底；所有半透明色在独立透明层绘制后统一 alpha 合成，
    # 禁止 ImageDraw 直接在 RGBA 底图上替换 alpha（否则卡片内部出现低 alpha 孔洞而透出底层文字）。
    base = Image.new("RGBA", (W, H), BG)
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    dctx = ImageDraw.Draw(ov)

    # 外描边（内缩半像素避免边界裁切）
    _rrect(dctx, 0.5, 0.5, PW - 0.5, PH - 0.5, 13.5, outline=BORDER, width=max(1, int(round(KS))))

    # ---- 警示条
    if L["banner_spec"]:
        kind, msg = L["banner_spec"]
        y0, y1 = L["banner"]
        bgc, fgc = (WARN_BG, WARN) if kind == "warn" else (DANGER_BG, DANGER)
        _rrect(dctx, PAD, y0, PW - PAD, y1, 8, fill=bgc)
        f = F(F_CH_B, 10.8)
        _text(dctx, PAD + 8, (y0 + y1) / 2.0, fit_text(msg, f, CW - 16), f, fgc, "lm")

    # ---- 头部：头像 + 标题 + 套餐胶囊
    hy = L["head"]
    av = _avatar(22)
    ov.alpha_composite(av, (int(X(PAD)), int(Y(hy))))
    dctx = ImageDraw.Draw(ov)
    _rrect(dctx, PAD, hy, PAD + 22, hy + 22, 11, outline=CARD_BORDER, width=max(1, int(round(KS))))
    _text(dctx, PAD + 29, hy + 11.5, "小翠 · 额度", F(F_CH_B, 12.6), TEXT, "lm")
    pkg = str(d.get("packageName") or "")
    if ok and pkg:
        f_chip = F(F_CH, 10.4)
        cw_ = TL(pkg, f_chip) + 16
        cx0 = PW - PAD - cw_
        _rrect(dctx, cx0, hy + 1.5, PW - PAD, hy + 20.5, 9.5, fill=CHIP_BG, outline=CARD_BORDER, width=max(1, int(round(KS))))
        _text(dctx, cx0 + cw_ / 2.0, hy + 11, pkg, f_chip, SUB, "mm")

    # ---- 主区
    hy = L["hero_lab"]
    _text(dctx, PAD, hy + 7, "可用额度", F(F_CH, 11), DIM, "lm")
    if ok:
        _text(dctx, PW - PAD, hy + 7, f"剩余 {ratio:.1f}%", F(F_CH, 10.4), DIM, "rm")

    # 大数字
    num_col = ACCENT if (ok and ratio > 20) else (DANGER if ok else DIM)
    if ok:
        num_txt = fmt_credits(d.get("available", 0))
    elif loading:
        num_txt = "…"
    else:
        num_txt = "—"
    f_num = F(F_LAT_B, 31)
    # 缩字以适配（极端长数字）
    while TL(num_txt, f_num) > 200 and f_num.size > 22 * KS:
        f_num = ImageFont.truetype(F_LAT_B, f_num.size - 2)
    base_y = L["big_base"] + 1
    nw = TL(num_txt, f_num)
    draw_tracked(dctx, PAD - 1, base_y, num_txt, f_num, num_col, -1.0, "ls")
    _text(dctx, PAD - 1 + nw + 5, base_y, "额度", F(F_CH, 11), DIM if ok else SUB, "ls")

    # 6 格电量条（对应角色脚下 HUD 的 6 颗电量点）：平面实色格，无微光叠加
    by = L["bar"]
    gap = 3.6
    seg = (CW - gap * 5) / 6.0
    for i in range(6):
        sx0 = PAD + i * (seg + gap)
        if ok:
            col = ACCENT if i < lit else TRACK
        elif loading:
            col = (255, 255, 255, 16)
        else:
            col = TRACK
        _rrect(dctx, sx0, by, sx0 + seg, by + 4, 2, fill=col)

    # 底部小字
    fy = L["foot"]
    if ok:
        used = fmt_credits(d.get("used", 0))
        try:
            total = float(d.get("used") or 0) + float(d.get("available") or 0)
            foot_txt = f"已用 {used} · 共 {fmt_credits(total)} 额度"
        except (TypeError, ValueError):
            foot_txt = f"已用 {used} 额度"
    elif loading:
        foot_txt = "正在读取额度信息…"
    else:
        foot_txt = "暂时读不到额度"
    _text(dctx, PAD, fy, fit_text(foot_txt, F(F_CH, 10.4), CW), F(F_CH, 10.4), DIM, "lm")

    # ---- 两张核心卡片
    cy0 = L["cards"]
    card_h = 56
    card_w = (CW - 8) / 2.0
    nxt = d.get("next") if isinstance(d.get("next"), dict) else None
    days = nxt.get("daysRemaining") if nxt else None
    urgent = ok and isinstance(days, (int, float)) and days <= 3
    # Card A: 本月已用
    ax0 = PAD
    _rrect(dctx, ax0, cy0, ax0 + card_w, cy0 + card_h, 11, fill=CARD_BG, outline=CARD_BORDER, width=max(1, int(round(KS))))
    _text(dctx, ax0 + 9, cy0 + 13, "本月已用", F(F_CH, 10.4), DIM, "lm")
    if ok:
        va = fmt_credits(d.get("used", 0))
        f_v = F(F_LAT_B, 16)
        vw = TL(va, f_v)
        _text(dctx, ax0 + 9, cy0 + 31, va, f_v, TEXT, "lm")
        _text(dctx, ax0 + 9 + vw + 3, cy0 + 32, "额度", F(F_CH, 9.6), DIM, "lm")
        sub_a = f"日均 {fmt_credits(d.get('dailyRate', 0))} 额度"
    else:
        _text(dctx, ax0 + 9, cy0 + 31, "—", F(F_LAT_B, 16), DIM, "lm")
        sub_a = "—"
    _text(dctx, ax0 + 9, cy0 + 46, fit_text(sub_a, F(F_CH, 9.6), card_w - 18), F(F_CH, 9.6), DIM, "lm")

    # Card B: 最近到期
    bx0 = PAD + card_w + 8
    bcol = DANGER if urgent else CARD_BORDER
    _rrect(dctx, bx0, cy0, bx0 + card_w, cy0 + card_h, 11, fill=CARD_BG, outline=bcol, width=max(1, int(round(KS))))
    _text(dctx, bx0 + 9, cy0 + 13, "最近到期", F(F_CH, 10.4), DIM, "lm")
    if ok and nxt:
        vb = fmt_credits(nxt.get("credits", 0))
        f_v = F(F_LAT_B, 16)
        vw = TL(vb, f_v)
        _text(dctx, bx0 + 9, cy0 + 31, vb, f_v, (DANGER if urgent else TEXT), "lm")
        _text(dctx, bx0 + 9 + vw + 3, cy0 + 32, "额度", F(F_CH, 9.6), DIM, "lm")
        sub_b = fmt_expiry_short(nxt)
        if isinstance(days, (int, float)):
            sub_b += " · 今天到期" if days <= 0 else f" · 剩 {int(days)} 天"
    elif ok:
        _text(dctx, bx0 + 9, cy0 + 31, "—", F(F_LAT_B, 16), DIM, "lm")
        sub_b = "暂无到期额度"
    else:
        _text(dctx, bx0 + 9, cy0 + 31, "—", F(F_LAT_B, 16), DIM, "lm")
        sub_b = "—"
    _text(dctx, bx0 + 9, cy0 + 46, fit_text(sub_b, F(F_CH, 9.6), card_w - 18), F(F_CH, 9.6),
          (DANGER if urgent else DIM), "lm")

    # ---- 折叠栏：更多明细
    dy0 = L["drawer_top"]
    dy1 = L["drawer_bot"]
    dbody_bg = (62, 230, 176, 14) if open_accent else CARD_BG
    _rrect(dctx, PAD, dy0, PW - PAD, dy1, 11, fill=dbody_bg, outline=(ACCENT if open_accent else CARD_BORDER),
           width=max(1, int(round(KS))))
    h_cy = dy0 + 17
    _text(dctx, PAD + 10, h_cy, "更多明细", F(F_CH_B, 11), SUB, "lm")
    hint = "收起" if expanded else "点击展开"
    chev_col = ACCENT if open_accent else DIM
    hint_col = DIM
    # 折叠箭头
    chx = PW - PAD - 14
    if expanded:
        pts = [(chx - 4, h_cy + 2), (chx, h_cy - 2.4), (chx + 4, h_cy + 2)]
    else:
        pts = [(chx - 4, h_cy - 2), (chx, h_cy + 2.4), (chx + 4, h_cy - 2)]
    dctx.line([(p[0] * KS, p[1] * KS) for p in pts], fill=chev_col, width=max(1, int(round(1.6 * KS))), joint="curve")
    _text(dctx, chx - 10, h_cy + 0.2, hint, F(F_CH, 10), hint_col, "rm")

    # 抽屉内容
    if expanded:
        rows = _detail_rows(d, ok, loading)
        ry = L["body_top"] + 2
        for i, (k, v) in enumerate(rows):
            rcy = ry + i * 24 + 12
            if i > 0:
                dctx.line([(X(PAD + 10), Y(ry + i * 24)), (X(PW - PAD - 10), Y(ry + i * 24))],
                          fill=LINE, width=max(1, int(round(KS))))
            _text(dctx, PAD + 10, rcy, k, F(F_CH, 11.4), DIM, "lm")
            _text(dctx, PW - PAD - 10, rcy, fit_text(v, F(F_CH_B, 11.4), 170), F(F_CH_B, 11.4), TEXT, "rm")

    # ---- 底栏：更新时间 + 刷新
    fy = L["footer"]
    ts = d.get("ts") or 0
    upd = time.strftime("%H:%M:%S", time.localtime(ts)) if ts else "--:--:--"
    if ok and not d.get("stale"):
        left = f"更新于 {upd}"
    elif ok and d.get("stale"):
        left = f"上次成功 {upd}"
    elif loading:
        left = "正在读取已配置的数据源"
    else:
        src = str(d.get("sourceLabel") or "未配置数据源")
        err = str(d.get("error") or "")
        left = fit_text(f"{src} · {err}" if err else src, F(F_CH, 9.8), 180)
    _text(dctx, PAD + 1, fy, left, F(F_CH, 9.8), DIM, "lm")

    ref_txt = "刷新中…" if (d.get("refreshing") and ok) else "刷新"
    f_ref = F(F_CH_B, 10.2)
    ref_col = ACCENT
    if d.get("refreshing"):
        ref_col = DIM
    tw = TL(ref_txt, f_ref)
    rx1 = PW - PAD - 1
    _text(dctx, rx1, fy, ref_txt, f_ref, ref_col, "rm")
    icx = rx1 - tw - 9.5
    icy = fy
    r_ic = 3.6
    lw_i = max(1, int(round(1.35 * KS)))
    box_i = [(icx - r_ic) * KS, (icy - r_ic) * KS, (icx + r_ic) * KS, (icy + r_ic) * KS]
    dctx.arc(box_i, 40, 325, fill=ref_col, width=lw_i)
    ang = math.radians(325)
    ptx = icx + r_ic * math.cos(ang)
    pty = icy + r_ic * math.sin(ang)
    tx, ty = -math.sin(ang), math.cos(ang)
    nx, ny = math.cos(ang), math.sin(ang)
    tip = (ptx + tx * 3.0, pty + ty * 3.0)
    b1 = (ptx + nx * 2.2 - tx * 0.6, pty + ny * 2.2 - ty * 0.6)
    b2 = (ptx - nx * 2.2 - tx * 0.6, pty - ny * 2.2 - ty * 0.6)
    dctx.polygon([(tip[0] * KS, tip[1] * KS), (b1[0] * KS, b1[1] * KS), (b2[0] * KS, b2[1] * KS)], fill=ref_col)

    # 统一 alpha 合成到不透明底，卡片内部所有像素 alpha=255
    img = Image.alpha_composite(base, ov)
    out = img.resize((int(round((PW + 2 * PPAD) * SC)), int(round((PH + 2 * PPAD) * SC))), Image.LANCZOS)
    # 缩放后统一裁圆角，避免 Lanczos 在圆角边缘振铃进卡片内部产生透明孔洞
    mask = Image.new("L", out.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        [0, 0, out.width - 1, out.height - 1], radius=max(1, int(round(14 * SC))), fill=255)
    out.putalpha(mask)
    return out, L


def _detail_rows(d, ok, loading):
    if not ok:
        return [("日均消耗", "—"), ("预计可用", "—"), ("额度更新", "—"), ("套餐类型", "—")]
    try:
        daily = float(d.get("dailyRate") or 0)
        avail = float(d.get("available") or 0)
    except (TypeError, ValueError):
        daily, avail = 0.0, 0.0
    est = f"约 {int(avail / daily)} 天" if daily > 0.01 else "—"
    upd = time.strftime("%Y-%m-%d %H:%M", time.localtime(d.get("ts") or time.time()))
    pkg = str(d.get("packageName") or "")
    if pkg:
        pkg += " · 付费" if d.get("isPaid") else " · 免费"
    else:
        pkg = "—"
    return [("日均消耗", f"{fmt_credits(daily)} 额度/天"), ("预计可用", est),
            ("额度更新", upd), ("套餐类型", pkg)]


_avatar_cache = {}


def _avatar(px):
    im = _avatar_cache.get(px)
    if im is not None:
        return im
    try:
        src = Image.open(os.path.join(HERE, "assets", "ui", "avatar_calm.png")).convert("RGBA")
        # 统一成 2x 再裁圆
        n = max(1, int(round(px * KS)))
        src = src.resize((n, n), Image.LANCZOS)
        m = Image.new("L", (n, n), 0)
        ImageDraw.Draw(m).ellipse([0, 0, n - 1, n - 1], fill=255)
        a = ImageChops.multiply(src.split()[3], m)
        src.putalpha(a)
        im = src
    except Exception:
        im = Image.new("RGBA", (max(1, int(round(px * KS))), max(1, int(round(px * KS)))), (30, 40, 36, 255))
    _avatar_cache[px] = im
    return im


def _bgra(img):
    r, g, b, a = img.split()
    pm = Image.merge("RGBA", (ImageChops.multiply(b, a), ImageChops.multiply(g, a),
                              ImageChops.multiply(r, a), a))
    return pm.tobytes()


def build(data, out_dir, scale=1.0):
    set_scale(scale)
    os.makedirs(out_dir, exist_ok=True)
    variants = {}
    geo = None
    # 仅保留两种静态变体：主 UI 折叠 / 子项展开；悬停不改变任何状态或外观
    specs = [
        ("c0", dict(expanded=False)),
        ("e0", dict(expanded=True)),
    ]
    blobs = []
    off = 0
    for name, kw in specs:
        img, L = render_panel(data, **kw)
        w, h = img.size
        b = _bgra(img)
        variants[name] = {"off": off, "len": len(b), "w": w, "h": h}
        blobs.append(b)
        off += len(b)
        if geo is None:
            def px_(v):
                return int(round(v * SC))
            geo = {
                "pad": px_(PPAD), "pw": px_(PW), "scale": SC,
                "w": w, "h_collapsed": h,
                "h_expanded": int(round((L["ph"] + BODY_H + 2 * PPAD) * SC)),
                "drawer_top": px_(PPAD + L["drawer_top"]), "drawer_bot": px_(PPAD + L["drawer_bot"]),
                "drawer_bot_expanded": px_(PPAD + L["drawer_bot"] + BODY_H),
                "body_top": px_(PPAD + L["body_top"]), "body_h": px_(BODY_H),
                "drawer_x0": px_(PPAD + PAD), "drawer_x1": px_(PPAD + PW - PAD),
                "drawer_trigger": [px_(PPAD + PAD - 2), px_(PPAD + L["drawer_top"] - 3),
                                   px_(PPAD + PW - PAD + 2), px_(PPAD + L["drawer_bot"])],
                "refresh_rect": [px_(PPAD + PW - PAD - 58), px_(PPAD + L["footer"] - 11),
                                 px_(PPAD + PW - PAD + 2), px_(PPAD + L["footer"] + 11)],
                "ph": px_(L["ph"]),
            }
    tmp_bin = os.path.join(out_dir, "panel.bin.tmp")
    with open(tmp_bin, "wb") as f:
        for b in blobs:
            f.write(b)
    os.replace(tmp_bin, os.path.join(out_dir, "panel.bin"))
    meta = {"geo": geo, "variants": variants, "build_ts": time.time()}
    tmp_js = os.path.join(out_dir, "panel.json.tmp")
    with open(tmp_js, "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False)
    os.replace(tmp_js, os.path.join(out_dir, "panel.json"))


if __name__ == "__main__":
    # 预览模式: python panel_worker.py --preview out.png
    if len(sys.argv) >= 3 and sys.argv[1] == "--preview":
        BASE = {"ok": True, "ts": time.time(), "available": 913.23, "used": 766.77, "ratio": 54.4,
                "dailyRate": 27.38, "packageName": "体验版", "isPaid": False,
                "next": {"credits": 13.23, "expireAtLocal": "2027/1/18 18:29:06", "daysRemaining": 22}}
        low = dict(BASE, available=86.0, used=1594.0, ratio=5.1, next={"credits": 13.23, "expireAtLocal": "2027/1/18 18:29:06", "daysRemaining": 2})
        zero = dict(BASE, available=0.0, used=1680.0, ratio=0.0)
        stale = dict(BASE, stale=True)
        loading = {"ok": False, "loading": True, "ts": 0}
        offline = {"ok": False, "loading": False, "ts": 0, "error": "未配置数据源"}
        cases = [("ok", BASE, False), ("ok-expanded", BASE, True),
                 ("low", low, False), ("zero-expanded", zero, True),
                 ("stale", stale, False), ("loading", loading, False),
                 ("offline", offline, False)]
        imgs = []
        for name, dd, ex in cases:
            img, L = render_panel(dd, ex)
            keep = Image.new("RGB", img.size, (52, 58, 62)); keep.paste(img, (0, 0), img)
            imgs.append(keep)
        Wt = sum(i.size[0] for i in imgs[:4]) + 8 * 5
        Ht = max(i.size[1] for i in imgs[:4]) + max(i.size[1] for i in imgs[4:]) + 24
        sheet = Image.new("RGB", (Wt, Ht), (52, 58, 62))
        x = 8
        for i in imgs[:4]:
            sheet.paste(i, (x, 8)); x += i.size[0] + 8
        x = 8
        y = 8 + max(i.size[1] for i in imgs[:4]) + 8
        for i in imgs[4:]:
            sheet.paste(i, (x, y)); x += i.size[0] + 8
        sheet.save(sys.argv[2])
        print("preview saved", sys.argv[2], sheet.size)
    else:
        data = json.load(open(sys.argv[1], encoding="utf-8"))
        sc = float(sys.argv[3]) if len(sys.argv) > 3 else 1.0
        build(data, sys.argv[2], sc)
