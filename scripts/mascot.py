# -*- coding: utf-8 -*-
"""小翠额度看板娘 · 合规版独立桌面挂件（Windows）。

设计边界（逐条对照《WorkBuddy 开放平台开发者公约》）：
  - 2.2.4 / 2.3.1：原创名称与图标，不冒充任何平台官方出品；核心功能为「读取用户自配额度数据源并以
    桌面虚拟角色 + 面板可视化」，数据源由用户显式配置，未配置时如实提示，不伪造成功状态；
  - 2.4.4：首次启动显著提示本程序为虚拟角色可视化组件（非 AI 对话/真人服务），连续运行每 2 小时
    弹出休息提醒，不诱导情感依赖；
  - 2.5.1：使用示例数据时面板顶部固定显示「示例数据 · 非真实额度」警示条；
  - 2.8.2 / 2.8.3：只读 config.json 指向的单个本地 JSON 文件或向其 HTTP(S) 地址发起一次 GET；
    不读取其他文件、不获取凭证、不写注册表/计划任务、不安装后台守护、不调用任何私有接口。

用法：
  python mascot.py              # 启动挂件（需先配置 config.json）
  python mascot.py --check      # 只校验配置与数据源，不创建窗口
"""
import ctypes
import json
import math
import os
import subprocess
import sys
import threading
import time
from ctypes import wintypes as wt

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "scripts"))
import datasource  # noqa: E402

ASSETS = os.path.join(HERE, "assets")
FRAMES_DIR = ASSETS
UI_DIR = os.path.join(ASSETS, "ui")
PANEL_WORKER = os.path.join(HERE, "scripts", "panel_worker.py")
CONFIG_FILE = os.path.join(HERE, "config.json")
CONFIG_EXAMPLE = os.path.join(HERE, "config.example.json")
STATE_FILE = os.path.join(HERE, "state.json")
LOG_FILE = os.path.join(HERE, "mascot.log")
PANEL_DIR = os.path.join(HERE, "_runtime", "panel")
FIRST_RUN_FILE = os.path.join(HERE, "_runtime", "notice_seen.txt")
REST_INTERVAL = 2 * 3600       # 公约 2.4.4：连续使用超过 2 小时提示休息
REFRESH_INTERVAL = 60.0
STALE_ON_SHOW = 15.0

user32 = ctypes.WinDLL("user32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)
AC_SRC_OVER = 0
AC_SRC_ALPHA = 1
ULW_ALPHA = 2
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
WS_POPUP = 0x80000000
WS_EX_LAYERED = 0x00080000
WS_EX_TOPMOST = 0x00000008
WS_EX_TOOLWINDOW = 0x00000080
HTCLIENT = 1
WM_NCHITTEST = 0x0084
WM_LBUTTONDOWN = 0x0201
WM_LBUTTONUP = 0x0202
WM_RBUTTONUP = 0x0205
WM_MOUSEMOVE = 0x0200
WM_TIMER = 0x0113
WM_CLOSE = 0x0010
WM_NULL = 0x0000
WM_APP_DATA = 0x8001
WM_APP_PANEL = 0x8002
MF_STRING = 0x0000
MF_SEPARATOR = 0x0800
TPM_RETURNCMD = 0x0100
TPM_RIGHTBUTTON = 0x0002
SPI_GETWORKAREA = 0x0030
CREATE_NO_WINDOW = 0x08000000
ERROR_ALREADY_EXISTS = 183
MB_OK = 0
MB_ICONINFORMATION = 0x40


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", wt.DWORD), ("biWidth", wt.LONG), ("biHeight", wt.LONG),
                ("biPlanes", wt.WORD), ("biBitCount", wt.WORD), ("biCompression", wt.DWORD),
                ("biSizeImage", wt.DWORD), ("biXPelsPerMeter", wt.LONG),
                ("biYPelsPerMeter", wt.LONG), ("biClrUsed", wt.DWORD), ("biClrImportant", wt.DWORD)]


class BITMAPINFO(ctypes.Structure):
    _fields_ = [("bmiHeader", BITMAPINFOHEADER), ("bmiColors", wt.DWORD * 3)]


