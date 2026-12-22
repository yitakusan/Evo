"""Evo 窗口的启动画面（splash.py、app_window.py 的 page_shown / remember_theme、base.html 里调它们的那几句）。

- 颜色、标题栏的尺寸和面板的样式表（style.css）一样：网页换上来时标题栏不跳
- 主题：面板选的深色 / 浅色照用；跟随系统、没记过时看 Windows 的深浅色
- 位置：图标、字、加载条在标题栏下面居中，按 Windows 的缩放比例放大；加载条走动的那一段不出条
- 那行字：写的是"APEX 爱好家"，字体里真的有每个字（缺字会画成方框）；电脑上没有雅黑时不画这行字，也不出错
- E 标和网页里的（_logo.html）是同样的形状
- 真的用 WinForms 画一张（不显示窗口）：标题栏、图标、加载条都画上了；拿掉以后控件也没了
- 自定义标题栏的 WinForms 窗体在显示前就有可用的系统最小化命令
- 窗口记主题：只记认得的值，没变就不写 settings.json；网页画好、换主题时会调

运行：python tests/test_splash.py
"""

import ctypes
import re
import threading
from ctypes import wintypes
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from fake_game import ROOT, report  # 要在项目代码之前导入（设置临时数据文件夹）
from _bootstrap import panel_css

from PIL import Image, ImageChops  # noqa: E402

import app_window  # noqa: E402
import splash  # noqa: E402

CSS = panel_css()
BASE = (ROOT / "panel" / "templates" / "base.html").read_text(encoding="utf-8")
LOGO = (ROOT / "panel" / "templates" / "_logo.html").read_text(encoding="utf-8")
CSS_NAMES = {"bg": "--bg", "border": "--border", "text": "--text", "muted": "--muted", "accent": "--accent"}


def css_block(selector):
    start = CSS.index(selector + " {")
    return CSS[start:CSS.index("\n}", start)]


