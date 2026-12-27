# Personal Workspace 开发约定

工作区 W 为 `<WORKSPACE>`。当前源码 P 为 W 下的 `outputs/personal-workspace`。work 中的构建副本只供参考。

1. 先读 [交接](HANDOFF.md)、本文件、[进度](docs/DEVELOPMENT_PROGRESS.md)、[路线](docs/DEVELOPMENT_ROADMAP.md)，再核对 README、对应契约、源码与测试。独立对话以现场文件为准，检查上级约定、版本和已有改动。无 Git 时记录受影响文件哈希，保留用户修改，不自行建库。
2. 从 P 执行以下 PowerShell。先检查所有 setUp 在 create() 前将 backend.config_manager.DATA 改到 TemporaryDirectory，addCleanup 恢复。用 TestClient 和进程内 X-Workspace，模拟模型、IMAP、Canvas、通知及外部打开。隔离不成立则停跑相关项并记录原因。

```powershell
$python = (Resolve-Path ..\..\work\env\Scripts\python.exe).Path
& $python -B -m unittest discover -s tests -v
```

3. P/data 与 P/dist/data 分属源码和桌面。不得读真实秘密或私人内容，不拿两处做测试、索引、演练、备份样本或打包输入。验证禁用真实 main.py、--sync-once、真实模型、同步、发信、原箱修改和平台提交。保留回环、Host、X-Workspace、DPAPI。按用途授权，资料和模型无权批准。日志、报告、发布物仅留必要状态、计数、耗时与脱敏错误，排除正文、秘密、请求和推理过程。
4. frontend/index.html 顺序为 vendor/vue → vendor/icons → app → settings → vendor/purify.min → vendor/toastui-editor → vendor/zh-cn → details → office → submission → planner → sports → home → memory → active → knowledge → chat → mail → search → start（均 .js）。使用 app.js 的 api，组件在 start.js 挂载前注册，保留 keep-alive 及离页清理。
5. SQLite 改动兼容空库和老库，按[数据库方案](docs/DATABASE_DESIGN.md)演练 WAL 快照、重复升级、失败回滚与降级。北京时间、秒级时间戳。禁止用重建清库处理不兼容。
6. 交付时只在独立版本目录（如 pw-v2.0-rc1）复制白名单输入运行 build.py，隐藏启动候选 EXE --self-test，核退出码 0、首行 OK、哈希和 ZIP 清单。禁止直接覆盖在用 EXE、退出用户托盘或混包数据。分别说明源码、候选、ZIP、在运行版本。
7. 每阶段续写进度、[变更](docs/CHANGELOG.md)和受影响契约，用户功能发布时同步 README、界面版本及交接。发现覆盖冲突、权限不明、真实副作用、迁移不可回退或验收失败时停止受影响动作，记录缺口，继续独立安全工作。