class BLENDFUNCTION(ctypes.Structure):
    _fields_ = [("BlendOp", ctypes.c_ubyte), ("BlendFlags", ctypes.c_ubyte),
                ("SourceConstantAlpha", ctypes.c_ubyte), ("AlphaFormat", ctypes.c_ubyte)]


class WNDCLASSEXW(ctypes.Structure):
    _fields_ = [("cbSize", wt.UINT), ("style", wt.UINT), ("lpfnWndProc", WNDPROC),
                ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int),
                ("hInstance", wt.HANDLE), ("hIcon", wt.HANDLE), ("hCursor", wt.HANDLE),
                ("hBrush", wt.HANDLE), ("lpszMenuName", wt.LPCWSTR), ("lpszClassName", wt.LPCWSTR),
                ("hIconSm", wt.HANDLE)]


user32.SetWindowLongW.argtypes = [wt.HWND, ctypes.c_int, ctypes.c_long]
user32.SetWindowLongW.restype = ctypes.c_long
user32.CreateWindowExW.argtypes = [wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD, ctypes.c_int, ctypes.c_int,
                                   ctypes.c_int, ctypes.c_int, wt.HWND, wt.HMENU, wt.HANDLE, wt.LPVOID]
user32.CreateWindowExW.restype = wt.HWND
user32.UpdateLayeredWindow.argtypes = [wt.HWND, wt.HDC, ctypes.POINTER(wt.POINT), ctypes.POINTER(wt.SIZE),
                                       wt.HDC, ctypes.POINTER(wt.POINT), wt.DWORD, ctypes.POINTER(BLENDFUNCTION),
                                       wt.DWORD]
user32.MessageBoxW.argtypes = [wt.HWND, wt.LPCWSTR, wt.LPCWSTR, wt.UINT]
user32.MessageBoxW.restype = ctypes.c_int
user32.DestroyWindow.argtypes = [wt.HWND]
user32.PostMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
user32.GetMessageW.argtypes = [ctypes.POINTER(wt.MSG), wt.HWND, wt.UINT, wt.UINT]
user32.TranslateMessage.argtypes = [ctypes.POINTER(wt.MSG)]
user32.DispatchMessageW.argtypes = [ctypes.POINTER(wt.MSG)]
user32.DefWindowProcW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
user32.DefWindowProcW.restype = LRESULT
user32.SetWindowPos.argtypes = [wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                ctypes.c_int, wt.UINT]
user32.SetForegroundWindow.argtypes = [wt.HWND]
user32.SetCapture.argtypes = [wt.HWND]
user32.ReleaseCapture.argtypes = []
user32.GetCursorPos.argtypes = [ctypes.POINTER(wt.POINT)]
user32.CreatePopupMenu.argtypes = []
user32.CreatePopupMenu.restype = wt.HMENU
user32.AppendMenuW.argtypes = [wt.HMENU, wt.UINT, ctypes.c_uint, wt.LPCWSTR]
user32.TrackPopupMenu.argtypes = [wt.HMENU, wt.UINT, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                  wt.HWND, wt.LPVOID]
user32.TrackPopupMenu.restype = ctypes.c_int
user32.DestroyMenu.argtypes = [wt.HMENU]
user32.SetTimer.argtypes = [wt.HWND, ctypes.c_uint, wt.UINT, wt.LPVOID]
user32.RegisterClassExW.argtypes = [ctypes.POINTER(WNDCLASSEXW)]
user32.RegisterClassExW.restype = wt.ATOM
user32.LoadCursorW.argtypes = [wt.HANDLE, ctypes.c_void_p]
user32.LoadCursorW.restype = wt.HANDLE
user32.GetDC.argtypes = [wt.HWND]
user32.GetDC.restype = wt.HDC
user32.ReleaseDC.argtypes = [wt.HWND, wt.HDC]
gdi32.CreateCompatibleDC.argtypes = [wt.HDC]
gdi32.CreateCompatibleDC.restype = wt.HDC
gdi32.CreateDIBSection.argtypes = [wt.HDC, ctypes.POINTER(BITMAPINFO), wt.UINT,
                                   ctypes.POINTER(ctypes.c_void_p), wt.HANDLE, wt.DWORD]