def css_var(block, name):
    """这个变量的颜色；半透明的（rgba）换算成叠在 --bg 上以后的颜色。"""
    value = re.search(rf"(?<![\w-]){re.escape(name)}:\s*(#[0-9A-Fa-f]{{6}}|rgba\([^)]*\))", block).group(1)
    if value.startswith("#"):
        return value.upper()
    *rgb, alpha = [float(v) for v in value[5:-1].split(",")]
    bg = css_var(block, "--bg")
    under = [int(bg[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02X%02X%02X" % tuple(round(u + alpha * (c - u)) for c, u in zip(rgb, under))


def style_checks():
    blocks = {"dark": css_block(':root, [data-theme="dark"]'), "light": css_block('[data-theme="light"]')}
    same = all(splash.THEMES[theme][key].upper() == css_var(blocks[theme], name)
               for theme in blocks for key, name in CSS_NAMES.items())
    same_bar = "--titlebar-bg: var(--bg);" in CSS and all(c["titlebar"] == c["bg"] for c in splash.THEMES.values())
    titlebar = re.search(r"\.titlebar \{[^}]*height: (\d+)px", CSS).group(1)
    button = re.search(r"\.win-btn \{[^}]*width: (\d+)px", CSS).group(1)
    pad = re.search(r"\.titlebar-drag \{[^}]*gap: (\d+)px; padding-left: (\d+)px", CSS).groups()
    size, spacing = re.search(r"\.titlebar-name \{[^}]*font-size: (\d+)px; letter-spacing: ([\d.]+)em", CSS).groups()
    mark = re.search(r"\.e-mark \{[^}]*height: (\d+)px", CSS).group(1)
    paths = re.findall(r' d="M([\d. L]+)Z"', LOGO)
    shapes = [[tuple(int(v) for v in point.split()) for point in path.split("L")] for path in paths]
    return {
        "两个主题的颜色和 style.css 一样（底色、标题栏、边框、字、灰字、蓝色）": same and same_bar,
        "标题栏高度、按钮宽度、E 标的高、E 标和字的间距、字号和字间距和 style.css 一样":
        (int(titlebar), int(button), int(pad[0]), int(pad[1]), int(mark), int(size), float(spacing) * int(size))
        == (splash.TITLEBAR_H, splash.WIN_BTN_W, splash.TITLE_GAP, splash.TITLE_PAD, splash.TITLE_ICON,
            splash.TITLE_FONT[1], splash.TITLE_FONT[2]),
        "标题栏写的字和网页里的一样": f">{splash.TITLE}<" in BASE,
        "E 标和网页里的（_logo.html）形状一样": shapes == [splash.MARK_BODY, splash.MARK_TOP]
        and 'viewBox="%d %d %d %d"' % splash.MARK_BOX in LOGO,
    }


def theme_checks():
    with mock.patch.object(splash.winreg, "OpenKey", side_effect=OSError("没有这一项")):
        unreadable = splash.windows_light()
    return {
        "面板选了深色 / 浅色：照用，不管 Windows": splash.resolve_theme("dark", light=True) == "dark"
        and splash.resolve_theme("light", light=False) == "light",
        "跟随系统、没记过、记的值认不得：看 Windows 的深浅色":
        [splash.resolve_theme(c, light=True) for c in ("system", None, "blue")] == ["light"] * 3
        and [splash.resolve_theme(c, light=False) for c in ("system", None, "blue")] == ["dark"] * 3,
        "读不到 Windows 的设置：当深色": unreadable is False,
    }


def layout_checks():
    sizes = {"icon": (48, 48), "tagline": (90, 14)}
    at = splash.layout(1280, 860, 1.0, sizes)
    ix, iy = at["icon"]
    tx, ty = at["tagline"]
    bx, by, bw, bh = at["bar"]
    group_top, group_bottom = iy, by + bh
    hi = splash.layout(1600, 1075, 1.25, {"icon": (60, 60), "tagline": (112, 18)})
    segs = [splash.bar_segment(t / 100, 56) for t in range(0, 300)]
    shown = [s for s in segs if s]
    return {
        "图标、字、加载条左右居中": ix + 24 == 640 and tx + 45 == 640 and bx + bw // 2 == 640,
        "从上到下：图标、字、加载条，中间隔开": iy + 48 < ty and ty + 14 < by,
        "一组东西在标题栏下面上下居中":
        abs((group_top - at["titlebar"]) - (860 - group_bottom)) <= 1 and group_top > at["titlebar"],
        "标题栏 34 像素，三个按钮各 46 像素靠右": at["titlebar"] == 34 and at["buttons"] == [1280 - 138, 1280 - 92, 1280 - 46],
        "缩放 125%：标题栏、按钮、加载条跟着放大，边框还是 1 像素":
        hi["titlebar"] == round(34 * 1.25) and hi["buttons"][2] == 1600 - round(46 * 1.25)
        and hi["bar"][2] == round(splash.BAR_W * 1.25) and hi["line"] == 1,
        "缩放 200%：边框 2 像素": splash.layout(2560, 1720, 2.0, sizes)["line"] == 2,
        "加载条：走动的那一段从不出条，一趟里有在动": all(0 <= a < b <= 56 for a, b in shown)
        and len({a for a, _ in shown}) > 10,
        "加载条：刚开始那一刻还在条外面（从左边进来）": segs[0] is None,
    }


def notdef_mask(font):
    return font.getmask("￿")  # 字体里一定没有的字：画出来的就是"缺字"的样子


def has_glyph(font, ch):
    mask, missing = font.getmask(ch), notdef_mask(font)
    if mask.getbbox() is None:
        return False
    if mask.size != missing.size:
        return True
    a, b = Image.new("L", mask.size), Image.new("L", missing.size)
    a.putdata(list(mask))
    b.putdata(list(missing))
    return ImageChops.difference(a, b).getbbox() is not None


def font_checks():
    title = splash.text_image([(splash.TITLE, *splash.TITLE_FONT)], 1.0, "#FFFFFF")
    mark = splash.mark_image(72, "#FFFFFF", "#6B98F2")
    with mock.patch.object(splash, "TAGLINE", [("APEX", splash.LATIN, 20, 1), ("爱好家", (Path("没有这个.ttc"), 1), 20, 2)]):
        none = splash.tagline_image(1.0, "#FFFFFF")
    out = {
        "那行字写的是\"APEX 爱好家\"": [part[0] for part in splash.TAGLINE] == ["APEX", "爱好家"],
        "电脑上没有雅黑：不画那行字，也不出错": none.size == (1, 1) and none.getchannel("A").getbbox() is None,
        "标题栏的 EVO TRACKER 用面板的 Chakra Petch 画得出来": title.getchannel("A").getbbox() is not None,
        "E 标：72 高、宽窄按比例，竖笔是字的颜色、上横是蓝色、右下角空着": mark.size == (68, 72)
        and mark.getpixel((6, 40)) == (255, 255, 255, 255) and mark.getpixel((36, 6)) == (0x6B, 0x98, 0xF2, 255)
        and mark.getpixel((66, 70))[3] == 0,
    }
    if not splash.CJK[0].is_file():
        print("  ⏭ 跳过：这台电脑没有微软雅黑，那行字画得对不对没查")
        return out
    img, img2 = splash.tagline_image(1.0, "#B1B1B2"), splash.tagline_image(2.0, "#B1B1B2")
    return {
        **out,
        "那行字的每个字字体里都有（不会画成方框）": all(
            has_glyph(splash.load_font(file, 40), ch) for text, file, _, _ in splash.TAGLINE for ch in text),
        "（检查本身有效：字体里没有的字认得出来）": not has_glyph(splash.load_font(splash.LATIN, 40), "爱"),
        "那行字画出来了：透明底、有字，200% 时大约两倍大": img.getchannel("A").getbbox() is not None
        and img.getpixel((0, 0))[3] == 0 and 1.8 < img2.width / img.width < 2.2,
    }


def draw_checks():
    """真的建一个 WinForms 窗口（不显示），盖上启动画面，画进一张图里看。WinForms 要在 STA 线程里。"""
    result = {}

    def run():
        from System.Drawing import Bitmap, Rectangle, Size
        from System.Windows.Forms import Form, FormBorderStyle

        form = Form()
        form.FormBorderStyle = getattr(FormBorderStyle, "None")
        form.ClientSize = Size(1280, 860)
        form.CreateControl()
        app_window._native_frame(form)
        user32 = ctypes.WinDLL("user32")
        user32.GetSystemMenu.argtypes = [wintypes.HWND, wintypes.BOOL]
        user32.GetSystemMenu.restype = wintypes.HMENU
        user32.GetMenuState.argtypes = [wintypes.HMENU, wintypes.UINT, wintypes.UINT]
        user32.GetMenuState.restype = wintypes.UINT
        menu = user32.GetSystemMenu(form.Handle.ToInt64(), False)
        sc_minimize = 0xF020
        disabled_or_grayed = 0x0003  # GetMenuState 找不到命令会返回全 1，也会落在这里
        result["可以最小化"] = bool(menu) and not (user32.GetMenuState(menu, sc_minimize, 0) & disabled_or_grayed)
        hwnd, win = wintypes.HWND(form.Handle.ToInt64()), app_window._user32
        form.UpdateStyles()  # WinForms 把样式整体写回去
        style = win.GetWindowLongPtrW(hwnd, app_window.GWL_STYLE)
        result["冲不掉"] = style & app_window.NATIVE_STYLE == app_window.NATIVE_STYLE
        result["可边缘缩放"] = bool(style & app_window.WS_THICKFRAME)
        ex_before = win.GetWindowLongPtrW(hwnd, -20)
        win.SetWindowLongPtrW(hwnd, -20, ex_before)  # 扩展样式原样写一遍：不能跟着加
        result["扩展样式不动"] = win.GetWindowLongPtrW(hwnd, -20) == ex_before
        sp = splash.Splash(form, "dark")
        sp.scale = 1.0  # 不管这台电脑的缩放，按 100% 画
        result["盖上了"] = form.Controls.Count == 1 and form.Controls[0].Equals(sp.box)  # pythonnet 每次包一层新的，不能用 is
        bmp = Bitmap(1280, 860)
        sp.box.Size = Size(1280, 860)
        sp.box.DrawToBitmap(bmp, Rectangle(0, 0, 1280, 860))

        def px(x, y):
            c = bmp.GetPixel(x, y)
            return "#%02X%02X%02X" % (c.R, c.G, c.B)

        at = splash.layout(1280, 860, 1.0, {name: (sp.images[name].Width, sp.images[name].Height)
                                            for name in ("icon", "tagline")})
        bx, by, bw, _ = at["bar"]
        result["px"] = {
            "titlebar": px(600, 10), "border": px(600, at["titlebar"] - 1), "bg": px(100, 400),
            "icon": px(at["icon"][0] + 6, at["icon"][1] + 40), "track": px(bx + bw - 1, by),
            "close": [px(1280 - 23 + d, 17 + d) for d in range(-3, 4)],
        }
        sp._remove_now()
        result["拿掉了"] = form.Controls.Count == 0
        form.Dispose()

    from webview.platforms import winforms  # noqa: F401  加载 pythonnet 和 WinForms（和窗口进程里一样）

    import System.Threading as T

    error = []

    def guarded():
        try:
            run()
        except Exception as e:  # noqa: BLE001
            error.append(repr(e))

    thread = T.Thread(T.ThreadStart(guarded))
    thread.SetApartmentState(T.ApartmentState.STA)
    thread.Start()
    thread.Join()
    if error:
        print("  画的时候出错：", error[0])
        return {"真的用 WinForms 画得出来": False}
    p, c = result["px"], splash.THEMES["dark"]
    return {
        "无边框窗口显示前已有可用的系统最小化命令": result["可以最小化"],
        "WinForms 把样式整体写回去（UpdateStyles）也冲不掉": result["冲不掉"],
        "带 WS_CAPTION 时保留 WS_THICKFRAME 以支持边缘缩放": result["可边缘缩放"],
        "别人改扩展样式时不插手": result["扩展样式不动"],
        "盖在窗口上（拿掉以前是窗口里唯一的控件）": result["盖上了"],
        "标题栏、下边框、底色的颜色对": (p["titlebar"], p["border"], p["bg"]) == (c["titlebar"], c["border"], c["bg"]),
        "中间画了 E 标（竖笔是字的颜色）": p["icon"] == c["text"],
        "画了加载条的底": p["track"] == c["border"],
        "右上角画了关闭的叉": any(v != c["titlebar"] for v in p["close"]),
        "拿掉以后控件也没了": result["拿掉了"],
    }


class FakeSplash:
    def __init__(self):
        self.removed = 0

    def remove(self):
        self.removed += 1


def api_checks():
    api = app_window.WindowApi()
    writes = []
    stored = {"window_theme": "dark"}
    with mock.patch.object(app_window.app_settings, "get", lambda k, d=None: stored.get(k, d)), \
         mock.patch.object(app_window.app_settings, "set_value",
                           lambda k, v: (writes.append((k, v)), stored.__setitem__(k, v))):
        api.remember_theme("dark")  # 没变
        api.remember_theme("blue")  # 认不得
        api.remember_theme(None)
        api.remember_theme("light")
        api.page_shown("light")  # 没有启动画面也不出错
        fake = FakeSplash()
        api._splash = fake
        api.page_shown("system")
        api.page_shown("system")
    # CoreWebView2 就绪时卸载 pywebview 未使用的通配资源回调，避免切页阻塞 UI 线程
    detached = []

    class FakeEvent:
        def __init__(self, name):
            self.name = name

        def __isub__(self, fn):
            detached.append((self.name, fn))
            return self

        def __iadd__(self, fn):
            detached.append(("add:" + self.name, fn))
            return self

    core = SimpleNamespace(
        WebResourceRequested=FakeEvent("req"),
        WebResourceResponseReceived=FakeEvent("resp"),
        ContainsFullScreenElementChanged=FakeEvent("fs"),
        RemoveWebResourceRequestedFilter=lambda uri, ctx: detached.append(("filter", uri)),
    )
    req_cb, resp_cb = object(), object()
    browser = SimpleNamespace(on_web_resource_request=req_cb, on_web_resource_response=resp_cb, webview=SimpleNamespace(CoreWebView2=core))
    api2 = app_window.WindowApi()
    api2._window = SimpleNamespace(native=SimpleNamespace(browser=browser))
    fake_core_mod = SimpleNamespace(CoreWebView2WebResourceContext=SimpleNamespace(All=0))
    with mock.patch.dict("sys.modules", {"Microsoft": SimpleNamespace(), "Microsoft.Web": SimpleNamespace(),
                                         "Microsoft.Web.WebView2": SimpleNamespace(),
                                         "Microsoft.Web.WebView2.Core": fake_core_mod}):
        api2._on_core_ready(SimpleNamespace(CoreWebView2=core), SimpleNamespace(IsSuccess=True))
    return {
        "主题没变、认不得的值：不写 settings.json；变了才写": writes == [("window_theme", "light"), ("window_theme", "system")],
        "网页画好了：拿掉启动画面（调几次都行）": fake.removed == 2,
        "CoreWebView2 就绪后卸载未使用的全资源拦截回调并挂全屏监听": (
            ("req", req_cb) in detached and ("resp", resp_cb) in detached
            and ("filter", "*") in detached and api2._fullscreen_hooked and api2._resource_hooks_detached
        ),
        "base.html：网页画好以后调 page_shown，带上现在选的主题": "api().page_shown(evoTheme())" in BASE
        and "requestAnimationFrame" in BASE,
        "base.html：换主题时告诉窗口": "winApi.remember_theme(choice)" in BASE,
        "app_window.run 用记下的主题定底色、在窗口显示之前盖上启动画面":
        "splash.resolve_theme(app_settings.get(\"window_theme\"))" in Path(app_window.__file__).read_text(encoding="utf-8")
        and "before_show" in Path(app_window.__file__).read_text(encoding="utf-8"),
    }


def focus_checks():
    from webview.event import Event
    from webview.platforms import winforms

    window = mock.Mock()
    window.events.before_show = Event(window, True)
    window.events.shown = Event(window, True)
    window.events.loaded = Event(window, True)
    focus = threading.Event()
    focus.set()  # 窗口还在启动时，托盘已经要求把窗口调到前台
    order = []

    def show(*args, **kwargs):
        order.append("显示窗口")
        window.events.shown.set()

    with mock.patch.object(winforms, "renderer", "edgechromium"), \
         mock.patch.object(app_window.webview, "create_window", return_value=window), \
         mock.patch.object(app_window.webview, "start", side_effect=show), \
         mock.patch.object(app_window.WindowApi, "_bring_to_front"), \
         mock.patch.object(app_window.threading, "Thread") as thread:
        thread.return_value.start.side_effect = lambda: order.append("监听托盘")
        app_window.run("http://127.0.0.1:5000/", focus)

    return {"启动时已有托盘信号，也要等窗口显示后才开始监听": order == ["显示窗口", "监听托盘"]}


def restore_checks():
    api = app_window.WindowApi()
    form = mock.Mock(Visible=True)
    topmost = mock.PropertyMock(return_value=False)
    type(form).TopMost = topmost
    form.Handle.ToInt64.return_value = 42
    api._window = mock.Mock(native=form)

    def open_window(*, minimized, allowed):
        win32 = mock.Mock()
        win32.IsIconic.return_value = minimized
        win32.SetForegroundWindow.return_value = allowed
        with mock.patch.object(api, "_on_ui", side_effect=lambda callback: callback()), \
             mock.patch.object(app_window, "_user32", win32):
            api._bring_to_front()
        return win32

    restored = open_window(minimized=True, allowed=True)
    visible = open_window(minimized=False, allowed=True)
    denied = open_window(minimized=True, allowed=False)
    flash = denied.FlashWindowEx.call_args
    return {
        "最小化时先用 SW_RESTORE 还原原来的状态，再请 Windows 激活窗口":
        restored.mock_calls == [mock.call.IsIconic(42), mock.call.ShowWindow(42, app_window.SW_RESTORE),
                                mock.call.SetForegroundWindow(42)],
        "窗口已显示时只请求激活": visible.mock_calls == [mock.call.IsIconic(42), mock.call.SetForegroundWindow(42)]
        and not form.Show.called and not form.Activate.called,
        "托盘唤回时不临时置顶": not topmost.called,
        "Windows 拒绝激活时停止任务栏闪烁": flash is not None
        and flash.args[0]._obj.hwnd == 42 and flash.args[0]._obj.dwFlags == app_window.FLASHW_STOP,
    }


def maximized_client_checks():
    params = app_window._NcCalcSizeParams()
    params.rgrc[0] = wintypes.RECT(2551, -9, 4179, 2497)
    work = wintypes.RECT(2560, 0, 4160, 2488)
    win32 = mock.Mock()
    win32.IsZoomed.return_value = True

    def get_monitor(rect, _nearest):
        return 7 if (rect._obj.left, rect._obj.right) == (2551, 4179) else 8

    def get_info(monitor, info):
        if monitor != 7:
            return False
        info._obj.rcWork = work
        return True

    win32.MonitorFromRect.side_effect = get_monitor
    win32.GetMonitorInfoW.side_effect = get_info
    with mock.patch.object(app_window, "_user32", win32):
        app_window._frame_proc(42, app_window.WM_NCCALCSIZE, 1, ctypes.addressof(params), 0, 0)
    rect = params.rgrc[0]
    return {"最大化从托盘还原时，客户区使用窗口目标位置所在屏幕的工作区":
            (rect.left, rect.top, rect.right, rect.bottom) == (work.left, work.top, work.right, work.bottom)}


def navigation_recovery_checks():
    api = app_window.WindowApi("http://127.0.0.1:5001/")
    browser = mock.Mock(Source=mock.Mock(Scheme="http", Authority="127.0.0.1:5001"))
    form = mock.Mock(browser=mock.Mock(webview=browser), Visible=True)
    api._window = mock.Mock(native=form)
    disconnected = mock.Mock(IsSuccess=False, WebErrorStatus="Timeout")
    with mock.patch.object(api, "_on_ui", side_effect=lambda callback: callback()), \
         mock.patch.object(app_window, "_user32", mock.Mock(IsIconic=lambda _hwnd: False)):
        api._on_navigation_completed(browser, disconnected)
        api._bring_to_front()
        api._bring_to_front()
        connection_retry = browser.Reload.call_count == 1
        api._on_navigation_completed(browser, disconnected)
        api._on_navigation_starting(browser, None)
        api._bring_to_front()
        pending = browser.Reload.call_count == 1
        browser.Source.Authority = "127.0.0.1:5000"
        api._on_navigation_completed(browser, disconnected)
        api._bring_to_front()
        same_origin = browser.Reload.call_count == 1
    return {
        "本机面板连接超时后从托盘唤回时重新加载一次": connection_retry,
        "正在加载时唤回不重复刷新": pending,
        "不同端口的连接失败不重试": same_origin,
    }


def main():
    print("Evo 窗口的启动画面：网页出来之前不是一块黑")
    checks = {}
    for part in (style_checks, theme_checks, layout_checks, font_checks, draw_checks, api_checks, focus_checks):
        checks.update(part())
    for part in (restore_checks, maximized_client_checks, navigation_recovery_checks):
        checks.update(part())
    return report(checks)


if __name__ == "__main__":
    raise SystemExit(0 if main() is not False else 1)
