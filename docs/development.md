# 从源码运行与维护 · Development

[贡献指南 / Contributing](../CONTRIBUTING.md) · [使用指南](user-guide.md) · [User guide](user-guide.en.md)

## 快速开始 · Quick start

日常开发从 `dev` 创建短期分支。请使用 64 位 Python 3.10 或更新版本，并安装 Tk。开发时选一个空目录作为测试书库。正式发行包已经包含运行环境。

Start a topic branch from `dev`. Use 64-bit Python 3.10 or newer with Tk. Choose a disposable library for development. Release packages include the runtime.

**Windows**　运行根目录的 `Start JMFolio.cmd`。首次运行会创建 `.venv` 并安装依赖。也可以在 PowerShell 中手动安装开发和测试所需的完整依赖。

Run `Start JMFolio.cmd` to create the virtual environment and launch. For a full development environment in PowerShell, use the commands below.

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe folio.py
```

**macOS / Linux**　Linux 的 Tk 可能需要单独安装。On Linux your distribution may package Tk separately.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python folio.py
```

## 代码导览 · Code map

[folio.py](../folio.py) 处理命令行入口。[bootstrap.py](../jmfolio/desktop/bootstrap.py) 初始化 Tk。[app.py](../jmfolio/desktop/app.py) 创建控制器、打开书库、建立界面并在退出时释放资源。导入模块或单独创建 `Application()` 不会启动桌面或打开书库。

The launcher delegates Tk initialization to the bootstrap module. The application owns one set of controllers per window and wires up the library, widgets and shutdown. Importing modules or constructing `Application()` does not launch a UI or open a library.

| 目录 / Directory | 职责与常用入口 / Responsibilities and entry points |
| --- | --- |
| [jmfolio/desktop](../jmfolio/desktop) | 应用交互与流程 / Controllers and lifecycle. [布局 / Layout](../jmfolio/desktop/layout.py), [筛选 / Filters](../jmfolio/desktop/filters.py), [书库 / Catalog](../jmfolio/desktop/catalog.py), [任务队列 / Queue](../jmfolio/desktop/queue.py), [阅读器 / Reader](../jmfolio/desktop/viewer.py) |
| [jmfolio/ui](../jmfolio/ui) | 可复用的 Tk 组件与主题 / Widgets and themes. [工具栏 / Toolbar](../jmfolio/ui/toolbar.py), [单选详情 / Details](../jmfolio/ui/library_panel.py), [任务反馈 / Feedback](../jmfolio/ui/task_feedback.py) |
| [jmfolio/library](../jmfolio/library) | SQLite、文件、回收与 OCR / Catalog storage, files, recovery, OCR and edition matching |
| [jmfolio/jm](../jmfolio/jm) | JM 接口与登录凭证 / JM adapter and login credentials |
| [jmfolio/cloud](../jmfolio/cloud) | R2 对象、版本校验与同步 / R2 storage and verification |
| [jmfolio/updates](../jmfolio/updates) | 应用签名更新和独立 JM 组件 / Signed app updates and optional JM components |
| [tests](../tests) · [tools](../tools) | 回归测试、打包与发布工具 / Tests, packaging and release tools |

例如，修改筛选行为时，从 `layout.build_search` 的按钮绑定找到 `Filters.show_filters`，再看 `CatalogActions.refresh` 如何组合条件。修改菜单样式只需查看 `ui/toolbar.py` 和 `ui/menus.py`。界面文案用 [i18n.py](../jmfolio/i18n.py) 的 `tr()`。版本号和资源位置由 [app_paths.py](../jmfolio/app_paths.py) 管理。

For a filter change, follow the binding in `layout.build_search` to `Filters.show_filters`, then `CatalogActions.refresh` for the matching logic. Menu presentation lives in `ui/toolbar.py` and `ui/menus.py`. Use `tr()` for visible strings. Keep version and resource lookup in `app_paths.py`.

### 数据边界 · Data boundaries

应用只向安装目录、当前书库或用户明确选择的目标写入文件，包括密钥、日志、恢复快照和临时文件。目标不可写时提示用户。迁移时只清理已确认的旧记录。耗时的网络与文件操作在后台执行，Tk 组件只在主线程更新，并通过底栏或任务列表说明进度。

Keep application writes inside the installation, the current library or an explicitly selected destination. This includes keys, logs, recovery snapshots and temporary files. Report unwritable destinations and migrate only identified legacy data. Keep long transfers off the UI thread. Update Tk widgets on the main thread and show progress in the footer or task list.

### 手动连接 JMComic · Manual JMComic connection

启动、切换书库或打开「探索 JMComic」时，保持未连接状态。联调时使用测试书库，在「探索 JMComic」点「连接 JMComic」。连接只检测站点并按设置恢复登录，搜索和榜单等到用户操作后再加载。其他入口用 `JMSession.request` 说明用途并保留待执行操作。R2 和软件更新分别管理连接。自动化测试使用模拟服务和虚构账号。

Keep JMComic disconnected on launch, library switch and entry into Explore. For a manual check in a disposable library, choose **Explore JMComic → Connect to JMComic**. The connection checks site availability and any saved login. Searching or choosing a list loads books. Other entry points use `JMSession.request` to explain the action and resume it after connection. R2 and software updates run separately. Use mocked services and fictional accounts in automated tests.

### 组件和数据交换 · Components and interchange

