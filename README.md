<p align="center"><img src="assets/JMFolio-128.png" width="128" height="128" alt="JMFolio 图标"></p>
<h1 align="center">JMFolio</h1>
<p align="center">究极无敌本本管理器！！！</p>

<p align="center">
  <a href="https://github.com/expldfsh/JM-Folio/releases"><img alt="最新公开版本" src="https://img.shields.io/github/v/release/expldfsh/JM-Folio?label=release"></a>
  <a href="https://github.com/expldfsh/JM-Folio/actions/workflows/build.yml"><img alt="打包状态" src="https://github.com/expldfsh/JM-Folio/actions/workflows/build.yml/badge.svg"></a>
  <a href="https://github.com/expldfsh/JM-Folio/stargazers"><img alt="GitHub Stars" src="https://img.shields.io/github/stars/expldfsh/JM-Folio"></a>
  <a href="LICENSE"><img alt="MIT 许可证" src="https://img.shields.io/badge/license-MIT-blue"></a>
</p>

<a id="english"></a>
<p align="center"><a href="https://github.com/expldfsh/JM-Folio/releases"><b>下载 JMFolio</b></a> · <a href="#start">第一次使用</a> · <a href="#examples">功能演示</a> · <a href="docs/user-guide.md">使用指南</a> · <a href="CONTRIBUTING.md">参与贡献</a> · <a href="README.en.md">English</a></p>

**JMFolio 是一款开源桌面漫画阅读器，支持 Windows、macOS 和 Linux。**

只需把已有的 ZIP 或 CBZ 导入本地书库，用标签和封面找到想看的漫画。内置阅读器支持单页翻看和连续滚动，同一部作品的不同版本可以分别保存进度。

本地阅读无需账号。想使用在线功能时，请打开「探索 JMComic」，手动点击 **「连接 JMComic」**。启动软件、切换书库或只打开探索页都不会自动访问 JMComic。

![JMFolio 的「我的书库」，左侧按封面展示六本作品，右侧是《加班后的她》的详情](docs/media/library-zh.png)

## JMFolio 能做什么？

