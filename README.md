<p align="center">
	<a><img width="100px" src="https://cdn.jsdelivr.net/gh/flydoos/WorkBuddySwitch/Images/Logo.png"/></a>
</p>
<p align="center">
	<a href="https://github.com/flydoos/WorkBuddySwitch/issues"><img alt="GitHub issues" src="https://img.shields.io/github/issues/flydoos/WorkBuddySwitch?style=flat-square"></a>
	<a href="https://www.microsoft.com/zh-cn/download/details.aspx?id=17718"><img src="https://img.shields.io/badge/platform-windows-lightgrey.svg?style=flat-square"/></a>
	<a href="https://github.com/flydoos/WorkBuddySwitch/stargazers"><img alt="GitHub stars" src="https://img.shields.io/github/stars/flydoos/WorkBuddySwitch?style=flat-square"></a>
	<a href="https://github.com/flydoos/WorkBuddySwitch/tags"><img alt="GitHub tag (latest by date)" src="https://img.shields.io/github/v/tag/flydoos/WorkBuddySwitch?style=flat-square"></a>
	<a href="https://github.com/flydoos/WorkBuddySwitch/releases"><img src="https://img.shields.io/github/downloads/flydoos/WorkBuddySwitch/total.svg?style=flat-square"/></a>
</p>
<p align="center">
	<img src="https://cdn.jsdelivr.net/gh/flydoos/WorkBuddySwitch/Images/ClickStar.png"/>
</p>

<br>

# 👀 WorkBuddySwitch

WorkBuddySwitch 是一款 WorkBuddy 辅助工具，它可以实现 WorkBuddy 多账号一键登录切换，也可以实现多账号本地项目任务数据共享（方便电脑版/手机版WorkBuddy继续执行相同任务）。WorkBuddy 桌面版本身没有多账号能力。本工具通过切换 `auth` 登录态目录，配合改写数据库里的 `user_id`，让你在一台机器上**在多个 WorkBuddy 账号之间一键切换**，并且默认让**项目与任务数据在所有账号之间共用**。

- 免重复登录：切号只换 `auth` 目录指向，秒级完成
- 数据不割裂：默认把会话/项目的 `user_id` 统一成当前账号，切谁都能看到同一份数据
- 可选独立：一个开关就能退回"只切登录态、各账号数据各自独立"

> 本程序是 WorkBuddy 原版桌面客户端的辅助工具，一切操作都是基于 WorkBuddy 客户端处理，并非中转站或者账号聚合类软件！市面上不少反向代理做账号池的方案，但存在较高封号风险，WorkBuddySwitch 的做法是合规，而且安全的，适合所有人。

## 🖥️ 主要功能

- **一键切换账号**：自动扫描 `.workbuddy\auth-*` 目录，列出可选账号，选完自动重启 WorkBuddy
- **数据共享开关**（默认开）：开 = 项目/任务数据所有账号共用；关 = 只切 `auth`，各账号数据独立。菜单按 `s` 随时切换并持久化
- **新增账号**：内置"备份当前 auth 为新账号"，配合 WorkBuddy 正常登录即可扩充账号
- **删除账号**：菜单按 `d` 永久删除不再需要的 `auth-<名>`，自动清理 `config.json` 里对应配置；当前正在使用的账号禁止删除
- **API Key 切换**：切号时可自动写入对应账号的 `CODEBUDDY_API_KEY` 环境变量
- **数据库自动备份**：改写 `workbuddy.db` 前自动备份，保留最近 2 份，可手动还原

## 🗓️ 适用环境

| 项目 | 说明 |
|---|---|
| 操作系统 | Windows 10 / 11（x64） |
| 运行权限 | **必须以管理员身份运行**（创建目录联接、结束/重启进程、写系统环境变量都需要） |
| Python | 3.8+（仅源码运行或自行构建时需要；直接用 exe 不需要） |
| WorkBuddy | 已安装并至少登录过一次的 WorkBuddy 桌面版 |

## 🔗 下载与构建

两种用法任选：