gdi32.CreateDIBSection.restype = wt.HBITMAP
gdi32.SelectObject.argtypes = [wt.HDC, wt.HGDIOBJ]
gdi32.SelectObject.restype = wt.HGDIOBJ
gdi32.DeleteObject.argtypes = [wt.HGDIOBJ]
gdi32.DeleteDC.argtypes = [wt.HDC]
kernel32.CreateMutexW.argtypes = [wt.LPVOID, wt.BOOL, wt.LPCWSTR]
kernel32.CreateMutexW.restype = wt.HANDLE


def log(msg):
    try:
        os.makedirs(os.path.dirname(LOG_FILE), exist_ok=True)
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write("%s %s\n" % (time.strftime("%H:%M:%S"), msg))
    except OSError:
        pass


def work_area():
    r = wt.RECT()
    if user32.SystemParametersInfoW(SPI_GETWORKAREA, 0, ctypes.byref(r), 0):
        return (r.left, r.top, r.right, r.bottom)
    return (0, 0, user32.GetSystemMetrics(0), user32.GetSystemMetrics(1))


def dpi_scale():
    try:
        hdc = user32.GetDC(None)
        v = gdi32.GetDeviceCaps(hdc, 88)  # LOGPIXELSX
        user32.ReleaseDC(None, hdc)
        return max(1.0, min(2.0, v / 96.0))
    except Exception:
        return 1.0


SCALE = 1.0
CAT_PX = 176
PANEL_W = 304
_frame_file = None
_frames = {}
_anims = {}
_frame_size = 176


def load_frames():
    global _frame_file, _frames, _anims, _frame_size, CAT_PX
    meta = json.load(open(os.path.join(FRAMES_DIR, "frames.json"), encoding="utf-8"))
    fh = open(os.path.join(FRAMES_DIR, "frames.bin"), "rb")
    _frame_file = fh
    _frames = meta["reg"]
    _anims = meta.get("anims") or {}
    _frame_size = int(meta.get("size", 176))
    CAT_PX = int(round(_frame_size * SCALE))


def frame_bytes(role, lit):
    ref = _frames.get("%s|%d|n" % (role, lit)) or _frames.get("loading|0|n")
    if ref is None:
        return None
    off, ln = ref
    _frame_file.seek(off)
    return _frame_file.read(ln)


def anim_bytes(name, idx):
    arr = _anims.get(name) or []
    if not arr:
        return None
    off, ln = arr[idx % len(arr)]
    _frame_file.seek(off)
    return _frame_file.read(ln)


def upload_layered(hwnd, x, y, bgra, w, h):
    if not hwnd or not bgra or len(bgra) != w * h * 4:
        return
    dc = user32.GetDC(None)
    mdc = gdi32.CreateCompatibleDC(dc)
    bmi = BITMAPINFO()
    bmi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
    bmi.bmiHeader.biWidth = w
    bmi.bmiHeader.biHeight = -h
    bmi.bmiHeader.biPlanes = 1
    bmi.bmiHeader.biBitCount = 32
    bits = ctypes.c_void_p()
    bmp = gdi32.CreateDIBSection(mdc, ctypes.byref(bmi), 0, ctypes.byref(bits), None, 0)
    ctypes.memmove(bits, bgra, w * h * 4)
    old = gdi32.SelectObject(mdc, bmp)
    blend = BLENDFUNCTION(AC_SRC_OVER, 0, 255, AC_SRC_ALPHA)
    user32.UpdateLayeredWindow(hwnd, dc, ctypes.byref(wt.POINT(int(x), int(y))),
                               ctypes.byref(wt.SIZE(w, h)), mdc, ctypes.byref(wt.POINT(0, 0)),
                               0, ctypes.byref(blend), ULW_ALPHA)
    gdi32.SelectObject(mdc, old)
    gdi32.DeleteObject(bmp)
    gdi32.DeleteDC(mdc)
    user32.ReleaseDC(None, dc)


# --------------------------------------------------------------------------- 数据与配置
data_lock = threading.Lock()
data = {"ok": False, "ts": 0.0, "loading": True, "error": "", "sourceLabel": "", "isDemo": False}
cfg_lock = threading.Lock()
cfg_cache = None
cfg_mtime = 0.0
last_fetch = 0.0
stop_evt = threading.Event()
refresh_req = threading.Event()

