<p align="center"><img src="assets/JMFolio-128.png" width="128" height="128" alt="JMFolio 图标"></p>
<h1 align="center">JMFolio</h1>
<p align="center">记得车牌号，就能找到。</p>

<p align="center">
  <a href="https://github.com/expldfsh/JM-Folio/releases"><img alt="最新公开版本" src="https://img.shields.io/github/v/release/expldfsh/JM-Folio?label=release"></a>
  <a href="https://github.com/expldfsh/JM-Folio/actions/workflows/build.yml"><img alt="打包状态" src="https://github.com/expldfsh/JM-Folio/actions/workflows/build.yml/badge.svg"></a>
  <a href="https://github.com/expldfsh/JM-Folio/stargazers"><img alt="GitHub Stars" src="https://img.shields.io/github/stars/expldfsh/JM-Folio"></a>
  <a href="LICENSE"><img alt="MIT 许可证" src="https://img.shields.io/badge/license-MIT-blue"></a>
</p>

<a id="english"></a>
<p align="center"><a href="https://github.com/expldfsh/JM-Folio/releases"><b>下载 JMFolio</b></a> · <a href="#start">第一次使用</a> · <a href="#examples">功能演示</a> · <a href="docs/user-guide.md">使用指南</a> · <a href="CONTRIBUTING.md">参与贡献</a> · <a href="README.en.md">English</a></p>

**JMFolio 是一款面向 JMComic（禁漫天堂）用户的第三方本子阅读器和书库管理工具。**

在电脑上输入车牌号（JM 号），找到想看的本子，点「在线阅读」就能开读。也可以先把书目和封面存进书库，等需要离线看时再下载整本。

登录 JM 账号就能浏览收藏夹。电脑里已有的 ZIP 也可以直接导入书库。同一本的原版和汉化版可以放在一起，各自保存阅读进度。

![JMFolio 的「我的书库」，左侧按封面展示六本作品，右侧是《加班后的她》的详情](docs/media/library-zh.png)

## JMFolio 能做什么？