- **直接运行（推荐）**：取 `WorkBuddySwitch.exe`，右键"以管理员身份运行"即可，无需 Python 环境
- **自行构建（源码）**：安装 Python 3.8+ 与 PyInstaller，双击 `build.bat`，产物在 `dist\WorkBuddySwitch.exe`

> 构建脚本会清理旧缓存、校验 `app.ico`，用 `--onefile` 打成单文件 exe。

## 🔨 使用方法

1. **确保已用管理员身份**：右键 `WorkBuddySwitch.exe` → 以管理员身份运行
   （也可右键 exe → 属性 → 兼容性 → 勾选"以管理员身份运行此程序"，以后双击即自动提权）
2. 程序列出扫描到的账号，输入编号回车 → 自动结束 WorkBuddy、切换 `auth`、按需改写 `user_id`、再重启 WorkBuddy
3. 想切换数据共享策略，按 `s` 开/关即可

> 程序启动会先检测提权状态，非管理员会直接提示并退出，不做任何操作。

## 📷 菜单说明

主菜单（示例，账号名来自你本机的 `auth-*` 目录）：

```
============================================
  WorkBuddy 多账号切换工具
  数据共享 -> 开启（所有账号共用项目/任务数据）
============================================
  1) alice            (uid: 10086...)
  2) bob              (uid: 10087...)
  -------------------------------------------
  b) 备份当前 auth 为新账号
  d) 删除备份账号（永久删除，不可恢复）
  s) 关闭数据共享（当前：开启）
  r) 重新扫描
  h) 操作说明
  0) 退出
============================================
```

- 输入 `1` / `2` 等编号：切换到该账号（带 `*` 的是当前正在使用的账号）
- `b`：把当前登录态另存为一个新账号（取名只能用英文/数字/下划线/短横）
- `d`：删除备份账号。输入编号或账号名后，需再原样输入一次账号名确认；会列出目录路径、`uin`/`uid` 与目录内项目数，删除后自动清理 `config.json` 中该账号的 `codebuddy_api_key`
- `s`：开/关数据共享，立即生效并写入 `config.json`
- `r`：重新扫描 `auth-*` 目录并同步 `config.json`（手动增删目录后按一下）
- `h`：查看原理、账号来源、新增/删除账号方式等详细说明

## ⚙️ 配置说明

首次运行会在程序目录生成 `config.json`（可参照 `config.example.json`）：

| 字段 | 默认 | 说明 |
|---|---|---|
| `share_project_data` | `true` | 数据共享开关。true=所有账号共用项目/任务（改写 user_id）；false=只切 auth，各账号数据独立。菜单按 `s` 切换 |
| `workbuddy_home` | `%userprofile%\.workbuddy` | WorkBuddy 数据目录 |
| `workbuddy_exe` | `%userprofile%\AppData\Local\Programs\WorkBuddy\WorkBuddy.exe` | WorkBuddy 主程序路径 |
| `db_name` | `workbuddy.db` | 数据库文件名 |
| `backup_db_before_write` | `true` | 改写数据库前是否备份 |
| `backup_keep` | `2` | 备份保留份数（按修改时间保留最近 N 份） |
| `tables_to_rewrite` | `["sessions","spaces"]` | 需要改写 user_id 的表 |
| `auto_detect_tables` | `true` | 自动发现其它含 user_id 的表并一并改写 |
| `accounts.<名>.codebuddy_api_key` | `""` | 该账号的 API Key，切号时写入 `CODEBUDDY_API_KEY`；留空则不设置 |

> `accounts` 由程序自动扫描 `auth-*` 生成，无需手改，你只需给对应账号填 `codebuddy_api_key`。

## 🔧 技术说明

