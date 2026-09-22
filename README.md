# BJTU 校园网助手

面向北京交通大学校园网的 Windows 桌面工具，提供校园网认证、断线自动重连、账户信息查询和微信充值指引。使用 Python、PyWebView 和本地 HTML/CSS/JavaScript 构建。

本项目是非官方辅助工具，账户状态、用量、账单和充值结果均以学校系统为准。

## 功能

- **网络概览**：查看 Wi-Fi 和外网连接状态，手动认证、刷新状态、查看或清空运行日志。
- **断线自动重连**：支持校园 Wi-Fi 和有线网络；关闭自动重连后仍会检测网络。
- **账户信息**：查询账号状态、套餐、计费周期、已用时长、已用流量和余额。
- **记录查询**：在线设备、上网记录、历史账单、充值明细、办理记录，共五个标签。
- **网费充值**：展示学校自助平台提供的微信充值二维码，由用户在微信中完成充值。
- **本机设置**：保存账号、使用 Windows DPAPI 加密保存密码，通过任务计划程序设置登录 Windows 时自动启动。

账户信息功能仅查询数据，不提供报停、复通、解绑设备或修改密码操作。工具不收集充值金额、不创建订单，也不会代替学校平台发起支付。

## 直接使用 EXE

适用环境：**Windows 10/11 x64**，已安装 **Microsoft Edge WebView2 Runtime**。使用打包好的 EXE 不需要安装 Python。