cat_hwnd = None
panel_hwnd = None
cat_pos = [0, 0]
panel_xy = [0, 0]
panel_bundle = None
panel_visible = False
drawer_open = False
panel_want = False
dragging = False
drag_moved = False
drag_start_cursor = (0, 0)
drag_start_cat = (0, 0)
cur_role = "loading"
cur_lit = 0
anim_name = None
anim_idx = 0
anim_until = 0.0
_cls_procs = []
start_time = time.time()
next_rest_notice = start_time + REST_INTERVAL


def get_data():
    with data_lock:
        return dict(data)


def set_data(d):
    global data
    with data_lock:
        data = dict(d)
    if cat_hwnd:
        user32.PostMessageW(cat_hwnd, WM_APP_DATA, 0, 0)


def load_config():
    """每次读取前检查 mtime，用户改 config.json 后无需重启。"""
    global cfg_cache, cfg_mtime
    try:
        mt = os.path.getmtime(CONFIG_FILE)
        if cfg_cache is not None and mt == cfg_mtime:
            return cfg_cache
        with open(CONFIG_FILE, "r", encoding="utf-8") as f:
            raw = json.load(f)
        nc, err = datasource.validate_config(raw)
        if err:
            log("config invalid: " + err)
            return None
        cfg_cache, cfg_mtime = nc, mt
        return nc
    except FileNotFoundError:
        return None
    except Exception as e:  # noqa: BLE001
        log("config read failed: %s" % e)
        return None


def fetch_once(force=False):
    global last_fetch
    cfg = load_config()
    if cfg is None:
        return datasource.error_result("未配置数据源：请编辑 config.json 后右键挂件刷新")
    if not force and last_fetch and time.time() - last_fetch < 1.0:
        return None
    last_fetch = time.time()
    return datasource.read_once(cfg)


def role_of(d):
    if not d.get("ok"):
        return "loading" if d.get("loading") else "offline", 0
    r = max(0.0, min(100.0, float(d.get("ratio") or 0)))
    lit = 0 if r <= 0 else max(1, min(6, int(round(r / 100.0 * 6.0))))
    if r >= 70:
        return "happy", lit
    if r >= 20:
        return "calm", lit
    return ("sleep", 0) if r <= 0 else ("tired", lit)


def load_cached_panel():
    global panel_bundle
    try:
        meta = json.load(open(os.path.join(PANEL_DIR, "panel.json"), encoding="utf-8"))
        blob = open(os.path.join(PANEL_DIR, "panel.bin"), "rb").read()
        panel_bundle = {
            "geo": meta["geo"],
            "variants": meta["variants"],
            "bgra": {k: blob[v["off"]:v["off"] + v["len"]] for k, v in meta["variants"].items()},
        }
    except Exception:
        panel_bundle = None


def build_panel(d):
    payload = os.path.join(PANEL_DIR, "payload.json")
    try:
        os.makedirs(PANEL_DIR, exist_ok=True)
        with open(payload, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False)
        cp = subprocess.run([sys.executable, PANEL_WORKER, payload, PANEL_DIR, "%.4f" % SCALE],
                            capture_output=True, timeout=40, creationflags=CREATE_NO_WINDOW)
        if cp.returncode == 0:
            load_cached_panel()
            if cat_hwnd:
                user32.PostMessageW(cat_hwnd, WM_APP_PANEL, 0, 0)
        else:
            log("panel worker rc=%s %s" % (cp.returncode, cp.stderr.decode("utf-8", "replace")[:200]))
    except Exception as e:  # noqa: BLE001
        log("panel build failed: %s" % e)


def data_worker():
    last_good = None
    fail = 0
    while not stop_evt.wait(0.5):
        now = time.time()
        interval = REFRESH_INTERVAL * min(8, 2 ** min(fail, 3)) if fail else REFRESH_INTERVAL
        need = now - last_fetch >= interval or refresh_req.is_set()
        d_ts = get_data().get("ts") or 0
        if not need and panel_visible and d_ts > 0 and (now - d_ts) > STALE_ON_SHOW:
            need = True
        if not need:
            continue
        refresh_req.clear()
        d = fetch_once(force=True)
        if d is None:
            continue
        if d.get("ok"):
            fail = 0
            last_good = d
            set_data(d)
            threading.Thread(target=build_panel, args=(d,), daemon=True).start()
        else:
            fail += 1
            log("fetch failed: " + str(d.get("error")))
            if last_good and not last_good.get("isDemo"):
                keep = dict(last_good)
                keep.update(stale=True, error=d.get("error"), refreshing=False)
                set_data(keep)
            else:
                set_data(d)
                threading.Thread(target=build_panel, args=(d,), daemon=True).start()