| 功能 | 用法 |
| --- | --- |
| [阅读漫画](docs/user-guide.md#read) | 从上次读到的那一页继续，支持跳页、换章、缩放和全屏。 |
| [整理书库](#library) | 按标签、存储位置和阅读状态筛选，用 Excel 备份书单。 |
| [导入截图](#listing) | 在本机识别详情页上的 JM 号、标题和作者。 |
| [私人云书库](#cloud) | 连接自己的 Cloudflare R2，在多台电脑上读取同一批漫画。 |
| [在线功能](#examples) | 手动连接 JMComic 后，可搜索、在线阅读或下载。登录后还可管理[我的收藏](#favorites)、追更和回复评论。 |

<a id="start"></a>

## 下载与安装

在[发布页](https://github.com/expldfsh/JM-Folio/releases)找到适合你系统的文件，按下表核对文件名结尾即可。无需另装 Python。

| Windows 10+（x64） | macOS 15+（Apple 芯片） | macOS 15+（Intel） | Linux x64（glibc 2.39+） |
| --- | --- | --- | --- |
| `windows-x64-setup.exe` | `macos-arm64.dmg` | `macos-x86_64.dmg` | `linux-x64.tar.gz` |

首次打开 JMFolio，先选一个书库文件夹。下载的 ZIP、阅读进度和你选择记住的登录信息都会保存在这里。

- **有本地 ZIP 或 CBZ**　把文件拖进窗口，或点「导入 → 导入文件…」（Intel Mac 请用菜单）。在预览里勾选文件，点「导入所选」，然后到「我的书库」双击作品。
- **需要在线功能**　打开「探索 JMComic」→「连接 JMComic」。标签栏右侧显示「JM 已连接」后，输入 JM 号或关键词，按回车搜索。

[各平台安装方法](docs/user-guide.md#install) · [试读《加班后的她》（示例 ZIP，6 页日文）](docs/examples/JM9900000101.zip) · [1.1.0 改动说明](docs/releases/1.1.0.md)

示例 ZIP 可直接离线阅读。示例作品、署名、账号和 JM 号均为虚构，封面和内页由 AI 生成。

<a id="library"></a>

## 整理本地书库

- **找回上次读的那本。** 在「视图与排序」里按最近阅读排序。双击本地作品即可续读，有多个版本时先选版本。
- **用方向键翻页。** 按 ↑ 或 ← 翻到上一页，按 ↓ 或 → 翻到下一页。单页和连续滚动模式都能用。
- **只看符合条件的作品。** 比如想找一本现在就能读的中文漫画，在大图标视图打开「筛选」，选中「中文」标签，再把「状态」设为「可阅读」。已屏蔽的标签会显示在搜索框下方。
- **随机选一本。** 在「我的书库」点「随机选一本」，就能从当前结果中挑一本查看详情。再点一次可换一本，想读时再打开阅读器。[了解随机范围](docs/user-guide.md#random)
- **导出漫画。** 选中作品后，点「书库 → 导出漫画…」，把原始 ZIP、带章节的 CBZ 或单独的书目信息保存到书库的 `Exports/`。[导入与导出](docs/user-guide.md#exchange)
- **核对作品更新。** 手动连接 JMComic 后，「书库工具 → 从 JM 更新全库作品…」会核对作品资料和匹配的 ZIP。即使某些作品因筛选或屏蔽而没有显示，也会一并检查。新版 ZIP 可能替换现有文件，开始前请核对检查范围。

[标签、版本和文件管理](docs/user-guide.md#organize) · [检查 JMFolio 软件更新](docs/user-guide.md#help)

## 用 Excel 备份和迁移书单

换电脑时，先用「书库 → 导出到 Excel…」保存书单，再把表格导入新书库。打开「多选」，勾选想读的漫画，点「下载所选缺失作品」。从 JMComic 下载前需要手动连接。下图中选了三本，书库里已经有一本，所以只有两本进入下载队列。

![Excel 导入预览、选中三本时的缺失数量，以及任务列表中的两个下载结果](docs/media/excel-zh.gif)

Excel 可以恢复书目和封面缩略图。要保留自己的汉化版 ZIP、备注和阅读进度，请[备份整个书库](docs/user-guide.md#files)。

[下载示例书单](docs/examples/field-notes.xlsx) · [导出、换机和批量下载](docs/user-guide.md#excel)

<a id="listing"></a>

## 从详情页截图导入书目

选一张能看清 **JM 号、标题和作者** 的 JMComic 详情页截图，复制后点「导入 → 识别剪贴板截图」。JMFolio 会在本机识别图中的文字，按 JM 号新建书目或补全已有资料。识别出页面布局时，还能从截图里裁出封面。

![左侧是 JMComic 作品详情页示例，右侧是识别出的标题 After Hours、作者 Mori 和封面](docs/media/ocr-zh.png)

[下载示例详情页截图](docs/examples/listing.png) · [识别和核对书目资料](docs/user-guide.md#screenshot)

<a id="cloud"></a>

## 搭建私人云书库（可选）

想在几台电脑上读同一批漫画，可以连接自己的 Cloudflare R2 存储桶，按需在线阅读或把 ZIP 保存到本地。每台电脑各自保存备注和阅读进度。只用本地书库时，选好文件夹就够了。[从建桶到连接](docs/user-guide.md#r2)

点「在线阅读」优先使用 R2 副本。没有配置 R2 或云端确认没有副本时，已连接 JMComic 的用户可以直接阅读。尚未连接时，点「连接并在线阅读」确认后继续。

<a id="examples"></a>

## 按需连接 JMComic

每次启动或切换书库后，先在「探索 JMComic」点击「连接 JMComic」，阅读提示后选择是否继续。确认后，软件会检查站点和已保存的登录状态。输入搜索词并按回车，或点选榜单后，才会载入作品。

默认自动选择服务线路。想看各条线路的响应时间、指定优先线路或排查图片加载问题，点击右上角的 JM 状态，打开[线路设置](docs/user-guide.md#routes)。打开设置不会自动连接。

从书库发起在线阅读、下载、查看评论或核对更新时，如果尚未连接，软件会说明本次操作需要访问 JMComic。确认后继续原操作，取消就不会访问 JMComic。

标签栏右侧始终显示 JM 连接状态。连接后，即使回到「我的书库」，也可以点状态旁的「断开 JMComic 连接」。断开会保留登录设置。软件更新和 R2 云书库有各自的连接设置。[连接与断开说明](docs/user-guide.md#online)

**选中搜索结果后，可以在右侧选择以下操作。**

- **在线阅读**　先翻几页。读到一半想留下整本，可以在阅读器里点「下载到本地书库」。
- **添加到书库**　只保存书目和封面。以后在「我的书库」找到这本，随时可以在线读或下载。
- **下载并添加**　把整本下载到本地，离线也能读。下载时可以继续逛，点底部的进度区域查看任务。

![连接后在「探索 JMComic」按 JM 号找到作品，打开在线阅读器并翻到第 2 页](docs/media/online-zh.gif)

在线演示使用模拟数据，部分画面来自旧版，省略了手动连接步骤。

可以按分类、年月和排序筛选关键词结果，也可以浏览每周精选、连载和热门标签。预览封面和从 JM 在线阅读的书页只保存在内存中。[阅读和翻页](docs/user-guide.md#read) · [文件存放位置](docs/user-guide.md#files)

<a id="favorites"></a>

## JM 账号与我的收藏

连接后，点右上角「登录 JM 账号…」，在「我的收藏」切换或管理收藏夹。选中在线作品后，点「JM 收藏与互动…」可收藏、移动、取消收藏、点赞或追更。这些操作会更新 JM 账号，书库里的文件不受影响。

<a href="docs/user-guide.md#account"><img src="docs/media/favorites-zh.png" width="430" alt="示例账号的「我的收藏」，列表里有三本作品"></a>

点「JM 账号」可以查看等级、经验、金币和本月签到日历。在「我的 JM 活动」中可查看观看历史、追更和收藏标签。[登录、签到和账号保存设置](docs/user-guide.md#account)

## 参与 JMFolio 的开发

欢迎[反馈问题或提出建议](https://github.com/expldfsh/JM-Folio/issues/new/choose)，也欢迎改进翻译、文档、测试和代码。日常开发请从 **dev** 创建分支，并向 **dev** 提交 PR。**main** 保留稳定版本。

[贡献指南](CONTRIBUTING.md) · [运行、测试与项目结构](docs/development.md) · [适合新贡献者的问题](https://github.com/expldfsh/JM-Folio/labels/good%20first%20issue)

## 开源致谢

JM 搜索、账号和书页读取使用 [JMComic-Crawler-Python](https://github.com/hect0x7/JMComic-Crawler-Python)。本机文字识别使用 [Tesseract](https://github.com/tesseract-ocr/tesseract)、[tesserocr](https://github.com/sirfz/tesserocr) 和 [tessdata_fast](https://github.com/tesseract-ocr/tessdata_fast) 的识别数据。

Excel 读写使用 [openpyxl](https://openpyxl.readthedocs.io/)，图像处理使用 [Pillow](https://python-pillow.org/)，文件拖放使用 [TkinterDnD2](https://github.com/Eliav2/tkinterdnd2) 和 [TkDnD](https://github.com/petasis/tkdnd)，R2 连接使用 [Boto3](https://github.com/boto/boto3)。

发行包的 `licenses/THIRD-PARTY-NOTICES.txt` 列有完整的第三方许可声明。[OCR 数据声明](tessdata/NOTICE.txt) · [从源码运行](docs/development.md)

<a id="license"></a>

## 许可证

本项目以技术研究与交流为目的，采用 [MIT License](LICENSE) 开源。

软件按现状提供，不附带任何明示或暗示的担保。完整许可及免责条款请参阅 [LICENSE](LICENSE) 文件。
