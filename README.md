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

JMFolio 是一个按 JM 号（车牌号）整理漫画的桌面书库。你可以导入电脑里的 ZIP，粘贴作品页截图补全资料，也可以到 JM 搜索、在线阅读或下载。漫画、阅读进度和记住的登录信息都放在你选的书库文件夹里。

![JMFolio 主窗口，左侧是六部漫画的封面，右侧是《加班后的她》的详情](docs/media/library-zh.png)

## 1.0.3 的书库操作

- **找到想读的作品。** 在任意视图打开「筛选」，按存储位置、状态和标签组合查找。「视图与排序」可切换列表、卡片和大图标。已屏蔽的标签显示在搜索框下方。
- **从上次的位置继续。** 双击本地作品直接阅读，有多个版本时先选版本。文件不在本机时，按 Enter 接受在线阅读，或点右侧的「在线阅读」直接打开。
- **查看后台进度。** 开始下载时，按钮和底栏立即显示状态。点底栏查看任务、重试失败项。要核对整库的资料和漫画文件，打开「书库工具 → 从 JM 更新全库作品…」。

[查看 1.0.3 的全部改动](docs/releases/1.0.3.md)

<a id="start"></a>

## 第一次使用

在[发布页](https://github.com/expldfsh/JM-Folio/releases)按系统和文件名结尾选择。比如 Windows 安装包的文件名以 `-windows-x64-setup.exe` 结尾。下载后可以直接安装或解压，无需另装 Python。

| Windows 10+（x64） | macOS 15+（Apple 芯片） | macOS 15+（Intel） | Linux x64（glibc 2.39+） |
| --- | --- | --- | --- |
| `windows-x64-setup.exe` | `macos-arm64.dmg` | `macos-x86_64.dmg` | `linux-x64.tar.gz` |

1. 打开 JMFolio，选一个存漫画的文件夹。
2. 把漫画 ZIP 拖进窗口，在预览里勾选它，点「导入所选」。也可以点「导入 → 导入文件…」，Intel Mac 请用这个入口。[试读《加班后的她》（6 页，日文）](docs/examples/JM9900000101.zip)
3. 在「我的书库」选中作品，点「阅读」。下次会从读过的那一页继续。[各平台安装方法](docs/user-guide.md#install)

<a id="examples"></a>

## 识别作品页截图

手边只有一张作品页截图，也可以先把这本加到目录。复制截图，点「导入 → 识别剪贴板截图」，JMFolio 会在本机读出 JM 号、标题和作者等信息。在这个例子里，JMFolio 识别出了《加班后的她》的英文标题 *After Hours* 和作者 Mori，还从左边裁出了封面。

![左侧是示例作品页，右侧是 JMFolio 实际识别出的书库详情](docs/media/ocr-zh.png)

[下载示例截图](docs/examples/listing.png) · [怎么识别和核对资料](docs/user-guide.md#screenshot)

## 在线阅读

打开「探索 JMComic」，输入 JM 号或关键词，选中作品后点「在线阅读」。想留下整本时，在阅读器点「下载到书库」。只想先记下来，就点「添加到书库」，不下载也能在书库里找到它、在线阅读。搜索封面只在内存里预览，关掉阅读器就会清理这次从 JM 读取的临时书页。[阅读和翻页](docs/user-guide.md#read) · [文件存放位置](docs/user-guide.md#files)

![从 JM 号搜索结果打开阅读器，接着从第 1 页翻到第 2 页](docs/media/online-zh.gif)

## 用 Excel 备份书单

在「书库」菜单导出 Excel，换电脑后把表格拖进新书库，就能找回书单。勾选想读的几本，点「下载所选缺失作品」。下面一共三本，新库里已经有一本，只有另外两本进入队列。想保留某个特定 ZIP 或自己的阅读进度时，请备份整个书库。

![Excel 导入预览、选中三本时的缺失数量，以及任务列表中的两个下载结果](docs/media/excel-zh.gif)

[下载示例书单](docs/examples/field-notes.xlsx) · [导出、换机和批量下载](docs/user-guide.md#excel)

## 账号和书库

- **我的收藏和签到。** 登录后可以浏览 JM 收藏，直接打开或下载一本。点右上角的「JM 账号」查看等级、经验、金币和本月签到日历。同时勾选「保持登录」和「记住账号和密码」后，下次打开书库时，如果登录已过期，JMFolio 会自动尝试重新登录一次。[账号和收藏图解](docs/user-guide.md#account)
- **整理和阅读。** 按标签筛选或屏蔽不想看的标签、为同一本保留不同 ZIP、跳页或换章续读。还可以从详情或阅读器查看作品评论及回复。[整理书库](docs/user-guide.md#organize) · [阅读和评论](docs/user-guide.md#read)
- **自己的云书库（可选）。** 如果你熟悉云存储，可以连接自己的 Cloudflare R2 桶，在几台电脑之间上传、取回 ZIP。平时只用本地书库，选文件夹就够了。[从建桶到连接](docs/user-guide.md#r2)

<a href="docs/user-guide.md#account"><img src="docs/media/favorites-zh.png" width="430" alt="示例账号的「我的收藏」，列表里有三本作品"></a>

[查看账号和签到日历](docs/user-guide.md#account) · [校验和更新作品](docs/user-guide.md#organize) · [在软件里检查更新](docs/user-guide.md#help)

截图和动图录自 JMFolio。示例 ZIP 可以离线阅读，截图和 Excel 也可以直接导入。示例中的作品、作者署名、账号和 JM 号均为虚构，封面和内页由 AI 生成。在线演示使用模拟数据，试下载时请换成自己能在 JM 访问的作品。

## 参与贡献

欢迎[反馈问题或提出建议](https://github.com/expldfsh/JM-Folio/issues/new/choose)，也欢迎改进翻译、文档、测试和代码。日常开发请从 **dev** 创建分支，并向 **dev** 提交 PR。**main** 保留稳定版本。

[贡献指南](CONTRIBUTING.md) · [运行、测试与项目结构](docs/development.md) · [适合新贡献者的问题](https://github.com/expldfsh/JM-Folio/labels/good%20first%20issue)

## 开源致谢

JM 搜索、账号和书页读取使用 [JMComic-Crawler-Python](https://github.com/hect0x7/JMComic-Crawler-Python)。本机文字识别使用 [Tesseract](https://github.com/tesseract-ocr/tesseract)、[tesserocr](https://github.com/sirfz/tesserocr) 和 [tessdata_fast](https://github.com/tesseract-ocr/tessdata_fast) 的识别数据。

Excel 读写使用 [openpyxl](https://openpyxl.readthedocs.io/)，图像处理使用 [Pillow](https://python-pillow.org/)，文件拖放使用 [TkinterDnD2](https://github.com/Eliav2/tkinterdnd2) 和 [TkDnD](https://github.com/petasis/tkdnd)，R2 连接使用 [Boto3](https://github.com/boto/boto3)。

JMFolio 采用 MIT 许可证。发行包的 `licenses/THIRD-PARTY-NOTICES.txt` 列有完整的第三方许可声明。[许可证](LICENSE) · [OCR 数据声明](tessdata/NOTICE.txt) · [从源码运行](docs/development.md)