1. 从本项目的 [Releases](https://github.com/sodium114/BJTUAutoLogin/releases) 下载已发布的 `BJTUAutoLogin.exe`；如果尚无发布文件，可按下文自行打包。
2. 如果下载的是压缩包，先完整解压，再将 EXE 放在当前用户可写的文件夹中。
3. 连接北京交通大学校园 Wi-Fi 或校园有线网络，打开 EXE，填写自己的校园网账号和密码。
4. 点击「保存账号」以便下次读取，点击「立即登录」进行认证；按需开启「断线自动重连」和「开机启动」。
5. 进入「账户信息」读取学校自助平台数据；需要更新时点击「重新读取」。

右上角「−」最小化窗口，程序继续运行；「×」退出程序并停止后台重连。如果已经开启自启，移动 EXE 后应重新关闭、开启「开机启动」，更新任务中的程序路径。

分享给他人时只需提供 EXE，网页、图标和充值二维码已包含在程序中。**不要附带自己的 `config.json` 或 `login.log*`**；对方应在自己的电脑上输入并保存账号。

## 从源码运行

需要 Windows、Python 3.10 或更新版本，以及 WebView2 Runtime。在仓库根目录打开 PowerShell：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe src/main.py
```

安装依赖后也可以双击 `run_gui.bat`。

| 脚本 | 作用 |
| --- | --- |
| `run_gui.bat` | 直接运行当前源码，打开程序界面；不生成或更新 EXE |
| `build.bat` | 检查 Python、安装运行依赖及 PyInstaller，再生成 EXE |

两个脚本都会优先使用 `.venv\Scripts\python.exe`；没有项目虚拟环境时使用系统 `python`。日常使用已打包的 EXE 不依赖这两个脚本。

## 打包

先关闭正在运行的 `dist/BJTUAutoLogin.exe`，再双击 `build.bat`。脚本会安装依赖，首次执行需要可用的网络连接。

也可在已安装运行依赖的环境中手动执行：

```powershell
.\.venv\Scripts\python.exe -m pip install pyinstaller
.\.venv\Scripts\python.exe -m PyInstaller --onefile --windowed --clean --noconfirm --icon=resources/icon.ico --add-data "src/web;web" --add-data "resources/icon.ico;resources" --hidden-import=webview.platforms.winforms --hidden-import=clr --collect-all webview --name BJTUAutoLogin src/main.py
```

输出为 `dist/BJTUAutoLogin.exe`。使用 Windows x64 Python 构建 x64 程序。构建只包含源码、前端资源和图标，不包含本机账号配置或日志。

## 账户信息与记录范围

程序使用当前账号登录 [学校网络自助计费服务平台](https://service.bjtu.edu.cn/)，读取概况和各项记录。各标签的数据范围如下：

| 标签 | 当前读取范围 |
| --- | --- |
| 在线设备 | 学校平台返回的当前在线设备 |
| 上网记录 | `dashboard/getLoginHistory` 返回的记录，即旧界面「近期上网」的数据；没有额外的「近期上网」标签 |
| 历史账单 | 当前年份的第一页，最多 10 条 |
| 充值明细 | 第一页，最多 10 条 |
| 办理记录 | 第一页，最多 10 条 |

目前没有翻页或自选时间范围功能，需要完整记录时请打开学校自助平台。上网记录展示上线时间、注销时间、IP、MAC、使用时长、流量、计费方式和计费金额。

账户概况读取失败时会显示具体原因；本次刷新失败但页面仍有旧数据时，会标记「显示上次数据」。记录接口单独失败时，当前实现会将该表显示为「暂无数据」，因此空表也可能表示接口暂时不可用。

## 配置和隐私

首次运行时使用默认设置；首次保存账号或偏好后创建 `config.json`。

- **EXE 运行**：配置和日志位于 EXE 所在目录。
- **源码运行**：配置和日志位于仓库根目录。
- 程序优先读取上述目录的 `config.json`，其次兼容 `resources/config.json`；两者都不存在时，新配置写入上述目录。若读取了旧的 `resources/config.json`，后续仍会保存到该文件。

通常通过界面保存账号即可。高级设置可参考 [配置示例](resources/config.json.example)，退出程序后再编辑配置。

| 配置项 | 默认值 | 说明 |
| --- | --- | --- |
| `username` | 空字符串 | 校园网账号 |
| `password` | 空字符串 | 仅用于兼容旧版明文配置；建议在界面中输入密码 |
| `password_protected` | 保存密码时生成 | Windows DPAPI 加密后的密码，不要手动编辑 |
| `check_interval` | `60` | 在线或暂停自动重连时的检测间隔，单位秒，范围 10–3600 |
| `retry_interval` | `10` | 断网认证后仍离线时的重试间隔，单位秒，范围 5–3600 |
| `test_url` | `https://www.baidu.com` | 外网检测地址，须使用 HTTPS、证书有效、返回 2xx 且不重定向 |
| `auto_reconnect` | `true` | 断网后是否自动认证 |

保存配置时使用临时文件和原子替换，保存失败不会更新当前设置。旧版明文密码在下一次成功保存后会转为加密存储。加密密码通常只能由原 Windows 用户在原机器环境解密；换电脑或用户后需要重新输入。DPAPI 保护磁盘上的密码，不防止具有当前用户权限的程序读取运行时数据。

校园网认证使用现有的 `http://login.bjtu.edu.cn:801/eportal/portal/login` 接口，账号和密码作为请求参数发送。**本地密码加密不代表认证传输已加密，该 HTTP 接口无法提供传输机密性。** 自助平台查询使用 HTTPS，登录密码按学校页面协议转换为 MD5 摘要后提交。

校园网认证和自助平台查询不继承系统或环境变量中的 HTTP/HTTPS 代理；VPN 的全局路由仍可能影响访问。外网检测使用独立请求，可能受到系统代理影响。

日志保存在 `login.log`，单个文件最多约 512 KiB，保留两个轮转文件；界面显示最近 60 条。程序对认证返回信息和错误信息做账号、密码脱敏，但分享日志或截图前仍应检查其中的个人信息。

## 验证

安装依赖后，在仓库根目录运行离线单元测试：

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

已安装 Node.js 时可检查前端脚本语法；Node.js 仅用于此项开发检查，不是运行程序的依赖：

```powershell
node --check src/web/script.js
node --check src/web/account.js
node --check src/web/recharge.js
```

在具备 WebView2 的 Windows 桌面环境中执行界面测试：

```powershell
.\.venv\Scripts\python.exe tests/smoke_webview.py
```

单元测试覆盖配置校验、DPAPI 加密、网络检测、认证与账户解析、异常脱敏、并发控制和日志。界面测试使用隐藏的真实 WebView2 窗口及虚构 API，检查页面切换、上网记录展示、错误重试、开关回滚和六种窗口尺寸；不会使用你的账号访问学校，也不会修改系统自启。

DPAPI 测试需要可用的 Windows 用户加密环境，部分沙箱可能返回 Windows 错误。真实校园网认证、断线恢复及登录 Windows 后自启需要在实际环境中验证。

## 常见问题

**双击 EXE 后无法正常显示界面**

确认系统为 Windows x64，并已安装 Microsoft Edge WebView2 Runtime。将压缩包完整解压到可写目录后运行，不要直接在压缩软件内启动 EXE。

**网页能打开，工具却显示未联网**

程序通过 `test_url` 检测外网，检测站点不可用、重定向、证书错误或代理异常都会判为离线。可以手动刷新，检查网络或代理；必要时退出程序，将检测地址改为其他满足要求的 HTTPS 页面。

**账户信息读取失败或提示需要验证码**

先确认账号密码已保存、校园网连接正常。按界面提示检查网络、VPN 和系统时间，并在学校自助平台手动登录，确认账号状态或完成验证码。若学校页面结构变化导致解析失败，请在反馈时提供脱敏后的错误提示，不要公开账号、密码、Cookie 或完整登录页面。

**上网记录条数少，或表格显示暂无数据**

程序按「账户信息与记录范围」一节读取记录，不提供完整历史查询。空表可能是没有记录，也可能是对应接口暂时失败；可点击「重新读取」，或到学校平台核对。

**换电脑后提示保存的密码无法解密**

这是 Windows DPAPI 的保护行为。重新输入自己的密码并保存即可；分享软件时不要复制个人配置。

**开机启动设置失败，或移动程序后不再自启**

检查 Windows 任务计划程序及当前用户权限。移动程序后重新设置自启；对应任务名为 `BJTUAutoLogin`。自启触发时机是用户登录 Windows。

**重新打包时提示 EXE 被占用**

关闭已运行的程序后再次打包。`run_gui.bat` 只运行源码，不会更新旧 EXE。

## 项目结构

```text
BJTUAutoLogin/
├── README.md
├── requirements.txt          Python 运行依赖
├── run_gui.bat               从源码启动
├── build.bat                 安装依赖并打包
├── resources/
│   ├── config.json.example   不含个人账号的配置模板
│   └── icon.ico              程序图标
├── src/
│   ├── main.py               窗口、桥接接口、后台检测和自启设置
│   ├── config.py             配置校验、原子保存和密码加密
│   ├── network.py            外网与 Wi-Fi 检测
│   ├── portal.py             校园网认证
│   ├── service.py            学校自助平台只读查询与数据解析
│   ├── logger.py             日志轮转与读取
│   └── web/                  三个页面、脚本、共用样式和充值二维码
└── tests/
    ├── test_core.py          离线单元测试
    └── smoke_webview.py      WebView2 界面回归测试
```

`build/`、`dist/`、虚拟环境、缓存、个人配置和运行日志为本地文件，不应提交到 Git 仓库。
