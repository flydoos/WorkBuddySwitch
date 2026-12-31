#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
WorkBuddySwitch  (wb-switch)
=================================================
WorkBuddy 多账号切换工具
能力：
  1. 自动扫描 .workbuddy 下的 auth-* 目录，读取每个目录里的
     workbuddy-desktop.info -> account.uid / uin，作为账号身份。
  2. 切换账号时：
       - 把 auth 软链接指向选中的 auth-<name>
       - 把 workbuddy.db 里所有“含 user_id 列的表”(sessions/spaces/...)
         user_id 统一改写为当前账号 uid  => 项目/会话全账号共用可见
       - 若 config.json 里给该账号配了 codebuddy_api_key，则写入系统环境变量
       - 重启 WorkBuddy
  3. 首次使用 / 没有 auth-* 时，引导用户：
       - 查看操作说明
       - 把“当前 auth”一键备份成新的 auth-<name>（name 仅限英文数字）
  4. 账号身份展示：用 uin + uid 识别（nickname 加密无法解）
  5. 删除备份账号：永久删除 auth-<name> 并同步清理 config.json，
     当前正在使用的账号禁止删除（避免 auth 断链、登录态失效）

配置：config.json 与 exe 同目录，首次运行自动生成。
      用户只需在其中填 codebuddy_api_key（可留空=不执行 setx）。
      路径支持 %userprofile% / ~ 写法。