# --------------------------------------------------------------------------- 位置和面板
def clamp_pos(x, y):
    l, t, r, b = work_area()
    return max(l, min(int(round(x)), r - CAT_PX)), max(t, min(int(round(y)), b - CAT_PX))


def load_state():
    try:
        st = json.load(open(STATE_FILE, encoding="utf-8"))
        if st.get("v") == 1:
            return clamp_pos(float(st["x"]), float(st["y"]))
    except Exception:
        pass
    l, t, r, b = work_area()
    return clamp_pos(r - CAT_PX - 24, t + (b - t) * 0.42)


def save_state():
    try:
        with open(STATE_FILE, "w", encoding="utf-8") as f:
            json.dump({"v": 1, "x": cat_pos[0], "y": cat_pos[1]}, f)
    except OSError:
        pass


def draw_cat():
    b = frame_bytes(cur_role, cur_lit)
    if anim_name and time.time() < anim_until:
        ab = anim_bytes(anim_name, int((time.time() - anim_until) * 12))
        if ab:
            b = ab
    if b:
        upload_layered(cat_hwnd, cat_pos[0], cat_pos[1], b, CAT_PX, CAT_PX)


def panel_variant():
    return "e0" if drawer_open else "c0"


def panel_size():
    if not panel_bundle:
        return int(round(PANEL_W * SCALE)), int(round(320 * SCALE))
    vs = panel_bundle["variants"]
    v = vs.get(panel_variant()) or next(iter(vs.values()))
    return v["w"], v["h"]


def compute_panel_xy():
    w, h = panel_size()
    l, t, r, b = work_area()
    x = cat_pos[0] - w - 8
    if x < l + 4:
        x = cat_pos[0] + CAT_PX + 8
    x = max(l + 4, min(x, r - w - 4))
    y = max(t + 4, min(cat_pos[1], b - h - 4))
    return int(x), int(y)


def draw_panel():
    global panel_xy
    if not panel_visible or not panel_bundle:
        return
    panel_xy = compute_panel_xy()
    v = panel_bundle["variants"].get(panel_variant())
    b = panel_bundle["bgra"].get(panel_variant())
    if v and b:
        upload_layered(panel_hwnd, panel_xy[0], panel_xy[1], b, v["w"], v["h"])


def show_panel():
    global panel_visible, panel_want, drawer_open
    drawer_open = False
    if not panel_bundle:
        panel_want = True
        return
    panel_visible = True
    panel_want = False
    draw_panel()
    if time.time() - last_fetch > STALE_ON_SHOW:
        refresh_req.set()


def hide_panel():
    global panel_visible, drawer_open
    panel_visible = False
    drawer_open = False
    if panel_hwnd:
        user32.SetWindowPos(panel_hwnd, None, -4000, -4000, 0, 0,
                            SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE)


def toggle_panel():
    if panel_visible:
        hide_panel()
    else:
        show_panel()


def on_panel_click(lparam):
    if not panel_bundle:
        return
    mx, my = lparam & 0xFFFF, (lparam >> 16) & 0xFFFF
    g = panel_bundle["geo"]
    tr = g.get("drawer_trigger")
    if tr and tr[0] <= mx <= tr[2] and tr[1] <= my <= tr[3]:
        global drawer_open
        drawer_open = not drawer_open
        draw_panel()
        return
    rr = g.get("refresh_rect")
    if rr and rr[0] <= mx <= rr[2] and rr[1] <= my <= rr[3]:
        refresh_req.set()


def open_config():
    if not os.path.isfile(CONFIG_FILE):
        import shutil
        shutil.copyfile(CONFIG_EXAMPLE, CONFIG_FILE)
    try:
        os.startfile(CONFIG_FILE)
    except Exception as e:  # noqa: BLE001
        log("open config failed: %s" % e)
        user32.MessageBoxW(cat_hwnd, "请手动编辑：" + CONFIG_FILE, "小翠额度看板娘", MB_OK | MB_ICONINFORMATION)