1.1.0 的 JM 接口版本为 10。内置版本由 `requirements.txt` 指定，旧接口组件不会接管新会话。账号写入必须由用户明确操作，超时不自动重发。切换账号后丢弃旧会话的回调。JM 书页在内存中解码，重试所需的书页保留在当前书库的临时目录。导出漫画只写入书库的 `Exports/`，元数据导入不联网。

JM interface 10 uses the dependency pinned in `requirements.txt`. Components with older interfaces are ignored. Require an explicit user action for account writes, avoid automatic resubmission on timeout and discard callbacks after a session change. JM reader pages stay in memory. Partial retries use the library’s temporary folder. Comic exports stay in `Exports/` inside the library and metadata import runs offline.

## 测试与打包 · Tests and packaging

激活虚拟环境后，在根目录运行。Activate the virtual environment and run from the repository root.

```sh
python -m unittest discover -s tests
```

`python folio.py --self-test <empty-directory>` 会在指定的空目录中创建测试书库，完成导入、CBZ 与元数据往返、模拟 JM 操作面板、OCR、云端模拟、界面与切库检查，输出 `self-test.json`。请勿指向日常书库。Linux 无桌面时可在 `xvfb-run -a` 下运行测试。

The self-test creates a disposable library, exercises local imports, CBZ and metadata round trips, offline JM panels, OCR, mocked cloud operations, views and library switching, and writes `self-test.json`. Give it a new empty directory. On headless Linux use `xvfb-run -a`.

```sh
python -m pip install --only-binary=:all: -c constraints-release.txt -r requirements.txt pyinstaller
python -m PyInstaller --noconfirm JMFolio.spec
```

发行构建与 PR 检查使用 CPython 3.15.3 和 `constraints-release.txt`。日常源码开发只需按上方快速开始安装依赖。

Release builds and PR checks use CPython 3.15.3 with `constraints-release.txt`. For other Python versions, use the quick start above.

打包结果在 `dist/`。更改目录、资源或动态导入后，请对打包的程序再运行一次 `--self-test`。内置组件的模块路径为 `jmfolio.jm.jm_source`，独立组件 ZIP 的入口仍为 `jm_source.py`。

Packages are built in `dist/`. Run `--self-test` on the packaged executable after changing paths, assets or dynamic imports. The built-in source is `jmfolio.jm.jm_source`. Standalone JM component archives retain the `jm_source.py` entry point.

**Linux**　修改打包依赖后，请在构建机和较新的发行版（如 Arch）上分别用空书库运行同一份发行包的自检。Tk 使用系统的 Fontconfig、FreeType 和 Expat。若导入 Tk 时提示缺少 `XML_GetCurrentLineNumber64`，检查 `_internal/` 顶层是否混入了旧版 `libexpat.so.1`。同时确认 Python 的 `pyexpat` 扩展和 Pillow 自带的改名版 FreeType 仍在包内。

After changing Linux dependencies, run the same packaged self-test with a disposable library on the build host and a newer distribution such as Arch. Tk uses the host's Fontconfig, FreeType and Expat. If importing Tk fails with a missing `XML_GetCurrentLineNumber64`, check for an old `libexpat.so.1` at the top of `_internal/`. Keep Python's `pyexpat` extension and Pillow's renamed FreeType in the package.

## 合并与发布 · Merging and releasing

1. [PR checks](../.github/workflows/checks.yml) 在发往 `dev` 或 `main` 的 PR 和 `dev` 推送上运行。稳定检查名为 **Unit tests**。日常 PR 可压缩合并。

   **Unit tests** runs for PRs to either branch and pushes to `dev`. Squashing a short-lived topic branch is fine.
2. 维护者从 `dev` 发 PR 到 `main`，核对版本号和 `docs/releases/X.Y.Z.md`，建议在 [Build packages](../.github/workflows/build.yml) 手动选择 `dev` 试构建。合并长期分支时选 **Create a merge commit**，保留 `dev`。

   Open the release PR from `dev` to `main`. Check the version and notes. Trial builds use **Build packages** on `dev`. Merge with a merge commit and keep `dev`.
3. 仅在确认合并后的稳定提交上创建 `vX.Y.Z` 标签。标签推送会构建四个平台目标、运行自检并创建 Release 草稿。手动构建仅生成试用包。

   Tag the reviewed stable commit. A version tag triggers four builds, self-tests and a draft release. Manual runs produce artifacts only.
4. 发布前核对七个安装与便携文件、双语说明及签名清单。`UPDATE_SIGNING_KEY` 必须匹配应用内置公钥。未配置时仅提供手动下载。不要将私钥写入仓库或 PR。

   Check the seven distribution files, bilingual notes, `update.json` and `update.json.sig` before publishing. The signing secret must match the embedded public key. Without it only manual downloads are available. Never commit the private key.
5. 发布后把 `main` 的合并结果同步回 `dev`。紧急修复也需同步。

   Merge `main` back into `dev` after releases and urgent fixes.

[MIT](../LICENSE) · [OCR 数据声明 / OCR data notice](../tessdata/NOTICE.txt) · [第三方声明生成工具 / Third-party license collection](../tools/collect_licenses.py)

发行包的 `licenses/THIRD-PARTY-NOTICES.txt` 列出第三方软件与许可。On macOS the notices are inside `JMFolio.app/Contents/Resources/licenses/`.