"""
import os
import re
import sys
import json
import shutil
import sqlite3
import time
import ctypes
import subprocess

APP_NAME = "WorkBuddySwitch"
APP_DIR = os.path.dirname(os.path.abspath(sys.argv[0]))
CONFIG_PATH = os.path.join(APP_DIR, "config.json")
INFO_NAME = "workbuddy-desktop.info"
DB_NAME = "workbuddy.db"


def expand_path(p):
    """展开路径里的 %VAR%（如 %userprofile%）和 ~，便于配置里写通用路径"""
    if not p:
        return p
    try:
        p = os.path.expandvars(p)   # %userprofile% -> 实际路径
    except Exception:
        pass
    try:
        p = os.path.expanduser(p)   # ~ -> 用户目录
    except Exception:
        pass
    return p


WB_HOME = expand_path(r"%userprofile%\.workbuddy")
DEFAULT_WB_EXE = expand_path(
    r"%userprofile%\AppData\Local\Programs\WorkBuddy\WorkBuddy.exe"
)


# ---------------- 编码（Windows 控制台中文） ----------------
def _fix_console():
    try:
        if sys.platform.startswith("win"):
            os.system("chcp 65001 >nul 2>&1")
            try:
                sys.stdout.reconfigure(encoding="utf-8")
                sys.stderr.reconfigure(encoding="utf-8")
            except Exception:
                pass
    except Exception:
        pass


_fix_console()


# ---------------- 配置读写 ----------------
DEFAULT_CONFIG = {
    "workbuddy_home": r"%userprofile%\.workbuddy",
    "workbuddy_exe": r"%userprofile%\AppData\Local\Programs\WorkBuddy\WorkBuddy.exe",
    "db_name": DB_NAME,
    "backup_db_before_write": True,
    "backup_keep": 2,
    "tables_to_rewrite": ["sessions", "spaces"],  # 含 user_id、需统一改写
    "auto_detect_tables": True,  # 自动扫描其它含 user_id 的表一起改
    # true = 项目与任务数据所有账号共用（切号时把 user_id 统一改写为当前账号）
    # false = 只切 auth 登录态，不动数据库，各账号数据各自独立
    "share_project_data": True,
    "_comment_accounts": (
        "accounts 由程序自动扫描 auth-* 生成，无需手改；"
        "你只需给对应账号填 codebuddy_api_key，留空则不设置环境变量"
    ),
    "accounts": {
        # "<auth目录名去掉auth-前缀>": {"codebuddy_api_key": ""}
    },
}


def get_config_value(key, default=None):
    """模块级安全读取配置：任何位置都能调用，不依赖 main() 里的局部变量 cfg"""
    try:
        if os.path.exists(CONFIG_PATH):
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                d = json.load(f)
            if isinstance(d, dict) and key in d:
                return d[key]
    except Exception:
        pass
    return DEFAULT_CONFIG.get(key, default)


def load_or_init_config():
    cfg = None
    if os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                cfg = json.load(f)
        except Exception as e:
            print(f"[警告] config.json 解析失败({e})，将重建")
            cfg = None
    if not cfg:
        cfg = dict(DEFAULT_CONFIG)
        save_config(cfg)
        print(f"[OK] 已生成默认配置: {CONFIG_PATH}")
    for k, v in DEFAULT_CONFIG.items():
        cfg.setdefault(k, v)
    cfg["workbuddy_home"] = expand_path(cfg.get("workbuddy_home"))
    cfg["workbuddy_exe"] = expand_path(cfg.get("workbuddy_exe"))
    return cfg


def save_config(cfg):
    tmp = CONFIG_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    os.replace(tmp, CONFIG_PATH)


# ---------------- 管理员检测 ----------------
def is_admin():
    """判断是否具备管理员权限。
    主用 GetTokenInformation 查 TokenElevation（UAC 下最准确）；
    备用 shell32.IsUserAnAdmin。注意 DLL 名是 shell32，不是 shell。
    UAC 关闭或返回不确定时，保守返回 True，避免误拦合法管理员。
    """
    if os.name != "nt":
        return True
    try:
        import ctypes.wintypes as wt
        adv = ctypes.windll.advapi32
        tok = ctypes.c_void_p()
        if not adv.OpenProcessToken(
            ctypes.windll.kernel32.GetCurrentProcess(),
            0x0008,  # TOKEN_QUERY
            ctypes.byref(tok),
        ):
            raise ctypes.WinError()
        elev = ctypes.c_uint32(0)
        ret = ctypes.c_uint32(0)
        ok = adv.GetTokenInformation(
            tok, 20, ctypes.byref(elev), ctypes.sizeof(elev), ctypes.byref(ret)
        )
        ctypes.windll.kernel32.CloseHandle(tok)
        if ok:
            return elev.value != 0
        raise ctypes.WinError()
    except Exception:
        pass
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        pass
    # 检测不了就不拦，交给后续真实操作报错，避免把合法管理员挡在门外
    return True


def run(cmd, **kw):
    return subprocess.run(cmd, shell=True, **kw)


# ---------------- auth 解析 ----------------
def read_auth_info(auth_dir_path):
    """读取 auth 目录里的 workbuddy-desktop.info，返回 account 信息 dict"""
    info_path = os.path.join(auth_dir_path, INFO_NAME)
    result = {"uid": None, "uin": None, "avatarUrl": None, "raw_ok": False}
    if not os.path.exists(info_path):
        return result
    try:
        with open(info_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        acc = data.get("account", {}) or {}
        result["uid"] = acc.get("uid")
        result["uin"] = acc.get("uin")
        result["avatarUrl"] = acc.get("avatarUrl")
        result["raw_ok"] = True
    except Exception:
        pass
    return result


def scan_auth_accounts(wb_home):
    """
    扫描 wb_home 下所有 auth-* 目录，返回账号列表：
    [{"dir_name":"auth-flydoos","name":"flydoos","uid":..,"uin":..}, ...]
    """
    accounts = []
    if not os.path.isdir(wb_home):
        return accounts
    for entry in sorted(os.listdir(wb_home)):
        full = os.path.join(wb_home, entry)
        if not os.path.isdir(full):
            continue
        if entry.startswith("auth-") and entry != "auth":
            name = entry[len("auth-"):]
            info = read_auth_info(full)
            accounts.append({
                "dir_name": entry,
                "name": name,
                "uid": info["uid"],
                "uin": info["uin"],
                "avatarUrl": info["avatarUrl"],
                "has_uid": bool(info["uid"]),
            })
    return accounts


def _is_junction(p):
    """
    判断 p 是不是目录联接（junction / 软链接目录）。
    关键：Windows 上 junction 的 os.path.islink() 在 Python 3.10 及更早版本会返回 False，
    必须用 GetFileAttributesW 的 FILE_ATTRIBUTE_REPARSE_POINT(0x400) 判断，
    否则会把 junction 误判成真实目录，进而用 rmdir /s /q 连带删掉目标里的真实数据。
    """
    try:
        if os.path.islink(p):
            return True
        attrs = ctypes.windll.kernel32.GetFileAttributesW(str(p))
        # 关键坑：GetFileAttributesW 失败时返回 INVALID_FILE_ATTRIBUTES
        # 在 ctypes 默认 c_int 下是 -1，但某些场景/版本会是 0xFFFFFFFF(4294967295)
        # 路径不存在就走这里。之前只判了 -1，导致“不存在”被误判成“是链接”，
        # 进而走进删除分支、删不掉就报错中断——必须先于一切判断排除掉。
        if attrs in (0xFFFFFFFF, 0xFFFFFFFFFFFFFFFF, -1, 4294967295):
            return False
        if not attrs:                # 返回 0 也算失败
            return False
        return bool(attrs & 0x400)   # FILE_ATTRIBUTE_REPARSE_POINT
    except Exception:
        return False


def _path_exists(p):
    """路径真实存在（含断链、junction），比 os.path.exists 更贴合链接场景"""
    if not p:
        return False
    if os.path.exists(p):
        return True
    return _is_junction(p)


def current_auth_target(wb_home):
    """
    返回 auth 链接当前指向的目标绝对路径；不是链接 / 读不到则返回 ""。
    注意：junction 必须用 _is_junction 判断，os.path.islink 在 Python<=3.10 对 junction 返回 False。
    """
    auth_link = os.path.join(wb_home, "auth")
    try:
        if os.path.islink(auth_link):
            return os.path.normpath(os.path.join(wb_home, os.readlink(auth_link)))
        if _is_junction(auth_link):
            # junction 用 realpath 解析真实目标
            return os.path.normpath(os.path.realpath(auth_link))
    except Exception:
        pass
    return ""


def read_current_auth_uid(wb_home):
    """读取当前 auth 软链接指向目录里的 uid"""
    auth_link = os.path.join(wb_home, "auth")
    target = current_auth_target(wb_home) or auth_link
    return read_auth_info(target).get("uid")


def current_auth_name(wb_home):
    """返回当前 auth 指向的账号名（auth-<name> 去掉前缀）；不是链接则 ''"""
    tgt = current_auth_target(wb_home)
    if not tgt:
        return ""
    # 纯字符串处理，不用 os.path.basename：
    # realpath 在 Windows 可能返回 \\?\D:\... 长路径前缀，basename 偶发异常
    t = tgt.replace("/", "\\").rstrip("\\")
    base = t.split("\\")[-1] if t else ""
    return base[len("auth-"):] if base.startswith("auth-") else base


def _is_real_auth_dir(wb_home):
    """auth 是不是真实目录（不是链接）且里面有内容 —— 首次运行的原始状态"""
    p = os.path.join(wb_home, "auth")
    try:
        if _auth_link_state(p) != "realdir":
            return False
        return bool([e for e in os.listdir(p) if not e.startswith(".")])
    except Exception:
        return False


def current_account_mark(wb_home, accounts):
    """
    判断账号列表里哪一项该打 '*'（正在使用）。
    优先按链接目标目录名比对；链接读不出时退回按 uid 比对。
    返回命中账号的 name，没有命中返回 ''。
    """
    name = current_auth_name(wb_home)
    if name:
        for a in accounts:
            if a.get("name") == name:
                return name
        return name          # 链接指向的目录已不在列表里，仍按名字认
    # 链接读不出（权限/异常）时退回 uid 比对
    uid = read_current_auth_uid(wb_home)
    if uid:
        for a in accounts:
            if a.get("uid") and a["uid"] == uid:
                return a["name"]
    return ""


# ---------------- 进程管理 ----------------
def kill_workbuddy():
    for img in ("WorkBuddy-app.exe", "WorkBuddy.exe"):
        run(f"taskkill /f /im {img}", capture_output=True)
    time.sleep(2)


# ---------------- auth 软链接 ----------------
def _auth_link_state(p):
    """
    探明 auth 路径的真实状态，返回:
      'none'      —— 不存在（含断掉的链接），无需清理，可直接 mklink
      'junction'  —— 目录联接 / 目录软链接，只需 rmdir 摘链
      'filelink'  —— 文件软链接，os.remove
      'realdir'   —— 真实目录（首次运行 / 旧版遗留），才允许递归删
      'realfile'  —— 真实文件，删掉再建
    """
    if not p:
        return "none"
    try:
        if os.path.islink(p):
            return "filelink" if os.path.isfile(p) else "junction"
        if _is_junction(p):
            return "junction"
        if os.path.isdir(p):
            return "realdir"
        if os.path.isfile(p):
            return "realfile"
    except Exception:
        pass
    return "none"


def _remove_auth_link(auth_link, retries=6, delay=1.0):
    """
    安全移除旧的 auth。按类型走不同删法，绝不误删真实数据：
      - junction / 目录软链接：只用 rmdir（不带 /s），只摘链接、不动目标
      - 文件软链接：os.remove
      - 真实目录：rmdir /s /q（仅确认不是链接后才走）
    不存在时直接返回 True（视为无需清理，由调用方继续建链）。
    删除可能遇到短暂占用（杀进程后句柄未立即释放），故带重试。
    """
    state = _auth_link_state(auth_link)
    if state == "none":
        return True                     # 本来就不存在 -> 不用清理，直接继续建

    if state == "junction":
        for i in range(retries):
            r = run(f'rmdir "{auth_link}"', capture_output=True, text=True)
            if not os.path.exists(auth_link) and not _is_junction(auth_link):
                return True
            if i < retries - 1:
                time.sleep(delay)
        print(f"       系统提示: {_zh_err((r.stderr or r.stdout or '').strip())}")
        print("       注意: auth 是链接，程序不会删除目标目录里的真实数据")
        return False

    if state == "filelink":             # 文件软链接
        try:
            os.remove(auth_link)
            return True
        except Exception as e:
            print(f"[警告] 移除文件软链接失败: {e}")
            return False

    if state == "realfile":             # 普通文件占位
        try:
            os.remove(auth_link)
            return True
        except Exception as e:
            print(f"[警告] 删除占用文件失败: {e}")
            return False

    # 只剩 realdir：真实目录（首次运行 / 旧版遗留），才允许递归删除。
    # 但它可能是异常状态下残留的真实数据，删了就没了 —— 必须先确认。
    if state == "realdir":
        try:
            entries = [e for e in os.listdir(auth_link)
                       if not e.startswith(".")]
        except Exception:
            entries = []
        if entries:
            print(f"[警告] auth 是真实目录（不是链接），里面有 {len(entries)} 项内容：")
            for e in entries[:10]:
                print(f"         - {e}")
            print("       删掉它才能建链接，但里面的内容会永久丢失。")
            ok = input("       确认删除这些内容继续? 输 yes 确认, 其它键中止: ").strip().lower()
            if ok != "yes":
                print("       已中止，未做任何改动。")
                print("       建议：先手动把该目录改名备份，再重试切换。")
                return False
        for i in range(retries):
            r = run(f'rmdir /s /q "{auth_link}"', capture_output=True, text=True)
            if not os.path.isdir(auth_link):
                return True
            if i < retries - 1:
                time.sleep(delay)
        print(f"       系统提示: {_zh_err((r.stderr or r.stdout or '').strip())}")
        print("       这是真实目录（不是链接），为避免误删账号数据已停止")
        return False
    return False


def relink_auth(wb_home, auth_dir_name):
    """
    把 auth 指向 auth-<name>。
    统一使用目录联接（mklink /j）：对本机目录的联接，行为与软链接一致，
    且不需要额外特权，是切换 auth 最省事可靠的方式。
    程序已强制管理员运行，这里不再做多级降级。
    返回 True/False。
    """
    auth_link = os.path.join(wb_home, "auth")
    target = os.path.join(wb_home, auth_dir_name)
    if not os.path.isdir(target):
        print(f"[错误] 找不到账号目录: {target}")
        return False

    # 幂等：已经指向目标账号，直接成功，不必删了再建
    cur = current_auth_target(wb_home)
    if cur and os.path.normcase(os.path.normpath(cur)) == os.path.normcase(os.path.normpath(target)):
        print(f"[OK] auth 已指向 {auth_dir_name}，无需重复切换")
        return True

    # 按真实状态决定：不存在 -> 完全跳过清理，直接往下 mklink
    state = _auth_link_state(auth_link)
    if state == "none":
        print("[信息] 未发现旧 auth，直接创建链接")
    else:
        _state_name = {"junction": "目录联接", "filelink": "文件软链接",
                       "realdir": "真实目录", "realfile": "文件"}.get(state, state)
        print(f"[信息] 清理旧 auth（{_state_name}）")
        if not _remove_auth_link(auth_link):
            print("[错误] 无法清理旧的 auth")
            print("       处理建议：")
            print("       1) 完全退出 WorkBuddy（含托盘图标，任务管理器确认无残留进程）")
            print("       2) 确认本程序已“以管理员身份运行”")
            print("       3) 仍失败可手动删除该 auth 链接后重试（不会丢账号数据）")
            return False

    r = run(f'mklink /j "{auth_link}" "{target}"', capture_output=True, text=True)
    if r.returncode == 0:
        print(f"[OK] auth -> {auth_dir_name}（目录联接）")
        return True

    err = (r.stderr or r.stdout or "").strip()
    # 极端并发下可能被别人抢先建好，复查一次再判失败
    cur = current_auth_target(wb_home)
    if cur and os.path.normcase(os.path.normpath(cur)) == os.path.normcase(os.path.normpath(target)):
        print(f"[OK] auth -> {auth_dir_name}（目录联接）")
        return True
    print("[错误] 创建目录联接失败")
    print(f"       系统提示: {_zh_err(err)}")
    print("[处理建议]")
    print("   1) 确认已“以管理员身份运行”本程序")
    print("   2) 确认 WorkBuddy 已完全退出、auth 目录未被占用")
    return False


def _zh_err(err):
    """把常见 mklink 英文报错翻译成中文提示"""
    e = (err or "").lower()
    if "sufficient privilege" in e or "privilege" in e:
        return "权限不足：创建软链接需要管理员权限"
    if "cannot create a file when that file already exists" in e:
        return "目标已存在：旧的 auth 未能清除"
    if "syntax" in e:
        return "命令语法错误"
    return err or "未知错误"


# ---------------- 名称校验 ----------------
def valid_name(name):
    """auth-<name> 的 name 仅允许英文/数字/下划线/短横，不允许中文"""
    return bool(re.fullmatch(r"[A-Za-z0-9_-]+", name or ""))


# ---------------- 备份当前 auth 为新账号 ----------------
def sync_accounts_config(cfg, verbose=False):
    """
    把磁盘上实际存在的 auth-* 同步进 cfg["accounts"]，并立即落盘。

    以前只在 main() 启动时同步一次，导致“新建账号后 config.json 里没有对应条目”，
    必须按 r 刷新或重启程序才出现。现在改成：任何会改变账号集合的动作之后都调用，
    保证 config.json 与实际目录始终一致。

    返回 (added, removed)：本次新增 / 清理掉的名称列表（调用方可据此提示）。
    已存在的条目只做补齐、绝不覆盖用户手填的 codebuddy_api_key。
    """
    wb_home = cfg.get("workbuddy_home")
    accs_cfg = cfg.setdefault("accounts", {})
    if not isinstance(accs_cfg, dict):
        accs_cfg = {}
        cfg["accounts"] = accs_cfg

    found = scan_auth_accounts(wb_home) if wb_home else []
    names = [a["name"] for a in found]

    added, removed = [], []
    # 新增：磁盘有、配置没有
    for n in names:
        if n not in accs_cfg:
            accs_cfg[n] = {"codebuddy_api_key": ""}
            added.append(n)
    # 清理：配置有、磁盘已无对应目录（用户手动删了 auth-*）
    for n in list(accs_cfg.keys()):
        if n not in names and isinstance(accs_cfg.get(n), dict):
            accs_cfg.pop(n, None)
            removed.append(n)

    if added or removed:
        save_config(cfg)
        if verbose:
            if added:
                print(f"[OK] 已同步账号配置，新增 {len(added)} 项: {', '.join(added)}")
            if removed:
                print(f"[信息] 已清理失效账号配置 {len(removed)} 项: {', '.join(removed)}")
            print(f"      配置文件: {CONFIG_PATH}")
    return added, removed


def backup_current_auth(wb_home, new_name, cfg=None):
    if not valid_name(new_name):
        print("[错误] 名称非法：只能用英文/数字/下划线/短横，不能含中文或空格")
        return False
    src = os.path.join(wb_home, "auth")
    dst = os.path.join(wb_home, f"auth-{new_name}")
    if os.path.exists(dst):
        print(f"[错误] auth-{new_name} 已存在")
        return False
    if not os.path.isdir(src):
        print("[错误] 当前 auth 不是有效目录，无法备份")
        return False
    try:
        shutil.copytree(src, dst)
        print(f"[OK] 已备份当前账号 -> auth-{new_name}")
        print("     提示：请用目标账号重新登录一次，使该目录写入正确的 uid")
    except Exception as e:
        print(f"[错误] 备份失败: {e}")
        return False
    # 建好目录立刻同步进 config.json，不必等按 r / 重启
    if cfg is not None:
        sync_accounts_config(cfg, verbose=True)
        print(f"     下一步：可在 config.json 的 accounts.{new_name} 里填 codebuddy_api_key")
    return True


# ---------------- 删除备份账号 ----------------
def _default_delete_confirm(name, target):
    """默认二次确认：必须原样输入账号名才继续，比 yes 更防手滑"""
    try:
        s = input(f"  确认删除请输入账号名 [{name}]（其它任意输入取消）: ").strip()
    except Exception:
        return False
    return s == name


def delete_backup_account(wb_home, name, cfg=None, confirm_cb=None):
    """
    永久删除一个备份账号目录 auth-<name>，并同步清理 config.json 里的 accounts.<name>。

    返回 (ok, reason)：ok=False 时 reason 是可直接打印给用户看的中止原因。

    安全边界（对应本文件里 _is_junction / _auth_link_state 的既有教训）：
      1. 名称必须 valid_name()，且拼出的路径必须正好是 wb_home\\auth-<name>（防目录穿越）
      2. 拒绝删除当前 auth 正在使用的账号：删了会让 auth 变成断链、登录态当场失效
      3. 只有 realdir 才允许递归删；目录自身是 junction/链接时绝不递归删目标真实数据
      4. rmdir 带重试，删完复查目录确实消失才算成功；失败绝不改 config.json
      5. 不结束 WorkBuddy 进程（删的是非当前账号，其目录不会被占用）；
         仅当删除因占用失败时提示用户手动退出后重试
    confirm_cb(name, target) -> bool 可注入，便于自动化测试绕过 input()。
    """
    if not valid_name(name):
        return False, "名称非法：只能用英文/数字/下划线/短横，不能含中文或空格"

    expect = os.path.normcase(os.path.normpath(os.path.join(wb_home, f"auth-{name}")))
    target = os.path.join(wb_home, f"auth-{name}")
    if os.path.normcase(os.path.normpath(target)) != expect:
        return False, "路径校验失败，拒绝删除"
    if not _path_exists(target):
        return False, f"账号目录不存在: {target}"

    # 当前账号保护：菜单打 '*' 用的口径(current_account_mark) + 链接目标路径双重判断
    found = scan_auth_accounts(wb_home)
    cur_name = current_account_mark(wb_home, found)
    cur_tgt = current_auth_target(wb_home)
    is_current = (cur_name == name) or (
        bool(cur_tgt) and os.path.normcase(os.path.normpath(cur_tgt)) == expect
    )
    if is_current:
        if len(found) <= 1:
            return False, ("这是唯一且正在使用的账号，禁止删除（删除后需重新登录）。"
                           "如确需清空，请先在 WorkBuddy 里退出登录并手动处理目录。")
        return False, ("该账号是当前正在使用的账号，禁止删除：删掉会让 auth 链接断开、登录态失效。"
                       "请先切换到其它账号，再回来删除。")

    info = read_auth_info(target)
    state = _auth_link_state(target)
    # 只有真实目录才允许递归删除，绝不顺着链接删到别处的真实数据（确认前就拦截）
    if state != "realdir":
        _state_name = {"junction": "目录联接", "filelink": "文件软链接",
                       "realfile": "文件"}.get(state, state)
        return False, (f"auth-{name} 不是真实目录（{_state_name}），"
                       "为防止误删链接目标里的真实数据已拒绝删除；请手动检查该目录后再处理")

    print(f"\n-- 删除备份账号: {name} --")
    print(f"  目录: {target}")
    print(f"  uin : {info.get('uin') or '-'}")
    print(f"  uid : {info.get('uid') or '无uid(未登录)'}")
    try:
        items = [e for e in os.listdir(target) if not e.startswith(".")]
        print(f"  内容: {len(items)} 项")
    except Exception:
        pass
    print("  [警告] 此操作永久删除该目录，不可恢复！")

    cb = confirm_cb or _default_delete_confirm
    if not cb(name, target):
        return False, "已取消，未做任何改动"

    ok, last_err = False, ""
    retries, delay = 6, 1.0
    for i in range(retries):
        r = run(f'rmdir /s /q "{target}"', capture_output=True, text=True)
        if not _path_exists(target) and not os.path.isdir(target):
            ok = True
            break
        last_err = (r.stderr or r.stdout or "").strip()
        if i < retries - 1:
            time.sleep(delay)
    if not ok:
        return False, (f"删除失败（目录可能被占用）。系统提示: {_zh_err(last_err)}"
                       "\n       建议：完全退出 WorkBuddy（含托盘）和相关安全软件后重试；"
                       "config.json 未做任何改动")

    print(f"[OK] 已永久删除账号目录: auth-{name}")
    # 目录已删，立刻同步配置（会清掉 accounts.<name> 及其 codebuddy_api_key）
    if cfg is not None:
        _, removed = sync_accounts_config(cfg, verbose=False)
        accs = cfg.get("accounts")
        if isinstance(accs, dict) and name in accs:   # 兜底：极端情况下强制清残留
            accs.pop(name, None)
            save_config(cfg)
            removed.append(name)
        if name in removed:
            print(f"[OK] 已同步清理 config.json 中的 accounts.{name}")
    return True, "删除成功"


def do_delete_account(wb_home, cfg, accounts):
    """菜单 d) 交互层：选账号 -> 二次确认 -> 删除。返回是否删除成功"""
    if not accounts:
        print("\n[信息] 当前没有可删除的备份账号")
        return False
    print("\n-- 删除备份账号 --")
    print("输入要删除的账号【编号】或【账号名】，直接回车取消")
    try:
        sel = input("请选择: ").strip()
    except Exception:
        return False
    if not sel:
        print("已取消")
        return False
    name = ""
    if sel.isdigit():
        n = int(sel)
        if 1 <= n <= len(accounts):
            name = accounts[n - 1]["name"]
        else:
            print("[错误] 编号超出范围")
            return False
    else:
        name = sel
    ok, reason = delete_backup_account(wb_home, name, cfg=cfg)
    if not ok:
        print(f"[中止] {reason}")
    return ok


# ---------------- DB: 找含 user_id 的表 ----------------
def detect_user_id_tables(db_path):
    """返回所有含 user_id 列的表名"""
    tables = []
    try:
        conn = sqlite3.connect(db_path)
        cur = conn.cursor()
        cur.execute("SELECT name FROM sqlite_master WHERE type='table'")
        all_tables = [r[0] for r in cur.fetchall()]
        for t in all_tables:
            try:
                cur.execute(f"PRAGMA table_info('{t}')")
                cols = [c[1].lower() for c in cur.fetchall()]
                if "user_id" in cols:
                    tables.append(t)
            except Exception:
                continue
        conn.close()
    except Exception as e:
        print(f"[警告] 扫描表失败: {e}")
    return tables


def make_backup(db_path, keep=2):
    """带时间戳的备份，不覆盖历史；自动清理超出 keep 份的旧备份"""
    import glob
    import datetime
    folder = os.path.dirname(db_path)
    base = os.path.basename(db_path)
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    bak = os.path.join(folder, f"{base}.{stamp}.bak")
    shutil.copy2(db_path, bak)
    # WAL/SHM 一起备份，保证还原后一致
    for ext in ("-wal", "-shm"):
        if os.path.exists(db_path + ext):
            try:
                shutil.copy2(db_path + ext, bak + ext)
            except Exception:
                pass
    # 清理旧备份，保留最近 keep 份（按文件时间倒序，避免按名字排序误删新备份）
    try:
        if keep < 1:
            keep = 1
        pat = os.path.join(folder, f"{base}.*.bak")
        olds = [p for p in glob.glob(pat) if os.path.isfile(p)]
        olds.sort(key=lambda p: os.path.getmtime(p), reverse=True)
        for f in olds[keep:]:
            try:
                os.remove(f)
                for ext in ("-wal", "-shm"):
                    p = f + ext
                    if os.path.exists(p):
                        os.remove(p)
            except Exception:
                pass
    except Exception:
        pass
    return bak


def restore_backup(db_path, bak_path=None):
    """从指定备份还原；不指定则从最新的备份还原"""
    import glob
    folder = os.path.dirname(db_path)
    base = os.path.basename(db_path)
    if not bak_path:
        olds = sorted(glob.glob(os.path.join(folder, f"{base}.*.bak")))
        if not olds:
            print("[错误] 没有找到任何备份")
            return False
        bak_path = olds[-1]
    if not os.path.exists(bak_path):
        print(f"[错误] 备份不存在: {bak_path}")
        return False
    kill_workbuddy()
    try:
        shutil.copy2(bak_path, db_path)
        for ext in ("-wal", "-shm"):
            dst = db_path + ext
            src = bak_path + ext
            if os.path.exists(dst):
                try:
                    os.remove(dst)
                except Exception:
                    pass
            if os.path.exists(src):
                shutil.copy2(src, dst)
        print(f"[OK] 已从备份还原: {os.path.basename(bak_path)}")
        return True
    except Exception as e:
        print(f"[错误] 还原失败: {e}")
        return False


def rewrite_user_id(db_path, new_uid, tables, backup=True, wal_checkpoint=True):
    """把指定表里的 user_id 全部改写为 new_uid"""
    if not os.path.exists(db_path):
        print(f"[错误] 找不到数据库: {db_path}")
        return False
    if not new_uid:
        print("[错误] 目标 uid 为空，拒绝改写（避免脏数据）")
        return False
    if backup:
        try:
            keep = int(get_config_value("backup_keep", 2))
            bak = make_backup(db_path, keep)
            print(f"[OK] 已备份数据库 -> {os.path.basename(bak)}（保留最近 {keep} 份）")
        except Exception as e:
            print(f"[警告] 备份失败(继续): {e}")
    try:
        conn = sqlite3.connect(db_path)
        cur = conn.cursor()
        if wal_checkpoint:
            try:
                cur.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            except Exception:
                pass
        for t in tables:
            try:
                cur.execute(f"UPDATE '{t}' SET user_id = ?", (new_uid,))
                print(f"   - {t}: 改写 {cur.rowcount} 行")
            except Exception as e:
                print(f"   ! {t}: 跳过({e})")
        conn.commit()
        try:
            cur.execute("SELECT COUNT(DISTINCT user_id) FROM sessions")
            distinct = cur.fetchone()[0]
        except Exception:
            distinct = "?"
        conn.close()
        print(f"[OK] user_id 统一为 {new_uid}（sessions distinct={distinct}）")
        return True
    except Exception as e:
        print(f"[错误] 改写失败: {e}")
        return False


# ---------------- 环境变量 ----------------
def set_api_key(key):
    if not key:
        print("[跳过] 未配置 codebuddy_api_key")
        return
    if is_admin():
        r = run(f'setx /M CODEBUDDY_API_KEY "{key}"', capture_output=True, text=True)
    else:
        print("[警告] 非管理员，改为用户级 setx（若 CodeBuddy 需要系统级请用管理员运行）")
        r = run(f'setx CODEBUDDY_API_KEY "{key}"', capture_output=True, text=True)
    if r.returncode == 0:
        print("[OK] CODEBUDDY_API_KEY 已写入")
    else:
        print(f"[警告] setx 失败: {r.stderr}")
    os.environ["CODEBUDDY_API_KEY"] = key


# ---------------- 启动 ----------------
def start_workbuddy(exe):
    if not os.path.exists(exe):
        print(f"[错误] 找不到 WorkBuddy: {exe}")
        return
    subprocess.Popen(f'"{exe}"', shell=True)
    print("[OK] WorkBuddy 已启动")


# ---------------- 交互界面 ----------------
def clear():
    os.system("cls")


def acct_label(a):
    uid = a.get("uid") or "无uid(请先登录)"
    uin = a.get("uin") or "-"
    return f"{a['name']:<16} uin={uin:<14} uid={uid}"


def pause(msg="\n按回车继续..."):
    """统一暂停，避免菜单/帮助一闪而过"""
    try:
        input(msg)
    except Exception:
        pass


def menu(cfg):
    wb_home = cfg["workbuddy_home"]
    accounts = scan_auth_accounts(wb_home)
    current_uid = read_current_auth_uid(wb_home)

    while True:
        clear()
        print("=" * 60)
        print(f"            {APP_NAME}  多账号切换")
        print("=" * 60)
        # 注意：不能用 os.path.islink + os.readlink 判断。
        # mklink /j 建的目录联接在 Python<=3.10 下 islink() 返回 False，
        # 会一直走到 '(默认/未知)' 分支 —— 这就是“明明切了号却总显示未知”的原因。
        cur_name = current_auth_name(wb_home)
        st = _auth_link_state(os.path.join(wb_home, "auth"))
        if cur_name:
            shown = cur_name
        elif st == "none":
            shown = "(未链接·当前为真实目录)" if _is_real_auth_dir(wb_home) else "(无·尚未切换)"
        else:
            shown = "(链接目标异常)"
        print(f" 当前 auth -> {shown}")
        print(f" 当前 uid  -> {current_uid or '未知'}")
        mode = "开启（项目/任务数据所有账号共用）" if cfg.get("share_project_data", True) \
            else "关闭（仅切 auth，各账号数据独立）"
        print(f" 数据共享 -> {mode}")
        print("-" * 60)

        if not accounts:
            print("  [尚未发现任何 auth-* 账号目录]")
            print("  1) 查看“如何添加账号”操作说明")
            print("  2) 把【当前 auth】备份为新账号 auth-<名称>")
            print("  s) %s" % share_mode_label(cfg))
            print("  0) 退出")
            print("=" * 60)
            sel = input("请选择: ").strip().lower()
            if sel == "1":
                clear()
                show_help()          # 修复：显示帮助后暂停，不再一闪而过
                pause()
            elif sel == "2":
                do_backup_current(wb_home, cfg)
                sync_accounts_config(cfg, verbose=True)
                accounts = scan_auth_accounts(wb_home)
                current_uid = read_current_auth_uid(wb_home)
                pause()
            elif sel == "s":
                toggle_share_data(cfg)
            elif sel == "0":
                return
            else:
                print("无效选择")
                pause()
            continue

        print("  账号列表：")
        idx_map = []
        i = 0
        cur_name = current_account_mark(wb_home, accounts)
        for a in accounts:
            i += 1
            mark = " *" if a.get("name") == cur_name else "  "
            print(f" {mark}{i}) {acct_label(a)}")
            idx_map.append(a)
        print("-" * 60)
        print("  s) %s" % share_mode_label(cfg))
        print("  b) 把【当前 auth】备份为新账号 auth-<名称>")
        print("  d) 删除备份账号（永久删除，不可恢复）")
        print("  h) 操作说明")
        print("  r) 重新扫描")
        print("  0) 退出")
        print("=" * 60)
        sel = input("请选择: ").strip().lower()

        if sel == "0":
            return
        if sel == "h":
            clear(); show_help(); pause()
        elif sel == "s":
            toggle_share_data(cfg)
        elif sel == "r":
            sync_accounts_config(cfg, verbose=True)
            accounts = scan_auth_accounts(wb_home); current_uid = read_current_auth_uid(wb_home)
            print(f"[OK] 已刷新，共 {len(accounts)} 个账号")
        elif sel == "b":
            do_backup_current(wb_home, cfg)
            # 重新扫描 + 同步配置，新账号立刻出现在列表与 config.json
            sync_accounts_config(cfg, verbose=True)
            accounts = scan_auth_accounts(wb_home); current_uid = read_current_auth_uid(wb_home)
            pause()
        elif sel == "d":
            do_delete_account(wb_home, cfg, accounts)
            # 与 b 分支一致：同步配置、刷新列表，菜单编号立刻连续、无残留
            sync_accounts_config(cfg, verbose=True)
            accounts = scan_auth_accounts(wb_home); current_uid = read_current_auth_uid(wb_home)
            pause()
        else:
            try:
                n = int(sel)
                if 1 <= n <= len(idx_map):
                    do_switch(cfg, idx_map[n - 1])
                    current_uid = read_current_auth_uid(wb_home)
                    pause("\n按回车返回菜单...")
            except ValueError:
                pass


def share_mode_label(cfg):
    """菜单里显示的开关文案"""
    on = cfg.get("share_project_data", True)
    return ("数据共享: 开 (当前=项目/任务所有账号共用)" if on
            else "数据共享: 关 (当前=仅切 auth，各账号数据独立)")


def toggle_share_data(cfg):
    """切换 share_project_data 开关并持久化到 config.json"""
    cur = cfg.get("share_project_data", True)
    cfg["share_project_data"] = not cur
    try:
        save_config(cfg)
        print("\n[OK] 数据共享已%s" % ("关闭" if cur else "开启"))
    except Exception as e:
        print("\n[错误] 写入 config.json 失败: %s" % e)
        cfg["share_project_data"] = cur
        pause()
        return
    if cfg["share_project_data"]:
        print("  切号时会把 sessions/spaces 等表的 user_id 统一改写为当前账号")
        print("  => 所有账号看到同一份项目与任务")
    else:
        print("  切号时只换 auth 登录态，不改动数据库")
        print("  => 各账号的项目与任务各自独立")
    pause()
def do_backup_current(wb_home, cfg=None):
    print("\n-- 把当前 auth 备份为新账号 --")
    print("名称只能用：英文 / 数字 / 下划线 / 短横（不可中文、空格）")
    name = input("新账号名称(即 auth-<名称>): ").strip()
    if not name:
        print("已取消")
        return
    if backup_current_auth(wb_home, name, cfg=cfg):
        print("     下一步：用目标账号在 WorkBuddy 登录一次，让该目录写入正确 uid")


def do_switch(cfg, acc):
    wb_home = cfg["workbuddy_home"]
    db_path = os.path.join(wb_home, cfg.get("db_name", DB_NAME))
    print(f"\n>>> 切换到: {acc['name']}  (uid={acc.get('uid')})")

    if not acc.get("uid"):
        print("[警告] 该账号目录读不到 uid（workbuddy-desktop.info 缺失/未登录）")
        print("       仍会切 auth，但不会改写 user_id。请先用该账号登录一次。")

    kill_workbuddy()
    if not relink_auth(wb_home, acc["dir_name"]):
        pause("按回车返回...")
        return

    if not cfg.get("share_project_data", True):
        print("[模式] 数据共享已关闭 -> 仅切换 auth，不改写数据库")
    if acc.get("uid"):
        tables = list(cfg.get("tables_to_rewrite", []))
        if cfg.get("auto_detect_tables", True):
            found = detect_user_id_tables(db_path)
            for t in found:
                if t not in tables:
                    tables.append(t)
            if found:
                print(f"[信息] 含 user_id 的表: {tables}")
        rewrite_user_id(db_path, acc["uid"], tables,
                        backup=cfg.get("backup_db_before_write", True))
    else:
        print("[跳过] 未改写 user_id")

    key = ""
    accs_cfg = cfg.get("accounts", {}) or {}
    if isinstance(accs_cfg, dict):
        key = (accs_cfg.get(acc["name"], {}) or {}).get("codebuddy_api_key", "") or ""
    set_api_key(key)

    start_workbuddy(cfg.get("workbuddy_exe", DEFAULT_WB_EXE))
    print("\n完成 ✔")


def show_help():
    print(r"""