def on_context_menu():
    pt = wt.POINT()
    user32.GetCursorPos(ctypes.byref(pt))
    hm = user32.CreatePopupMenu()
    user32.AppendMenuW(hm, MF_STRING, 1, "立即刷新额度")
    user32.AppendMenuW(hm, MF_STRING, 2, "编辑数据源配置")
    user32.AppendMenuW(hm, MF_SEPARATOR, 0, None)
    user32.AppendMenuW(hm, MF_STRING, 4, "重置位置")
    user32.AppendMenuW(hm, MF_STRING, 3, "退出")
    user32.SetForegroundWindow(cat_hwnd)
    cmd = user32.TrackPopupMenu(hm, TPM_RETURNCMD | TPM_RIGHTBUTTON, pt.x, pt.y, 0, cat_hwnd, None)
    user32.PostMessageW(cat_hwnd, WM_NULL, 0, 0)
    user32.DestroyMenu(hm)
    if cmd == 1:
        refresh_req.set()
    elif cmd == 2:
        open_config()
    elif cmd == 4:
        try:
            os.remove(STATE_FILE)
        except OSError:
            pass
        cat_pos[0], cat_pos[1] = load_state()
        draw_cat()
    elif cmd == 3:
        user32.DestroyWindow(cat_hwnd)


def show_ai_notice():
    """公约 2.4.4：显著提示虚拟角色属性，且连续使用每 2 小时提醒休息。"""
    global next_rest_notice
    now = time.time()
    if not os.path.isfile(FIRST_RUN_FILE):
        try:
            os.makedirs(os.path.dirname(FIRST_RUN_FILE), exist_ok=True)
            open(FIRST_RUN_FILE, "w", encoding="utf-8").write("seen\n")
        except OSError:
            pass
        user32.MessageBoxW(
            cat_hwnd,
            "本程序是本地虚拟角色可视化挂件，不提供 AI 对话或真人服务。\r\n"
            "面板数值仅来自你自行配置的本地 JSON 文件或自建 HTTP 接口。\r\n"
            "首次使用请编辑 config.json 指定数据源；右键挂件可随时退出。",
            "小翠额度看板娘 · 使用提示", MB_OK | MB_ICONINFORMATION)
        next_rest_notice = now + REST_INTERVAL
    elif now >= next_rest_notice:
        next_rest_notice = now + REST_INTERVAL
        user32.MessageBoxW(cat_hwnd, "已连续使用本挂件超过 2 小时，建议休息一下。",
                           "小翠额度看板娘 · 休息提醒", MB_OK | MB_ICONINFORMATION)


def wndproc(hwnd, msg, wparam, lparam):
    try:
        return _wndproc(hwnd, msg, wparam, lparam)
    except Exception:
        log("wndproc exception on msg=0x%x" % msg)
        return 0


def _wndproc(hwnd, msg, wparam, lparam):
    global dragging, drag_moved, drag_start_cursor, drag_start_cat, cur_role, cur_lit, anim_name, anim_until
    if msg == WM_NCHITTEST:
        return HTCLIENT  # 整窗 100% 可点
    if msg == WM_LBUTTONDOWN:
        dragging = True
        drag_moved = False
        user32.GetCursorPos(ctypes.byref(pt := wt.POINT()))
        drag_start_cursor = (pt.x, pt.y)
        drag_start_cat = tuple(cat_pos)
        user32.SetCapture(hwnd)
        return 0
    if msg == WM_MOUSEMOVE and dragging and (wparam & 0x0001):
        user32.GetCursorPos(ctypes.byref(pt := wt.POINT()))
        dx, dy = pt.x - drag_start_cursor[0], pt.y - drag_start_cursor[1]
        if not drag_moved:
            if abs(dx) + abs(dy) <= 4:
                return 0
            drag_moved = True
            hide_panel()
        nx, ny = clamp_pos(drag_start_cat[0] + dx, drag_start_cat[1] + dy)
        if (nx, ny) != tuple(cat_pos):
            cat_pos[0], cat_pos[1] = nx, ny
            upload_layered(hwnd, nx, ny, frame_bytes(cur_role, cur_lit), CAT_PX, CAT_PX)
        return 0
    if msg == WM_LBUTTONUP:
        if not dragging:
            return 0
        dragging = False
        user32.ReleaseCapture()
        if drag_moved:
            save_state()
        else:
            toggle_panel()
        return 0
    if msg == WM_RBUTTONUP:
        on_context_menu()
        return 0
    if msg == WM_APP_DATA:
        d = get_data()
        cur_role, cur_lit = role_of(d)
        draw_cat()
        if panel_visible and panel_bundle:
            draw_panel()
        return 0
    if msg == WM_APP_PANEL:
        if panel_want and not panel_visible:
            show_panel()
        elif panel_visible:
            draw_panel()
        return 0
    if msg == WM_TIMER:
        d = get_data()
        nr, nl = role_of(d)
        if nr != cur_role or nl != cur_lit:
            cur_role, cur_lit = nr, nl
            anim_name = {"sleep": "zzz", "loading": "dots", "offline": "alert"}.get(nr)
            anim_until = time.time() + (6.0 if anim_name else 0.0)
            draw_cat()
        elif anim_name and time.time() < anim_until:
            draw_cat()
        show_ai_notice()
        return 0
    if msg == WM_CLOSE:
        stop_evt.set()
        hide_panel()
        user32.DestroyWindow(cat_hwnd)
        return 0
    return user32.DefWindowProcW(hwnd, msg, wparam, lparam)


