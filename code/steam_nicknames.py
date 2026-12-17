"""玩家在工具页允许读取后，按 Steam 本机登录列表和注册表标出当前或最近登录的昵称。"""

import re
from pathlib import Path
from typing import NamedTuple

import winreg

from apex_config_files import _refuse_links


MAX_BYTES = 1024 * 1024
TOKEN = re.compile(r'\s+|//[^\r\n]*|[{}]|"(?:\\[^\r\n]|[^"\\\r\n])*"')
LOCATIONS = (
    (winreg.HKEY_CURRENT_USER, "SteamPath", 0),
    (winreg.HKEY_LOCAL_MACHINE, "InstallPath", winreg.KEY_WOW64_32KEY),
    (winreg.HKEY_LOCAL_MACHINE, "InstallPath", winreg.KEY_WOW64_64KEY),
)


class Account(NamedTuple):
    number: str
    name: str
    status: str = ""


def _active_user():
    """ActiveUser 是 32 位账号编号，Steam 退出后可能是 0 或没有这一项。"""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam\ActiveProcess") as key:
            value, kind = winreg.QueryValueEx(key, "ActiveUser")
    except OSError:
        return None
    if kind == winreg.REG_DWORD and isinstance(value, int) and 0 < value <= 0xffffffff:
        return str(value)
    return None


def _accounts(text, active=None):
    depth = 0
    key = None
    accounts = {}
    recent = set()
    account = None
    position = 0
    for match in TOKEN.finditer(text):
        if match.start() != position:
            raise ValueError("无法识别 Steam 昵称文件")
        position = match.end()
        part = match[0]
        if part.isspace() or part.startswith("//"):
            continue
        if part == "{":
            if depth > 1 or key is None or (depth == 0 and key != "users"):
                raise ValueError("无法识别 Steam 昵称文件")
            if depth == 1:
                # loginusers.vdf 用 SteamID64，转成与 ActiveUser、userdata 目录相同的编号。
                number = int(key) - 76561197960265728 if re.fullmatch(r"[0-9]{17}", key) else 0
                account = str(number) if 0 < number <= 0xffffffff else None
            depth += 1
            key = None
        elif part == "}":
            if depth == 0 or key is not None:
                raise ValueError("无法识别 Steam 昵称文件")
            depth -= 1
        elif key is None:
            key = part[1:-1].casefold()
        else:
            if depth != 2:
                raise ValueError("无法识别 Steam 昵称文件")
            if account and key == "personaname":
                name = re.sub(r'\\(["\\])', r'\1', part[1:-1]).strip()
                if name:
                    accounts[account] = name
            elif account and key == "mostrecent" and part == '"1"':
                recent.add(account)
            key = None
    if position != len(text) or depth != 0 or key is not None:
        raise ValueError("无法识别 Steam 昵称文件")
    # MostRecent 在登出后仍可能保留。只有注册表能确认当前账号，多条最近记录则不猜。
    marked, status = active, "current"
    if active not in accounts:
        marked = recent.pop() if len(recent) == 1 else None
        status = "recent"
    return [Account(number, name, status if number == marked else "") for number, name in accounts.items()]


def login_list():
    """查找同一份 Steam 安装的目录和本机账号列表。"""
    for root, value, view in LOCATIONS:
        try:
            with winreg.OpenKey(root, r"Software\Valve\Steam", 0, winreg.KEY_READ | view) as key:
                folder, _ = winreg.QueryValueEx(key, value)
        except OSError:
            continue
        if not isinstance(folder, str) or not folder or not Path(folder).is_absolute():
            continue
        path = Path(folder) / "config" / "loginusers.vdf"
        try:
            # 拒绝符号链接与目录联接 保持报错上抛给工具页明确提示而非悄悄当找不到
            _refuse_links(path)
            with path.open("rb") as file:
                raw = file.read(MAX_BYTES + 1)
        except FileNotFoundError:
            continue
        if len(raw) > MAX_BYTES:
            raise ValueError("Steam 昵称文件太大")
        return Path(folder), _accounts(raw.decode("utf-8-sig"), _active_user())
    return None, []