=============== 操作说明 ===============
【原理】
 本工具只切“登录态(auth)”，并把数据库里所有含 user_id 的
 表(sessions/spaces...)的 user_id 统一改成当前账号 uid，
 从而实现“一份数据、所有账号都能看到同样的项目/会话”。

【账号从哪来】
 程序自动扫描  %userprofile%\.workbuddy\auth-*  目录，
 读取每个目录里 workbuddy-desktop.info 的 account.uid/uin。
 => 你无需手动填 user_id、auth_dir。

【如何新增一个账号】
 方式A(推荐)：
   1) 先用你想加的那个账号，在 WorkBuddy 里正常登录一次
      （会在 auth 里写入该账号的 uid）
   2) 回到本工具选 “b) 备份当前 auth 为新账号”，
      给它起个英文名(如 alice)，生成 auth-alice
   注：直接复制别的账号目录 uid 会是旧的，需登录后才会更新。
 方式B：
   手动在 .workbuddy 下建 auth-<英文名> 目录并放入登录信息。

【名称规则】
 auth-<名称> 的名称只能用 英文/数字/下划线/短横，不能中文/空格。

【如何删除一个账号】
 菜单按 d，输入账号编号或账号名，再原样输入一次账号名确认，
 程序会永久删除 %userprofile%\.workbuddy\auth-<名称> 目录，
 并自动清理 config.json 里 accounts.<名称>（含 codebuddy_api_key）。
 注意：
   - 删除不可恢复，确认前会列出目录路径、uin/uid 和目录内项目数
   - 当前正在使用的账号（列表里带 * 的）禁止删除，请先切换到别的账号
   - 仅剩一个账号时同样禁止删除（删掉就得重新登录）
   - 账号目录若不是真实目录（是链接）会拒绝删除，避免误删链接目标数据