def register_class(name, cursor_id):
    wc = WNDCLASSEXW()
    wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
    wc.lpfnWndProc = WNDPROC(wndproc)
    wc.hInstance = kernel32.GetModuleHandleW(None)
    wc.hCursor = user32.LoadCursorW(None, ctypes.c_void_p(cursor_id))
    wc.lpszClassName = name
    if not user32.RegisterClassExW(ctypes.byref(wc)) and ctypes.get_last_error() != 1410:
        raise OSError("RegisterClassExW failed: %s" % ctypes.get_last_error())
    _cls_procs.append(wc.lpfnWndProc)


def main():
    global SCALE, cat_hwnd, panel_hwnd, cat_pos, panel_bundle
    if "--check" in sys.argv:
        nc = load_config()
        if not nc:
            print("配置无效或缺失：" + CONFIG_FILE)
            return 1
        d = datasource.read_once(nc)
        print(json.dumps(d, ensure_ascii=False, indent=2))
        return 0 if d.get("ok") else 2
    _mutex = kernel32.CreateMutexW(None, False, "Local\\XiaoCuiQuotaMascot_v1")
    if ctypes.get_last_error() == ERROR_ALREADY_EXISTS:
        log("already running")
        return 0
    SCALE = 1.0  # 预烘焙帧为 176px 固定尺寸，避免 DPI 缩放造成位图尺寸不匹配
    load_frames()
    cat_pos[0], cat_pos[1] = load_state()
    load_cached_panel()
    hinst = kernel32.GetModuleHandleW(None)
    register_class("XiaoCuiQuotaMascot", 32649)
    register_class("XiaoCuiQuotaMascotPanel", 32512)
    cat_hwnd = user32.CreateWindowExW(
        WS_EX_LAYERED | WS_EX_TOPMOST | WS_EX_TOOLWINDOW, "XiaoCuiQuotaMascot", "XiaoCuiQuotaMascot",
        WS_POPUP, -4000, -4000, CAT_PX, CAT_PX, None, None, hinst, None)
    panel_hwnd = user32.CreateWindowExW(
        WS_EX_LAYERED | WS_EX_TOPMOST | WS_EX_TOOLWINDOW, "XiaoCuiQuotaMascotPanel", "XiaoCuiQuotaMascotPanel",
        WS_POPUP, -4000, -4000, int(round(PANEL_W * SCALE)), int(round(320 * SCALE)), None, None, hinst, None)
    if not cat_hwnd or not panel_hwnd:
        log("CreateWindowExW failed: %s" % ctypes.get_last_error())
        return 1
    draw_cat()
    threading.Thread(target=data_worker, daemon=True).start()
    user32.SetTimer(cat_hwnd, 1, 250, None)
    show_ai_notice()
    log("started pid=%s scale=%.2f" % (os.getpid(), SCALE))
    msg = wt.MSG()
    while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
        user32.TranslateMessage(ctypes.byref(msg))
        user32.DispatchMessageW(ctypes.byref(msg))
    stop_evt.set()
    log("exit")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