| 功能 | 用法 |
| --- | --- |
| [搜本](#examples) | 用车牌号直达作品，或按关键词搜索 JMComic，逛逛新上架和排行榜。 |
| [在线阅读](docs/user-guide.md#read) | 单页翻看或连续滚动，跳页、换章，也能查看评论和回复。 |
| [下载到本地](docs/user-guide.md#online) | 边读边下载，批量补齐缺少的 ZIP，在底栏查看进度、重试失败的任务。 |
| [JM 账号](#favorites) | 浏览收藏夹、查看账号等级和金币、每日签到。 |
| [导入详情页截图](#listing) | 在本机识别 JMComic 作品详情页上的车牌号、标题和作者。 |
| [整理书库](#library) | 按标签、存储位置和状态组合筛选，屏蔽不想看的标签，导出 Excel 书单。 |
| [私人云书库](#cloud) | 可选接入自己的 Cloudflare R2，在多台电脑上读取同一批本子。 |

<a id="start"></a>

## 下载与安装

在[发布页](https://github.com/expldfsh/JM-Folio/releases)找到适合你系统的文件，按下表核对文件名结尾即可。无需另装 Python。

| Windows 10+（x64） | macOS 15+（Apple 芯片） | macOS 15+（Intel） | Linux x64（glibc 2.39+） |
| --- | --- | --- | --- |
| `windows-x64-setup.exe` | `macos-arm64.dmg` | `macos-x86_64.dmg` | `linux-x64.tar.gz` |

首次打开 JMFolio，先选一个书库文件夹。下载的 ZIP、阅读进度和你选择记住的登录信息都会保存在这里。

- **有车牌号**　到「探索 JMComic」搜索，选中作品就能在线阅读。
- **有本地 ZIP**　把 ZIP 拖进窗口，或点「导入 → 导入文件…」（Intel Mac 请用菜单）。在预览里勾选文件，点「导入所选」，然后到「我的书库」双击作品。

[各平台安装方法](docs/user-guide.md#install) · [试读《加班后的她》（示例 ZIP，6 页日文）](docs/examples/JM9900000101.zip) · [1.0.3 改动说明](docs/releases/1.0.3.md)

<a id="examples"></a>

## 搜索 JMComic，直接在线阅读

打开「探索 JMComic」，输入车牌号或关键词，按回车搜索。选中一本后，右侧有三个常用操作。

- **在线阅读**　先翻几页。读到一半想留下整本，可以在阅读器里点「下载到书库」。
- **添加到书库**　只保存书目和封面。以后在「我的书库」找到这本，随时可以在线读或下载。
- **下载并添加**　把整本下载到本地，离线也能读。下载时可以继续逛，点底部的进度区域查看任务。

![在「探索 JMComic」按车牌号找到作品，打开在线阅读器并翻到第 2 页](docs/media/online-zh.gif)

搜索结果中的封面只在内存里预览。关闭阅读器后，JMFolio 会清理这次在线阅读的临时书页，已下载到书库的 ZIP 会保留。[阅读和翻页](docs/user-guide.md#read) · [文件存放位置](docs/user-guide.md#files)

<a id="favorites"></a>

## JM 账号与我的收藏

点右上角的「登录 JM 账号…」，登录后打开「我的收藏」。你可以切换收藏夹，按收藏时间或更新时间排序，选中一本直接阅读或下载。要添加或取消收藏，请到 JMComic 网站操作。

<a href="docs/user-guide.md#account"><img src="docs/media/favorites-zh.png" width="430" alt="示例账号的「我的收藏」，列表里有三本作品"></a>

点「JM 账号」可以查看等级、经验、金币和本月签到日历。[登录、签到和账号保存设置](docs/user-guide.md#account)

<a id="listing"></a>

## 从 JMComic 作品详情页截图导入书目

保存了不少 JMComic 作品详情页的截图？选一张能看清 **JM 号、标题和作者** 的截图，复制后点「导入 → 识别剪贴板截图」。JMFolio 会在本机识别图中的文字，按 JM 号新建书目或补全已有资料。识别出页面布局时，还能从截图里裁出封面。

![左侧是 JMComic 作品详情页示例，右侧是识别出的标题 After Hours、作者 Mori 和封面](docs/media/ocr-zh.png)

[下载示例详情页截图](docs/examples/listing.png) · [识别和核对书目资料](docs/user-guide.md#screenshot)

<a id="library"></a>

## 整理自己的本子

- **找回上次读的那本。** 在「视图与排序」里按最近阅读排序。双击本地作品即可续读，有多个版本时先选版本。
- **只看符合条件的作品。** 比如想找一本现在就能读的中文本子，在大图标视图打开「筛选」，选中「中文」标签，再把「状态」设为「可阅读」。已屏蔽的标签会显示在搜索框下方。
- **核对 JM 上的更新。** 「书库工具 → 从 JM 更新全库作品…」会核对作品资料和匹配的 ZIP。即使某些作品因筛选或屏蔽而没有显示，也会一并检查。新版 ZIP 可能替换现有文件，开始前请核对检查范围。

[标签、版本和文件管理](docs/user-guide.md#organize) · [检查 JMFolio 软件更新](docs/user-guide.md#help)

## 用 Excel 备份书单，换机后批量下载

换电脑时，先用「书库 → 导出到 Excel…」保存书单，再把表格导入新书库。打开「多选」，勾选想读的本子，点「下载所选缺失作品」。下图中选了三本，书库里已经有一本，所以只有两本进入下载队列。

![Excel 导入预览、选中三本时的缺失数量，以及任务列表中的两个下载结果](docs/media/excel-zh.gif)

Excel 可以恢复书目和封面缩略图。要保留自己的汉化版 ZIP、备注和阅读进度，请[备份整个书库](docs/user-guide.md#files)。

[下载示例书单](docs/examples/field-notes.xlsx) · [导出、换机和批量下载](docs/user-guide.md#excel)

<a id="cloud"></a>

## 搭建私人云书库（可选）

想在几台电脑上读同一批本子，可以连接自己的 Cloudflare R2 存储桶，按需在线阅读或把 ZIP 保存到本地。每台电脑各自保存备注和阅读进度。只用本地书库时，选好文件夹就够了。[从建桶到连接](docs/user-guide.md#r2)

## 参与 JMFolio 的开发

欢迎[反馈问题或提出建议](https://github.com/expldfsh/JM-Folio/issues/new/choose)，也欢迎改进翻译、文档、测试和代码。日常开发请从 **dev** 创建分支，并向 **dev** 提交 PR。**main** 保留稳定版本。

[贡献指南](CONTRIBUTING.md) · [运行、测试与项目结构](docs/development.md) · [适合新贡献者的问题](https://github.com/expldfsh/JM-Folio/labels/good%20first%20issue)

## 关于 JMFolio

JMFolio 是独立开发的开源项目，与 JMComic 官方没有隶属关系。在线功能依赖 JMComic 服务，项目本身不提供或托管 JMComic 的作品。使用时请遵守所在地法律法规和相关平台的使用条款。

截图和动图均录自 JMFolio。示例 ZIP 可离线阅读，详情页截图和 Excel 书单可直接导入。示例作品、作者署名、账号和 JM 号均为虚构，封面和内页由 AI 生成。在线演示使用模拟数据，实际下载时请换成你能在 JMComic 访问的作品。

## 开源致谢

JM 搜索、账号和书页读取使用 [JMComic-Crawler-Python](https://github.com/hect0x7/JMComic-Crawler-Python)。本机文字识别使用 [Tesseract](https://github.com/tesseract-ocr/tesseract)、[tesserocr](https://github.com/sirfz/tesserocr) 和 [tessdata_fast](https://github.com/tesseract-ocr/tessdata_fast) 的识别数据。

Excel 读写使用 [openpyxl](https://openpyxl.readthedocs.io/)，图像处理使用 [Pillow](https://python-pillow.org/)，文件拖放使用 [TkinterDnD2](https://github.com/Eliav2/tkinterdnd2) 和 [TkDnD](https://github.com/petasis/tkdnd)，R2 连接使用 [Boto3](https://github.com/boto/boto3)。

JMFolio 采用 MIT 许可证。发行包的 `licenses/THIRD-PARTY-NOTICES.txt` 列有完整的第三方许可声明。[许可证](LICENSE) · [OCR 数据声明](tessdata/NOTICE.txt) · [从源码运行](docs/development.md)