【数据共享开关】
 菜单按 s 切换，默认开启：
   开 = 项目与任务数据所有账号共用（改写 user_id）
   关 = 只切 auth 登录态，各账号数据各自独立

【菜单其它项】
 r = 重新扫描 auth-* 目录并同步 config.json（手动增删目录后按一下）
 h = 显示本说明

【API Key】
 这个 API Key 是供 CodeBuddy 使用的（环境变量 CODEBUDDY_API_KEY）。
 打开 config.json，在 accounts 里给对应账号填：
   "账号名": {"codebuddy_api_key": "ck_xxxx"}
 留空则切换时不执行 setx（不影响其它功能），填了则切换时自动写入。

【路径写法】
 config.json 里的路径支持 %userprofile% 和 ~ 写法，例如：
   "workbuddy_home": "%userprofile%\\.workbuddy"
========================================
""")


# ---------------- 入口 ----------------
def require_admin():
    """非管理员直接终止：创建/删除目录软链接、结束与重启 WorkBuddy 进程都必须管理员"""
    if is_admin():
        return True
    clear()
    print("=" * 50)
    print("  [错误] 未以管理员身份运行，程序终止")
    print("=" * 50)
    print()
    print("  本程序必须“以管理员身份运行”，原因：")
    print("    1. 创建/删除目录软链接（mklink）需要管理员权限")
    print("    2. 结束与重启 WorkBuddy 进程需要管理员权限")
    print("    3. 写入系统级环境变量（配了 API Key 时）需要管理员权限")
    print()
    print("  操作方法：")
    print("    1. 关闭本窗口")
    print("    2. 右键 WorkBuddySwitch.exe")
    print("    3. 选择“以管理员身份运行”")
    print()
    print("  也可右键 exe -> 属性 -> 兼容性 ->")
    print("  勾选“以管理员身份运行此程序”，以后双击即生效")
    print("=" * 50)
    pause()
    return False


def main():
    if len(sys.argv) > 1 and sys.argv[1] in ("--check-admin", "/check-admin"):
        print("管理员检测自检")
        print("  is_admin() =", is_admin())
        print("  当前用户名 =", os.environ.get("USERNAME", "?"))
        print("  说明: True=已提权可继续; False=会被拦截, 请右键管理员运行")
        return
    if not require_admin():
        raise SystemExit(1)
    cfg = load_or_init_config()
    wb_home = cfg["workbuddy_home"]
    # 启动时同步一次：补齐新增的 auth-*，并清掉已删除目录留下的失效条目
    sync_accounts_config(cfg)
    try:
        menu(cfg)
    except KeyboardInterrupt:
        print("\n已退出")


if __name__ == "__main__":
    main()


