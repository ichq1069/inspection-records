# 项目规则（AGENTS.md）

本文件是本仓库的开发约定。后续所有改动（含 AI 助手）按此执行；与 README 冲突时以更严格者为准。

## 1. 项目与仓库定位

- 仓库：https://github.com/ichq1069/inspection-records （公开，默认分支 `main`）
- 本地开发副本：`D:\AI\xiaofang\资料录入`（主程序源码在 `src/`）
- 需求与设计文档：`docs/队员填报工具_设计方案_v0.1.md`
- **后续所有本项目的开发**（主程序 v2.2.0+、队员端 Web、APK 壳、流水线）都提交到本仓库，**默认使用本仓库的 GitHub Actions 作为 CI / 构建流水线**，不另建仓库、不在本机安装 JDK / Android SDK。
- 公开仓库，**禁止提交**：`data/`（真实记录、数据库、附件）、`dist/`、`_py38/`、`*.exe`、`src/_build/`、`__pycache__`、含真实记录/单位的样例 JSON（见 `.gitignore`），以及任何密钥、令牌、keystore 密码、个人或单位真实数据。

## 2. 硬性兼容约束

- 主程序：Python 3.8.10（64 位）+ Tkinter + SQLite，**Windows 7 SP1 x64 及以上**；只用标准库，不新增第三方依赖。现有依赖固定为 `pyinstaller==5.13.2`、`openpyxl==3.1.5`、`pillow==9.5.0`（`src/requirements.txt`）。
- 版本号唯一来源：`src/db.py` 的 `APP_VERSION`。升版本时在 README 顶部补一节变更说明；`src/build.py` 会自动把 README 标题里的版本号同步为 `APP_VERSION`。
- 队员端 Web（`src/fill_web/`）：纯静态、零外网请求、无构建步骤；按 **ES2017** 语法写（不用 `?.`、`??` 等），兼容旧 Android WebView；业务数据存 IndexedDB（按队员分库）。
- 数据库：`data/inspection.db`（SQLite）。新增表只用 `CREATE TABLE IF NOT EXISTS`，并在 `db.init_db()` 中做幂等迁移。
- 不把任何密码恢复方式、密钥写进 README / docs。

## 3. 构建、自检与流水线（默认 GitHub Actions）

- 默认流水线：`.github/workflows/build-exe.yml`。push 到 `main` 或手动 `workflow_dispatch` 触发：`windows-2022` + Python 3.8.10 → 安装 `src/requirements.txt` → `python -m compileall -q src` → 自检 `python src/main.py --selftest selftest_ci.json` → `python src/build.py` → 上传 artifact（保留 30 天）。构建约 1–3 分钟。
- APK 壳完成后新增 `.github/workflows/build-apk.yml`（`ubuntu-latest` + JDK 17 + Android SDK + Gradle，上传 APK artifact），Android 构建默认走流水线。
- 本地自检（会读写本机 `data/`，脚本自带清理）：`_py38\python.exe src\main.py --selftest selftest.json`，结果需 `"ok": true`。
- 本地打包 exe：`_py38\python.exe src\build.py`（要求 Python 3.8）。
- 每次改动：新增或修改功能必须在 `src/selftest.py` 补对应自检项（含测试数据清理），且不破坏已有自检；推送后确认 Actions 运行成功。
- 推送：`git push origin main`（`origin` 已配置）。认证走本机 web-ops 中的 GitHub 账号 `ichq1069` 令牌（运行时注入，不写入 `.git/config` 或远程地址，不输出令牌）。
- 产物下载：对应 Actions run 的 Artifacts；需要长期留存时再挂 GitHub Release。

## 4. 功能与安全约定（来自设计方案）

- 主程序 v2.2.0「队员填报」：复用现有表单设计、SQLite、附件、单位库、待确认入库、改动日志、Excel 导出；同步 API 挂在现有局域网服务下（`/api/fill/v1/*`，Bearer 令牌）并托管 `/fill/` 静态页（`src/fill_web/`），沿用 8765 端口与「局域网访问」开关。
- 表单发布生成不可变快照 + `version`；逐版本快照存 `fill_form_versions`；旧版本草稿按提交携带的 `form_version` 校验入库，不因表单更新、撤回或删字段拒收。
- 记录幂等键 `record_uid`（UUID v4，客户端生成）；收件表 `fill_submissions`；附件/图片沿用 `db.add_attachment`（1600px 压缩、目录命名规则）；入库沿用现有记录保存路径并写改动日志（动作 `fill_sync` / `fill_pending`）。
- 已发布过的模板不允许删除（只能撤回）；未发布过的模板保持原有删除 / 归档行为。
- 局域网明文 HTTP 仅限队站内网；配对码只存 hash、失败限速复用 `LanServer`（5 次失败锁 5 分钟）；设备令牌只存 sha256、可撤销。队员只能拉取已发布表单 / 单位库、只能向已发布过的表单上传。
- 字段新增填报属性：`default_from`（`member` / `today`）、`min_count`、`max_count`、`max_mb`；只对发布给队员的表单生效。

## 5. 提交信息与目录

- 提交信息用 `feat:` / `fix:` / `docs:` / `chore:` / `test:` 前缀，一行说清；一次提交聚焦一件事。
- 需求、设计、计划放 `docs/`；主程序源码 `src/`；队员端静态资源 `src/fill_web/`；Android 壳后续放 `android/`。