- **账号身份来源**：读取每个 `auth-*` 目录里 `workbuddy-desktop.info` 的 `account.uid` / `uin`，作为该账号唯一标识；无需手填 user_id
- **切换原理**：把 `.workbuddy\auth` 重定向到目标 `auth-<名>` 目录（目录联接 `mklink /j`），实现登录态切换；随后按需把数据库里含 `user_id` 的表统一改成当前 uid
- **为什么用目录联接（Junction）**：对"本机目录"的联接，行为与目录软链接一致，且不需要额外特权，是切换 auth 最省事可靠的方式；程序已强制管理员运行，故不做多级降级
- **改写范围**：默认改 `sessions` / `spaces`，`auto_detect_tables` 打开时会自动找出其它含 `user_id` 列的表一并改写，保证数据视图一致
- **WAL 处理**：改写前执行 `PRAGMA wal_checkpoint(TRUNCATE)`，避免 WAL 中未落盘数据造成不一致
- **备份机制**：改写前把 `workbuddy.db`（连同 `-wal` / `-shm`）备份为带时间戳的 `.bak`，按修改时间保留最近 `backup_keep`（默认 2）份；需要时把 `.bak` 改回 `workbuddy.db` 手动还原
- **删除账号**：只删 `%userprofile%\.workbuddy\auth-<名>` 真实目录，并同步清理 `config.json` 的 `accounts.<名>`；删除前按链接目标与账号名双重判断，当前账号一律拒绝，且目录若为链接（非真实目录）会拒绝删除，避免误删链接目标数据
- **环境变量**：配置了 `codebuddy_api_key` 时，切号会 `setx` 写入 `CODEBUDDY_API_KEY`（系统级，需管理员）
- **零第三方依赖**：主程序仅用 Python 标准库；仅构建 exe 时需要 PyInstaller

## ❓ 常见问题

**Q：提示"未以管理员身份运行"就退出了？**
A：本程序必须管理员运行（建目录联接、结束/重启进程、写系统环境变量都要权限）。右键 exe → 以管理员身份运行；或在 属性→兼容性 勾选"以管理员身份运行此程序"。

**Q：切换后 WorkBuddy 里数据不全 / 还是旧账号的数据？**
A：确认"数据共享"是开启状态（菜单顶部一行显示当前状态）。开启时才会改写 `user_id` 让数据共用；关闭时各账号数据本就独立。切换后程序会重启 WorkBuddy，若仍异常可退出 WorkBuddy 后重试。

**Q：提示 auth 目录被占用 / 无法清理旧 auth？**
A：WorkBuddy 没完全退出。请彻底退出（含托盘）后重试；程序管理员运行时会自动结束进程，一般不会出现。

**Q：想让每个账号各看各的数据？**
A：菜单按 `s` 关闭数据共享，此后只切登录态、不动数据库。

**Q：改错了想把数据库改回去？**
A：把 `workbuddy.db.<时间戳>.bak`（连同 `.bak-wal` / `.bak-shm`）改回 `workbuddy.db` 即可；改写前会自动备份，默认保留最近 2 份。

**Q：怎么删除一个备份账号？**
A：菜单按 `d`，输入账号编号或账号名，再原样输入一次账号名确认，即永久删除 `%userprofile%\.workbuddy\auth-<名>` 并同步清理 `config.json`。删除不可恢复，确认前会显示目录路径、`uin`/`uid` 和目录内项目数。

**Q：为什么某个账号不让删？**
A：当前正在使用的账号（列表里带 `*`）禁止删除，否则 `auth` 会变成断链、登录态当场失效；仅剩一个账号时同样禁止。先切换到别的账号再删即可。若目录被占用导致删除失败，彻底退出 WorkBuddy（含托盘）后重试。

**Q：怎么新增一个账号？**
A：先用目标账号在 WorkBuddy 正常登录一次，再回本工具按 `b` 备份当前 auth 为新账号；详见菜单 `h`。

## ❤联系我

QQ群：223541319 （催更请进群）

博客：https://www.cnblogs.com/flydoos

官网：https://www.wuleba.com （我的软件博客，大家去支持下）

对 "WorkBuddySwitch" 有任何使用上或者技术上的疑问，欢迎随时联系作者。

## 🧧投喂

![Screenshot](https://cdn.jsdelivr.net/gh/flydoos/WinASAR/Images/Donate.png)

## ⚖️免责声明

本程序是作者闲暇之余，为方便自己使用而开发的一个小工具。使用本程序产生的一切后果，需要用户自行承担，作者不承担任何责任！如果对其他人/公司造成不好的影响，请到QQ群联系作者，我会马上删除，谢谢。
