"""Interface language. English text doubles as the key; Simplified Chinese comes from ZH.

The catalog keeps its field names and values in English, so a library and its Excel
exports work in either language. This module has no user interface.
"""
import os
import re
import subprocess
import sys

LANGUAGES = {"zh": "中文", "en": "English"}
language = "en"

# The catalog's stable field names with their Chinese names. Field labels and Excel
# headers both come from this one table, and importing accepts either name.
FIELD_ZH = {
    "JM number": "车牌号",
    "Clean title": "标题",
    "Author": "作者",
    "Cover": "封面",
    "Tags": "标签",
    "Tag coverage": "标签完整度",
    "Pages": "页数",
    "Listed": "上架日期",
    "Updated": "更新日期",
    "Uploader": "上传者",
    "Listing title": "页面标题",
    "Description": "简介",
    "Work / series": "作品 / 系列",
    "Notes": "备注",
    "Characters": "角色",
}
# Headers written by earlier versions that importing still recognizes.
HEADER_ALIASES = {"JM号": "JM number"}


def system_language():
    """zh when the system's display language is Chinese, otherwise en.

    JMFOLIO_LANG=zh or en overrides the system, for tests and automated checks.
    """
    override = os.environ.get("JMFOLIO_LANG", "").strip().lower()
    if override in LANGUAGES:
        return override
    if sys.platform == "win32":
        try:
            import ctypes
            # The primary language is the low 10 bits of a Windows LANGID; 0x04 is Chinese.
            return "zh" if ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF == 0x04 else "en"
        except (AttributeError, OSError):
            return "en"
    preferences = []
    if sys.platform == "darwin":
        # An app opened from Finder has no LANG; the preferred languages are in the user defaults.
        try:
            preferences.append(subprocess.run(["defaults", "read", "-g", "AppleLanguages"],
                                              capture_output=True, text=True, timeout=5).stdout)
        except (OSError, subprocess.SubprocessError):
            pass
    preferences += [os.environ.get(name, "") for name in ("LANGUAGE", "LC_ALL", "LC_MESSAGES", "LANG")]
    for text in preferences:
        for name in re.split(r'[\s,:;()"]+', text):
            if name and name.lower() not in ("c", "posix"):
                return "zh" if name.lower().startswith("zh") else "en"
    return "en"


def set_language(code):
    global language
    language = code if code in LANGUAGES else "en"


def tr(text, /, **values):
    """The interface text in the current language, with {name} placeholders filled in.

    text is positional-only, so a placeholder may itself be called {text}.
    """
    if language == "zh":
        text = ZH.get(text, text)
    return text.format(**values) if values else text


def field_name(field):
    """How a catalog field is labeled in the interface and in Excel headers."""
    return FIELD_ZH.get(field, field) if language == "zh" else field


def field_for_header(header):
    """The stored field an Excel header names, in either language; other headers are kept as they are."""
    text = "" if header is None else str(header).strip()
    text = HEADER_ALIASES.get(text, text)
    return next((field for field, chinese in FIELD_ZH.items() if text in (field, chinese)), text or None)


def variants(text):
    """The text in every interface language, for reading back what either one wrote."""
    return {text, ZH.get(text, text)}


ZH = {
    # Toolbar and whole-library checks
    "Matching files and details in the shared cloud library may also change.": "共享云书库中匹配的文件和资料也可能更新，其他用户会看到这些改动。",
    "Filter": "筛选",
    "Filter ({count})": "筛选 ({count})",
    "Import": "导入",
    "Library tools": "书库工具",
    "View & sort": "视图与排序",
    "Sort": "排序",
    "Sort · select again to reverse": "排序 · 再点一次可反向",
    "Clear filters (keep hidden tags)": "清除筛选（保留屏蔽）",
    "Update all comics from JM…": "从 JM 更新全库作品…",
    "Check and update": "检查并更新",
    "Sorting is available after the search finishes.": "搜索完成后可排序。",
    "Check all comics for JM updates or test the JM connection.": "从 JM 更新全库作品，或测试 JM 连接。",
    "Check all {count} comics against JM, including hidden ones?": "联网检查书库中全部 {count} 部作品？包含当前筛选和屏蔽隐藏的作品。",
    "Check all {count} local comics against JM, including hidden ones?": "仅联网检查本机书库的 {count} 部作品？包含当前筛选和屏蔽隐藏的作品。",
    "Check details and matching ZIPs for every comic, including hidden comics. Review the scope before starting.": "逐本核对资料和匹配的 ZIP，包含已隐藏的作品。开始前可确认范围。",
    "Choose a view and sort order. Select the same order again to reverse it.": "切换视图或排序方式。再点一次当前排序项可反向排列。",
    "Copy a listing screenshot first, or paste it with {shortcut}.": "先复制作品页截图，也可直接按 {shortcut} 粘贴。",
    "Filter by tags, storage location or status. Saved hidden tags stay visible below the search box.": "按标签、存储位置或状态筛选。已屏蔽的标签始终显示在搜索框下方。",
    "Pick at random": "随机选一本",
    "Pick one of the {count} comics in your library at random and show its details.":
        "从书库中的 {count} 本漫画里随机选一本，显示作品详情。",
    "Pick one of the {count} matching comics at random and show its details.":
        "从当前筛选结果的 {count} 本漫画里随机选一本，显示作品详情。",
    "Show details for the only comic in the results.": "当前只有一本漫画，点击查看作品详情。",
    "No comics to pick from. Import a comic or adjust your search and filters.":
        "当前没有可供随机选择的作品。请先导入漫画，或调整搜索和筛选条件。",
    "Picked “{title}” from {count} comics.": "已从 {count} 本漫画中随机选中《{title}》。",
    "Selected the only matching comic, “{title}”.": "已选中唯一符合条件的作品《{title}》。",
    "Import files or recognize a screenshot from the clipboard.": "导入文件，或识别剪贴板中的截图。",
    "New details and matching ZIPs are applied automatically. Replaced local ZIPs go to Recently Deleted. Notes and reading progress stay intact.": "发现新版时自动更新资料和匹配的 ZIP。本地旧 ZIP 移到最近删除，保留备注和阅读进度。",
    "The selection changed. Check the comic and try again.": "作品状态已变化，请核对后重试。",
    "Moved the local ZIPs of {key} to Recently Deleted.": "已将 {key} 的本地 ZIP 移到最近删除。",
    "Deleted the cloud copies of {key}.": "已删除 {key} 的云端副本。",
    "Local items moved to Recently Deleted. Cloud deletion did not finish. Check the task list.":
        "本地内容已移到最近删除，云端删除未完成。请在任务列表中查看。",
    "Check the connection and finish this comic’s other tasks before retrying.":
        "请核对云端连接，等待该作品的其他任务完成后再重试。",
    "Read from R2 when available. Otherwise, use JMComic. If disconnected, confirm the connection first.":
        "优先从 R2 阅读。没有云端副本时直接从 JMComic 阅读，尚未连接 JM 时需先确认连接。",
    "Edit manually or check for updated details and ZIPs on JM.": "手动编辑，或从 JM 检查并更新作品资料和 ZIP。",
    "Choose what to remove from this device or the cloud.": "选择要从本机或云端删除的内容。",
    "Compare editions and choose which side to keep.": "核对本地和云端版本，选择以哪一端为准。",
    "A task for this comic is in progress. See the task list.": "该作品有任务正在进行，请查看任务列表。",
    "Delete comic": "删除作品",
    "Remove local files only": "仅移除本地文件",
    "Remove from this library": "从本机书库移除",
    "Permanently delete cloud copies": "永久删除云端副本",
    "Move local ZIPs to Recently Deleted. Keep the catalog entry and cover.": "将本地 ZIP 移到最近删除，保留书目和封面。",
    "Move the catalog entry, local reading progress and files to Recently Deleted.":
        "将书目、本地阅读进度和文件一起移到最近删除。",
    "This affects everyone using this cloud library and cannot be undone.": "所有使用此云书库的人都会受到影响，无法恢复。",
    "Cloud copies will be kept, so the comic will still appear in the library.": "云端副本将保留，作品仍会显示在书库中。",
    "Choose what to delete": "请选择要删除的内容",
    "Confirm deletion": "确认删除",
    "Permanently delete cloud copies?": "永久删除云端副本？",
    "Permanently delete the cloud copy of {name}? Everyone using this cloud library will "
    "lose access to it. This cannot be undone.":
        "确定永久删除 {name} 的云端副本？所有使用此云书库的人都将失去这个版本，无法恢复。",
    "Permanently delete all {count} cloud editions of {name}? Everyone using this cloud library will "
    "lose access to them. This cannot be undone.":
        "确定永久删除 {name} 的全部 {count} 个云端版本？所有使用此云书库的人都将失去这些版本，无法恢复。",
    "Resolve editions…": "处理版本差异…",
    "Update details…": "更新信息…",
    "Delete…": "删除…",
    "Edit manually": "手动编辑",
    "Check for updates on JM": "从 JM 检查并更新",
    "Change the title, author, tags or notes.": "修改标题、作者、标签、备注等资料。",
    "Check details and comic files. Matching ZIPs are updated automatically.":
        "联网核对作品资料和漫画文件，有新版时自动更新对应的 ZIP。",
    "Refresh the cloud catalog before deleting cloud copies.": "云端未核实，请刷新云端书目后再删除云端副本。",
    "This cloud library is read-only. Cloud copies cannot be deleted.": "云书库为只读，无法删除云端副本。",
    "Which editions of {key} should be kept?": "{key} 的本地和云端版本不同，请选择以哪一端为准。",
    "Use cloud editions": "以云端为准",
    "Use local editions": "以本地为准",
    "1 edition": "1 个版本",
    "{count} editions": "{count} 个版本",
    "Download {editions}.": "下载 {editions}。",
    "Move {editions} to Recently Deleted.": "将本地多出的 {editions} 移到最近删除。",
    "Upload {editions}.": "上传 {editions}。",
    "Permanently delete {editions} from the cloud for everyone.": "永久删除云端多出的 {editions}，影响所有使用此云书库的人。",
    "Saved locally; cloud upload failed: {reason}": "已保存到本地，上传云端失败：{reason}",
    "A personal cloud edition is damaged. Upload the original ZIP to repair it.": "云端的个人版本损坏，请重新上传原 ZIP 修复。",
    "Access Key ID": "访问密钥 ID",
    "Anyone with this file can use its R2 permissions. Set a passphrase, or leave it empty.": "持有文件的人可以使用其中的 R2 权限。设置保护口令，或留空直接导出。",
    "Bucket": "存储桶",
    "Catalog only": "仅书目",
    "Choose a location outside the saved connections folder.": "请选择凭证保存目录以外的位置。",
    "Cloud editions verified": "已校验云端版本",
    "Cloud only": "仅云端",
    "Cloud unverified": "云端未核实",
    "Connect / refresh": "连接／刷新",
    "Connect to database…": "连接数据库…",
    "Connect to {name}?": "连接到「{name}」？",
    "Connect with cloud write access to upload.": "请连接具备云端写入权限的书库后上传。",
    "Connection name": "连接名称",
    "Connection passphrase": "凭证口令",
    "Could not read from R2": "无法从 R2 阅读",
    "Delete cloud copy…": "删除云端副本…",
    "Delete local credential file": "删除本机凭证文件",
    "Different editions": "两端版本不同",
    "Replace local with cloud editions": "本地改成云端版本",
    "Replace cloud with local editions": "云端改成本地版本",
    "Replace local with cloud editions ({count})": "本地改成云端版本（{count}）",
    "Replace cloud with local editions ({count})": "云端改成本地版本（{count}）",
    "Download the cloud's editions that are not on this computer, then move the ones here that the cloud does not have to Recently Deleted.":
        "先从云端下载本地没有的版本，再把云端没有的本地版本移到「最近删除」。",
    "Upload the editions on this computer that the cloud does not have, then delete the cloud's editions that are not here from R2, for everyone who uses the bucket.":
        "先把云端没有的本地版本上传，再从 R2 删除本地没有的云端版本，所有使用这个桶的人都会受影响。",
    "Replace the editions of {key} on this computer with the cloud's?": "把 {key} 在本地的版本改成云端的版本？",
    "Replace the editions of {count} comics on this computer with the cloud's?": "把 {count} 部作品在本地的版本改成云端的版本？",
    "The cloud's editions that are not on this computer are downloaded first. Then the editions on this computer that the cloud does not have go to Recently Deleted, where they can be restored with their reading position.":
        "先从云端下载本地没有的版本。成功后，云端没有的本地版本会移到「最近删除」，可以连同阅读进度还原。",
    "Replace the cloud's editions of {key} with the ones on this computer?": "把 {key} 在云端的版本改成本地的版本？",
    "Replace the cloud's editions of {count} comics with the ones on this computer?": "把 {count} 部作品在云端的版本改成本地的版本？",
    "The editions on this computer that the cloud does not have are uploaded first. Then the cloud's editions that are not on this computer are deleted from R2, for everyone who uses this bucket. This cannot be undone.":
        "先上传云端没有的本地版本。成功后，本地没有的云端版本会从 R2 删除。所有使用这个桶的人都会受影响，删除后无法恢复。",
    "Started for {count} comics · {skipped} skipped: a task of theirs is still running, or an edition to remove is open":
        "已开始处理 {count} 部作品 · 跳过 {skipped}：它们还有任务没完成，或者要移除的版本正在阅读",
    "Started for {count} comics · see the task list": "已开始处理 {count} 部作品 · 进度见任务列表",
    "The cloud no longer has {key}.": "云端已经没有 {key}。",
    "{key} on this computer now has the cloud's editions": "{key} 在本地已改成云端的版本",
    "The cloud now has the editions of {key} that are on this computer": "{key} 在云端已改成本地的版本",
    "Disconnect": "断开连接",
    "Enter a connection name and both access keys.": "请填写连接名称和两项访问密钥。",
    "Enter the HTTPS S3 endpoint shown in your Cloudflare R2 dashboard.": "请填写 Cloudflare R2 控制台显示的 HTTPS S3 地址。",
    "Export connection…": "导出凭证…",
    "File passphrase (optional)": "文件保护口令（可选）",
    "Folder prefix": "目录前缀",
    "Import connection…": "导入凭证…",
    "Import existing bucket ZIPs…": "导入桶内已有 ZIP…",
    "Import selected": "导入所选",
    "Incorrect passphrase or damaged connection file.": "口令错误或凭证文件损坏。",
    "Invalid R2 bucket name.": "R2 存储桶名称无效。",
    "Invalid R2 connection file.": "R2 凭证文件无效。",
    "Invalid cloud book record.": "云端书目记录无效。",
    "Invalid folder prefix.": "目录前缀无效。",
    "JM has an update. Cloud write access is required.": "JM 有更新，需要云端写入权限。",
    "Local and cloud": "本地和云端",
    "Local credential file deleted.": "本机凭证文件已删除。",
    "Local only": "仅本地",
    "Local · cloud unverified": "本地可读 · 云端未核实",
    "Looking for ZIPs in the selected bucket folder…": "正在查找所选存储桶目录中的 ZIP…",
    "New R2 connection": "新建 R2 连接",
    "No ZIPs found in this bucket folder.": "这个存储桶目录下没有可导入的 ZIP。",
    "Not in library": "未入书库",
    "Permanently delete this saved credential file?\n{path}\n\nYour local ZIPs, the R2 books and any copies elsewhere are kept.": "从磁盘永久删除这份凭证文件？\n{path}\n\n本地 ZIP、R2 云端书库和其他地方的凭证副本都会保留。",
    "R2 S3 endpoint": "R2 S3 地址",
    "R2 cloud library": "R2 云书库",
    "Read and write access": "可读写",
    "Read from cloud": "从云端阅读",
    "Read-only access": "只读",
    "Reconnect to the same cloud library and retry.": "请重新连接同一个云书库后重试。",
    "Remember the passphrase in this library? Anyone with the whole folder can unlock this R2 connection.":
        "把口令记在这个书库里？拿到整个书库文件夹的人也能解锁这个 R2 连接。",
    "Move previous passphrase": "迁移旧版口令",
    "Move the old keychain entry into this library? Anyone with the whole folder can unlock this R2 connection.":
        "把旧版记在系统凭据库里的口令迁入这个书库？拿到整个书库文件夹的人也能解锁这个 R2 连接。",
    "No previous passphrase was found for this connection.": "没有找到这个连接的旧版口令。",
    "Could not verify the saved passphrase.": "未能验证保存的口令。",
    "Passphrase moved to this library.": "口令已迁入当前书库。",
    "Save and connect": "保存并连接",
    "Save selected ZIPs to": "将本批 ZIP 保存到",
    "Save to this device": "保存到本地",
    "Secret Access Key": "访问密钥内容",
    "Storage location": "存储位置",
    "Switch cloud library": "切换云书库",
    "Testing the R2 connection…": "正在测试 R2 连接…",
    "Test R2 connection": "测试 R2 连接",
    "Refresh R2 catalog": "刷新 R2 云端书目",
    "Checking cloud catalog · {count} records checked": "正在核对云端书目 · 已核对 {count} 条",
    "{count} cloud books · {access}": "云端共 {count} 部作品 · {access}",
    "Retry to unlock the R2 connection file.": "请点「重试」并输入口令，解锁 R2 凭证。",
    "Select a saved R2 connection first.": "请先选中一个已保存的 R2 连接。",
    "Library tasks are running or waiting. See the task list.": "有书库任务正在运行或排队，请查看任务列表。",
    "Waiting · {reason}": "等待中 · {reason}",
    "The ZIP changed. Select it again.": "ZIP 文件已变化，请重新选择。",
    "The cloud ZIP failed its size or SHA-256 check.": "云端 ZIP 未通过大小或 SHA-256 校验。",
    "The cloud copy changed on another device. Refresh and try again.": "其他设备已更改云端副本，请刷新后重试。",
    "The library changed. Refresh the cloud catalog again.": "书库发生了变化，请重新刷新云端书目。",
    "Unlock the R2 connection file.": "请输入口令以解锁 R2 凭证。",
    "Upload selected to cloud": "上传所选到云端",
    "Upload to cloud": "上传到云端",
    "{reason}\n\nCheck only the local library now?": "{reason}\n\n要先只校验本地书库吗？",
    "Retry R2": "重试云端",
    "Read from JMComic": "改用 JM 阅读",
    # Main window
    "JM Library": "JM书库",
    "Import files…": "导入文件…",
    "Recognize clipboard screenshot": "识别剪贴板截图",
    "Download settings…": "下载设置…",
    "Images to download at once": "同时下载的图片数",
    "Choose a preset or enter a number from 1 to 32. It applies from the next comic.":
        "选择常用值或输入 1 到 32 的整数，从下一本开始生效。",
    "Waiting for the image download…": "正在等待下载图片…",
    "Library": "书库",
    "Switch library…": "切换书库…",
    "Export to Excel…": "导出到 Excel…",
    "Show in folder": "在文件夹中显示",
    "My library": "我的书库",
    "Explore JMComic": "探索 JMComic",
    "Title, author, tag or JM number · filters as you type": "标题、作者、标签或车牌号 · 输入即筛选",
    "JM number or keywords · press Enter to search online": "车牌号或关键字 · 按回车联网搜索",
    "Search JMComic": "搜索 JM",
    "Multi-select": "多选",
    "JM number": "车牌号",
    "Select a comic to see its details": "选中一部作品查看信息",
    "Your library is empty. Drag ZIPs, an Excel catalog or listing screenshots here, or click Import files….":
        "书库还是空的。把 ZIP、Excel 目录或作品页截图拖进窗口，或点「导入文件…」。",
    "Your library is empty. Click Import files… to add ZIPs, an Excel catalog or listing screenshots.":
        "书库还是空的。点「导入文件…」添加 ZIP、Excel 目录或作品页截图。",
    "You can also drag files into the window.": "也可以把文件拖进窗口。",
    "Nothing in your library matches “{text}”.": "书库里没有和「{text}」匹配的作品。",
    "Importing. Try again when it finishes.": "正在导入，完成后再试。",
    "Opening the other window. Please wait.": "正在打开新窗口，请稍候。",
    "Select a comic first": "先选中一部作品",
    # The first start
    "Choose a location": "选择存放位置",
    "JMFolio keeps your comics, covers, reading progress and settings together in one folder, called the library.":
        "JMFolio 会把漫画、封面、阅读进度和设置都放在这一个文件夹里，这个文件夹叫「书库」。",
    "Location:": "位置：",
    "Change…": "更改…",
    "No folder chosen yet": "还没有选择文件夹",
    "{size} free on this disk.": "这个磁盘还有 {size} 可用。",
    "{first} {second}": "{first}{second}",
    "A new library will be created here.": "将在这里新建书库。",
    "A new library will be created here. Files already in this folder are left as they are.": "将在这里新建书库。文件夹里已有的文件不会被改动。",
    "This folder already holds a library. It will be opened.": "这个文件夹里已经有书库，将直接打开。",
    "JMFolio cannot write to its own folder here. Choose a folder for the library.": "JMFolio 无法写入这里的程序文件夹，请为书库选一个文件夹。",
    "You can change it later with Library → Switch library….": "以后可以在「书库 → 切换书库…」里更换。",
    "Use this location": "使用这个位置",
    "Open this library": "打开这个书库",
    "Choose a folder…": "选择文件夹…",
    "Could not use this folder": "无法使用这个文件夹",
    "Quit": "退出",
    "Language:": "语言：",
    "Appearance:": "外观：",
    "Follow system": "跟随系统",
    "Light": "浅色",
    "Dark": "深色",
    "The appearance could not be saved, so it lasts until JMFolio closes: {error}": "外观没能保存，只在这次运行里有效：{error}",
    "View": "视图",
    "Zoom (the window opens again)": "缩放（窗口会重新打开）",
    "Wait for the current import to finish before changing the zoom.": "请等当前导入完成后再更换缩放。",
    "Could not change the zoom": "无法更换缩放",
    "Opening the window again at {zoom}…": "正在以 {zoom} 重新打开窗口…",
    "List": "列表",
    "Cards": "卡片",
    "Large icons": "大图标",
    "No cover picture": "无封面",
    "Date added": "添加时间",
    "Date updated": "更新时间",
    "Last read": "最近阅读",
    "Added on {date}": "添加于 {date}",
    "Details last changed on {date}": "信息修改于 {date}",
    "My favorites": "我的收藏",
    "Date favorited": "收藏时间",
    "Filter your favorites by title, author or JM number": "在收藏里筛选：标题、作者或车牌号",
    "Loading your favorites…": "正在载入你的收藏…",
    "My favorites: {shown} of {total} loaded…": "我的收藏：已载入 {shown} / 共 {total}…",
    "My favorites: {shown} of {total} loaded · {error}": "我的收藏：已载入 {shown} / 共 {total} · {error}",
    "My favorites: {total} comics": "我的收藏：共 {total} 部",
    "My favorites: {shown} of {total} shown": "我的收藏：显示 {shown} / 共 {total} 部",
    "None of your favorites matches “{text}”.": "收藏里没有符合「{text}」的作品。",
    "This folder has no comics.": "这个收藏夹里没有作品。",
    "Folder:": "收藏夹：",
    "All favorites": "全部收藏",
    "Show one of the account's folders of favorites, or all favorites.": "只看账号的某一个收藏夹，或者全部收藏。",
    "Load the rest": "继续载入",
    "Could not load this favorites page. Your login was kept. Try again later.": "这页收藏未能载入，已保留登录状态。请稍后重试。",
    "The favorites request failed. Try logging in again.": "收藏请求失败，请尝试重新登录。",
    "Log in again…": "重新登录…",
    "Try the page that failed again. Scrolling down goes on from there.": "重新取刚才失败的那一页，之后往下滚动继续载入。",
    "Load all": "载入全部",
    "Stop loading": "停止载入",
    "Stop after the page that is on its way.": "取完正在路上的这一页就停下。",
    "Fetch every favorite that is not loaded yet, a page after another. With many favorites this asks JMComic many times.":
        "把还没载入的收藏一页一页全部取来。收藏很多时，会向 JM 发很多次请求。",
    "My favorites: {shown} of {total} loaded · scroll down for more": "我的收藏：已载入 {shown} / 共 {total} · 往下滚动载入更多",
    "My favorites: {shown} shown · only the {loaded} of {total} that are loaded are filtered":
        "我的收藏：显示 {shown} 部 · 只筛选了已载入的 {loaded} / 共 {total} 部",
    "Ask JMComic for your favorites again.": "向 JM 重新取你的收藏。",
    "This account has no favorites yet. Comics you mark as favorites on JMComic show here.":
        "这个账号还没有收藏。在 JM 上收藏的作品会显示在这里。",
    "The order of your favorites. JMComic does the sorting, so another order loads them again.":
        "收藏的顺序。排序是 JM 做的，所以换一种就会重新载入。",
    "The comics that the account you are logged in with has marked as favorites on JMComic. This tab goes online.":
        "当前登录的账号在 JM 上收藏的作品。这一页会联网。",
    "Chapter {number}": "第 {number} 话",
    "Chapter:": "章节：",
    "{chapter} · {pages} pages": "{chapter} · {pages} 页",
    "Previous chapter": "上一话",
    "Next chapter": "下一话",
    "Page in this chapter:": "本话页码：",
    "Go to the first page of a chapter.": "跳到某一话的第一页。",
    "Go to the start of the chapter before this one.": "跳到上一话的开头。",
    "Go to the start of the next chapter.": "跳到下一话的开头。",
    "This is the first chapter.": "这已经是第一话。",
    "This is the last chapter.": "这已经是最后一话。",
    "Counting the pages of the chapters before it: {done} of {needed}…": "正在读取前面各话的页数：{done}/{needed}…",
    "Last read on {date}": "上次阅读 {date}",
    "Read": "阅读",
    "Continue · page {page}": "继续阅读 · 第 {page} 页",
    "Edit details…": "编辑信息…",
    "Verify and update details": "校验、更新信息",
    "Manage files…": "管理文件…",
    "Review recognition ({count})": "核对识别结果（{count}）",
    "Title": "标题",
    "Author": "作者",
    "Status": "状态",
    "Ready": "可阅读",
    "No file": "缺文件",
    "Transfers": "传输中或排队中",
    "All locations": "全部存储位置",
    "All statuses": "全部状态",
    "No comics match the current filters.": "没有符合当前筛选条件的作品。",
    "Clear storage and status filters": "清除存储位置和状态筛选",
    "Library “{name}” · {count} comics": "书库「{name}」· {count} 部作品",
    "Library “{name}” · {shown} of {total} comics": "书库「{name}」· {shown} 部作品（共 {total} 部）",
    "Tags": "标签",
    "Tags ({count})": "标签（{count}）",
    "Tags · {count} hidden": "标签 · 屏蔽 {count}",
    "Tags · {included} included · {hidden} hidden": "标签 · 包含 {included} · 屏蔽 {hidden}",
    "(no tags)": "（无标签）",
    "Tag": "标签",
    "Comics": "作品数",
    "Clear included": "清空包含项",
    "Filter by tags": "标签筛选",
    "Include": "包含",
    "Included ({count})": "已包含（{count}）",
    "Match all · This session": "须同时包含所有标签 · 仅本次",
    "Library and JM keyword searches · Saved": "书库和 JM 关键词搜索 · 重启后保留",
    "Check Hide on the right to hide books with that tag.": "勾选右侧「屏蔽」，隐藏带有该标签的作品。",
    "Search tags…": "搜索标签…",
    "Clear the tag search.": "清空标签搜索框。",
    "Matching books {matches}": "匹配 {matches} 部作品",
    "Showing {matches} · {excluded} hidden by tags": "显示 {matches} 部作品 · 另有 {excluded} 部被标签屏蔽",
    " · {count} hidden": " · 隐藏 {count} 部",
    "Click a tag name or its left box to include it.": "点击标签名或左侧方框即可筛选。",
    "Remove all included tags. Hidden tags stay hidden.": "清除已选标签，保留屏蔽设置。",
    "Unhide all tags in this library. Keep included tags.": "解除本书库的所有标签屏蔽，保留包含项。",
    "Unhide all…": "全部解除…",
    "Unhide all": "全部解除",
    "Unhide all tags": "解除全部屏蔽",
    "Remove all hidden tags ({count}) from this library’s settings? Included tags will stay selected.":
        "要解除本书库全部 {count} 个标签的屏蔽吗？已包含的标签会保留。",
    "Hidden tags": "已屏蔽的标签",
    "Hidden ({count})": "已屏蔽（{count}）",
    "Hidden only": "只看已屏蔽",
    "Turn off Hidden only to include a tag.": "取消勾选「只看已屏蔽」后，可添加包含项。",
    "No hidden tags.": "还没有屏蔽的标签。",
    "No tags match this search.": "没有找到匹配的标签。",
    "No tags to show.": "暂无可显示的标签。",
    "{count} more": "还有 {count} 个",
    "Collapse": "收起",
    "Sort by tag name.": "按标签名排序。",
    "Sort by the current number of matching books.": "按当前匹配的作品数从多到少重新排序。",
    "Books excluded by this tag.": "因屏蔽此标签而隐藏的作品数。",
    "Books that match the current filters and also have this tag.": "符合当前筛选条件且带此标签的作品数。",
    "Books without tags cannot be hidden here.": "不能屏蔽「无标签」。",
    "Unhide “{tag}”": "解除对「{tag}」的屏蔽",
    "Hide “{tag}” in the library and supported JM keyword searches. This setting is saved.":
        "在书库和支持排除该标签的 JM 关键词搜索中屏蔽「{tag}」。此设置会保留。",
    "Uncheck Hide before including “{tag}”.": "要筛选「{tag}」，请先取消勾选右侧的「屏蔽」。",
    "Remove “{tag}” from this filter": "移除筛选条件「{tag}」",
    "Include “{tag}” in this filter": "筛选带有「{tag}」的作品",
    "Remove this tag from the filter": "不再按这个标签筛选",
    "Hide": "屏蔽",
    "Hidden:": "已屏蔽：",
    "Show the comics with this tag again": "取消屏蔽，重新显示带这个标签的作品",
    "Hide comics tagged “{tag}”": "屏蔽标签「{tag}」",
    "Hidden tags…": "查看屏蔽标签…",
    "All matching books are hidden by “{tag}”.": "符合条件的作品都因屏蔽了「{tag}」而隐藏。",
    "Every comic that would be listed here has a hidden tag.": "符合条件的作品都带有已屏蔽的标签。",
    "Could not save the hidden tags: {error}": "未能保存屏蔽的标签：{error}",
    "{key} is not listed: it has a hidden tag ({tags}).": "{key} 带有已屏蔽的标签（{tags}），所以没有列出。",
    "No comic in your library has all the chosen tags.": "书库里没有同时带有所选标签的作品。",
    "Nothing in your library matches “{text}” and has all the chosen tags.": "书库里没有和「{text}」匹配、又带有所选标签的作品。",
    "Copied {key}": "已复制 {key}",
    "Cover unavailable": "封面不可用",
    "Copy": "复制",
    "{listed} listed · {archived} in the ZIP": "标注 {listed} 页 · ZIP 内 {archived} 页",
    "Check for updates": "检查更新",
    # Updates
    "This version cannot verify updates. Download new versions from the releases page.":
        "这个版本无法验证更新。请到发布页下载新版本。",
    "JMFolio runs from source here. Update it with git.": "这里是从源码运行的 JMFolio，请用 git 更新。",
    "There are no update packages for this system.": "没有适合这个系统的更新包。",
    "JMFolio.app is directly in Applications. Put it in a JMFolio folder there to update it in the app.":
        "JMFolio.app 直接放在「应用程序」里。把它放进那里的一个 JMFolio 文件夹，就能在应用内更新。",
    "JMFolio cannot write to its program folder ({path}). Download new versions from the releases page.":
        "JMFolio 无法写入程序文件夹（{path}）。请到发布页下载新版本。",
    "The update list is not signed by JMFolio's release key.": "更新列表没有 JMFolio 发布密钥的签名。",
    "The update list could not be read.": "无法读取更新列表。",
    "The update list is in a format this version does not know. Download the new version from the releases page.":
        "这个版本不认识更新列表的格式。请到发布页下载新版本。",
    "Could not reach the releases page: {error}": "连不上发布页：{error}",
    "Version {version} has no package for this system yet.": "{version} 版还没有适合这个系统的安装包。",
    "Download canceled.": "已取消下载。",
    "The downloaded update does not match the update list.": "下载的更新和更新列表不符。",
    "The update could not be downloaded: {error}": "无法下载更新：{error}",
    "The update could not be unpacked.": "无法解开更新包。",
    "{reason}\n\nOpen the releases page?": "{reason}\n\n打开发布页吗？",
    "Installed version: {version}": "当前版本：{version}",
    "Check for updates when JMFolio starts": "启动时检查更新",
    "Restart and update": "立即重启更新",
    "Check again": "重新检查",
    "Releases page": "发布页",
    "Checking for updates…": "正在检查更新…",
    "Downloading JMFolio {version}… {done} of {total} MB": "正在下载 JMFolio {version}… {done} / {total} MB",
    "JMFolio {version} is downloaded. Restart to update, or keep working: it installs the next time JMFolio starts.":
        "JMFolio {version} 已下载。可以立即重启更新，也可以继续使用，下次启动时自动安装。",
    "Could not check for updates: {error}": "无法检查更新：{error}",
    "JMFolio is up to date.": "JMFolio 已是最新版本。",
    "JMFolio {version} is ready. It installs the next time JMFolio starts; Check for updates can restart now.":
        "JMFolio {version} 已准备好，下次启动时安装；也可以在「检查更新」里立即重启更新。",
    "Wait for the current import to finish, then restart to update.": "请等当前导入完成，再重启更新。",
    "Could not update": "无法更新",
    "Updated to JMFolio {version}": "已更新到 JMFolio {version}",
    "Version {version}": "版本 {version}",
    "Unexpected error": "意外错误",
    "Details were saved to {path}": "详细信息已保存到 {path}",
    # Libraries
    "Choose or create a JMFolio library folder": "选择或新建 JMFolio 书库文件夹",
    "Create library": "新建书库",
    "Create a new library in this folder?\n{folder}\n\nFiles already in it are left as they are.":
        "在这个文件夹新建书库？\n{folder}\n\n里面已有的文件不会被改动。",
    "This folder is unavailable. Connect its drive or choose another folder.":
        "无法访问这个文件夹。请连接它所在的磁盘，或选择其他文件夹。",
    "This folder no longer contains a JMFolio library.": "这个文件夹里已经没有 JMFolio 书库了。",
    "Library in use": "书库已被占用",
    "Could not open library": "无法打开书库",
    "This catalog.sqlite does not have the JMFolio library structure.":
        "这个 catalog.sqlite 不是 JMFolio 书库的结构。",
    "The library catalog is read-only.": "书库的目录文件是只读的。",
    "{path} must be a regular folder. Choose another library or move the conflicting item.":
        "{path} 必须是普通文件夹。请选择其他书库，或移走同名的项目。",
    "JMFolio cannot write to this folder ({reason}).": "JMFolio 无法写入这个文件夹（{reason}）。",
    "This library is already open in another JMFolio window.": "这个书库已在另一个 JMFolio 窗口中打开。",
    "Import in progress": "正在导入",
    "Wait for the current import to finish before switching libraries.": "请等当前导入完成后再切换书库。",
    "Wait for the current import to finish before closing JMFolio.": "请等当前导入完成后再关闭 JMFolio。",
    "Switch library": "切换书库",
    "This library is already open. To switch, choose another folder.": "这个书库已经打开。要切换请选择别的文件夹。",
    "Could not switch libraries": "无法切换书库",
    "Opening {path}…": "正在打开 {path}…",
    "The new window closed before it finished opening the library.": "新窗口在打开书库前就关闭了。",
    "Library: {path}": "书库：{path}",
    "Could not open folder": "无法打开文件夹",
    "Another JMFolio window opened this library. This window will close.":
        "另一个 JMFolio 窗口打开了这个书库，本窗口将关闭。",
    # Language
    "Switching to {language}…": "正在切换到 {language}…",
    "Could not change the language": "无法切换语言",
    "Wait for the current import to finish before changing the language.": "请等当前导入完成后再切换语言。",
    # Importing
    "Import preview": "导入预览",
    "File": "文件",
    "Recognized": "识别结果",
    "Reading…": "正在识别…",
    "Ready to import": "可导入",
    "JM number needed: double-click to enter": "缺车牌号，双击填写",
    "Already in the library": "书库里已有这个版本",
    "Damaged file: {reason}": "文件损坏：{reason}",
    "Unsupported format": "不支持的格式",
    "No ZIP or Excel catalog directly in this folder": "这个文件夹里直接放着的没有 ZIP 或 Excel 目录",
    "Waiting to import": "等待导入",
    "Importing…": "正在导入…",
    "Imported": "已导入",
    "Imported · {note}": "已导入 · {note}",
    "Import failed: {reason}": "导入失败：{reason}",
    "Skipped": "已跳过",
    "Excel · {count} rows": "Excel · {count} 条",
    "Replace existing covers with Excel covers": "用 Excel 封面替换已有封面",
    "Apply to all selected Excel catalogs. Missing covers are always added. Replaced covers go to Recently Deleted.":
        "应用于本次选中的所有 Excel 目录。缺少的封面会自动补上，被替换的旧封面移入「最近删除」。",
    "Processed {done}/{total}": "已处理 {done}/{total}",
    "Covers · {added} added · {replaced} replaced · {kept} kept · {failed} failed":
        "封面 · 补全 {added} 张 · 替换 {replaced} 张 · 保留 {kept} 张 · 失败 {failed} 张",
    "The embedded picture could not be read.": "无法读取内嵌图片。",
    "ZIP · {pages} pages": "ZIP · {pages} 页",
    "Screenshot · {title}": "截图 · {title}",
    "Screenshot": "截图",
    "Select all": "全选",
    "Select none": "全不选",
    "Add files…": "添加文件…",
    "Import selected ({count})": "导入所选（{count}）",
    "Close": "关闭",
    "Which JM number is this file?\n{name}": "这个文件是哪个车牌号？\n{name}",
    "Imported {count} file(s)": "已导入 {count} 个文件",
    "Catalog files": "可导入的文件",
    "All files": "所有文件",
    "Importing {name}…": "正在导入 {name}…",
    "clipboard screenshot": "剪贴板截图",
    "Processed {count} file(s) · {visible} comics shown": "已处理 {count} 个文件 · 当前显示 {visible} 部作品",
    "Import report": "导入报告",
    "No comic pages found": "没有找到漫画页面",
    "Password-protected ZIP": "ZIP 文件有密码保护",
    "Duplicate page paths": "页面路径重复",
    "Page exceeds 128 MB": "页面超过 128 MB",
    "Choose a ZIP, XLSX, PNG, JPEG or WebP file": "请选择 ZIP、XLSX、PNG、JPEG 或 WebP 文件",
    "Confirm JM number": "确认车牌号",
    "Which JM number is this ZIP?\n{name}": "这个 ZIP 是哪个车牌号？\n{name}",
    "A JM number is digits only, such as 350234 or JM350234.": "车牌号只能是数字，例如 350234 或 JM350234。",
    "The first page did not decode. The other pages can still be opened.": "第一页无法解码，其他页面仍可打开。",
    "{key} cover could not be imported: {error}": "{key} 的封面无法导入：{error}",
    "This ZIP changed after preview. Close the preview and add the file again.":
        "预览后 ZIP 已更改。请关闭预览，重新添加这个文件。",
    "The workbook needs a JM number column and at least one row with a JM number": "工作簿需要有「车牌号」（或 JM号、JM number）列，并且至少有一行带车牌号",
    # Screenshots and OCR
    "There is no picture on the clipboard. Copy a listing screenshot first, then click Recognize clipboard screenshot. "
    "You can also press {shortcut} in the main window.":
        "剪贴板里没有图片。先复制一张作品页截图，再点「识别剪贴板截图」，也可以在主窗口按 {shortcut}。",
    "JMFolio is importing. Try again when it finishes.": "JMFolio 正在导入，完成后再试。",
    "Pasting screenshots on Linux needs wl-clipboard (Wayland) or xclip (X11). "
    "Install one of them with your package manager.":
        "在 Linux 上粘贴截图需要 wl-clipboard（Wayland）或 xclip（X11），请用软件包管理器安装其中一个。",
    "Added {key}": "已收录 {key}",
    "recognition to review": "有识别结果待核对",
    "Screenshot import canceled": "已取消导入截图",
    "Screenshot could not be imported": "截图无法导入",
    "{reason}\nJM number (JM is optional):": "{reason}\n车牌号（可省略 JM）：",
    "The file name and the screenshot show different JM numbers.": "文件名和截图里的车牌号不一致。",
    "Confirm the JM number for {name}.": "请确认 {name} 的车牌号。",
    "JMFolio could not tell which JM number this is.": "JMFolio 无法确定是哪个车牌号。",
    "Verify screenshot": "核对截图",
    "The screenshot shows {numbers}. Does it belong to {key}?": "截图里识别出 {numbers}。它属于 {key} 吗？",
    "Choose the cover": "选择封面",
    "Drag a rectangle around the cover first.": "请先拖动鼠标框出封面。",
    "Adjust the rectangle by dragging over the full cover.": "拖动鼠标框住完整的封面，即可调整选框。",
    "Use as cover": "用作封面",
    "No cover": "不要封面",
    "Could not recover the ZIP replacement in {path}.": "无法恢复 {path} 中的 ZIP 替换操作。",
    # Verify and update details
    "Check the {count} selected comics?": "校验所选的 {count} 部作品？",
    "JM details and matching ZIPs will be updated. Old ZIPs go to Recently Deleted. Notes and reading progress are kept.":
        "将更新作品资料和匹配的 JM 版本。替换的 ZIP 会移入「最近删除」，笔记和阅读进度保留。",
    "Checking library · {done} of {total} finished": "正在检查书库 · 已完成 {done}/{total} 部",
    "Library check · {total} comics · {updated} updated · {current} current · {partial} to review · "
    "{failed} failed · {cancelled} canceled":
        "书库检查 · 共 {total} 部 · 已更新 {updated} · 已是最新 {current} · 待核对 {partial} · 失败 {failed} · 已取消 {cancelled}",
    "A library check is already running. See the task list for its progress.": "正在检查书库，进度见任务列表。",
    "Add a comic to this library first.": "请先向当前书库添加作品。",
    "Verifying the details of {count} comics · see the task list": "正在校验 {count} 部作品的信息，进度见任务列表",
    "Verifying the details of {key} · see the task list": "正在校验 {key} 的信息，进度见任务列表",
    "Verify and update selected details ({count})": "校验、更新所选信息（{count}）",
    "Getting the details from JMComic…": "正在从 JM 获取信息…",
    "Recognizing the screenshot…": "正在识别截图…",
    "The details are as they were": "信息没有变化",
    "Updated from JMComic: {fields}": "按 JM 更新：{fields}",
    "The details match JMComic": "作品信息已和 JM 一致",
    "ZIP not checked against JMComic": "ZIP 未完成在线核对",
    "ZIP matches JMComic": "ZIP 已是最新",
    "The JM page list has not changed since the last check": "JM 页面清单与上次一致",
    "Kept imported editions and recorded the JM page list": "已保留导入版本，并记下 JM 页面清单供下次比对",
    "Checking the local ZIP files…": "正在核对本地 ZIP…",
    "Comparing chapters and pages…": "正在比对章节和页面…",
    "Close the reader of {key}, then retry the check.": "请先关闭 {key} 的阅读窗口，再重试校验。",
    "Repaired the JM edition": "已修复 JM 版本的 ZIP",
    "Matched the local edition to JMComic": "本地版本已与 JM 匹配",
    "Updated the JM edition": "已更新 JM 版本的 ZIP",
    "Added a JM edition alongside the imported files": "已另存 JM 版本，原导入版本已保留",
    "The library files changed during the check. Try again.": "校验期间书库文件发生了变化，请重试。",
    "The downloaded ZIP did not pass its page check.": "下载的 ZIP 未通过页面校验。",
    "Missing or damaged editions: {names}": "缺失或损坏的版本：{names}",
    "{reason} · updated from the screenshot: {fields}": "{reason}，按截图更新：{fields}",
    "{reason} · the screenshot gives nothing new": "{reason}，截图里没有新的信息",
    "{reason}, and {problem} · the details are as they were": "{reason}，{problem}，信息没有变化",
    "{count} to review": "{count} 项待核对",
    "Screenshots only": "只按截图",
    "Could not verify the details: {error}": "无法校验信息：{error}",
    "JMComic has no such comic, or it needs a login": "JM 查不到，或需要登录",
    "JMComic has no such comic for this account": "JM 查不到或当前账号不可见",
    "JM features are not available": "JM 功能不可用",
    "JMComic did not respond": "JM 没有响应",
    "JMComic could not be reached": "连不上 JM",
    "this comic has no saved screenshot": "这部作品没有保存的截图",
    "the saved screenshot shows {numbers}": "保存的截图上是 {numbers}",
    "replaced; the old one is in Recently Deleted": "已替换，旧封面在最近删除里",
    "added": "已添加",
    "{field}: {old} → {new}": "{field}：{old} → {new}",
    "{field}: {new}": "{field}：{new}",
    "、": "、",
    "Cancel this check": "取消校验",
    "Verify from screenshots only": "只按截图校验",
    "Task in progress": "还有任务",
    "{key} still has a task running or waiting. Cancel it in the task list first.": "{key} 还有任务在进行或等待，请先在任务列表里取消。",
    "{keys} still have tasks running or waiting. Cancel them in the task list first.": "{keys} 还有任务在进行或等待，请先在任务列表里取消。",
    "Screenshot unavailable": "截图不可用",
    "Review recognition · {key}": "核对识别结果 · {key}",
    "Saved: {value}": "已保存：{value}",
    "Suggested value (editable)": "建议值（可修改）",
    "Tag coverage · saved: {value}": "标签完整度 · 已保存：{value}",
    "Apply this value": "应用此值",
    "Keep saved values": "保留现有内容",
    "Later": "稍后",
    "Apply selected": "应用所选",
    "Kept the saved details of {key}": "已保留 {key} 的现有信息",
    "Choose a field": "请选择字段",
    "Select Apply on each field you want to change.": "请在每个要修改的字段上勾选「应用此值」。",
    "Enter a value": "请输入内容",
    "Enter the text from the screenshot for each selected field.": "请为每个勾选的字段填写截图中的文字。",
    "Details changed": "信息已变更",
    "Open Review recognition again to see the latest values.": "请重新打开「核对识别结果」查看最新内容。",
    "Could not save the changes": "无法保存修改",
    "Updated the details of {key}": "已更新 {key} 的作品信息",
    "The author readings differ or a name could not be verified.": "作者的两次识别结果不一致，或有名字无法确认。",
    "Suggested from the title.": "根据标题推测。",
    "The author text could not be read.": "无法识别作者文字。",
    "unreadable chip": "有标签无法识别",
    "unmatched text": "有文字未对上标签",
    "tag boundaries could not be verified": "无法确认标签边界",
    "Check the tag crop ({note}).": "请核对标签截图（{note}）。",
    "The tag readings differ.": "标签的两次识别结果不一致。",
    "Multiple tag sections were found. Check the listing.": "找到多处标签区域，请核对作品页。",
    "Confirm the JM number for this screenshot.": "请确认这张截图的车牌号。",
    "JMFolio could not read this screenshot.": "无法识别这张截图。",
    "Text recognition is unavailable in this copy of JMFolio. Download it again from the releases page.": "这份 JMFolio 无法使用文字识别。请从发布页重新下载。",
    "Text recognition is unavailable. Run Start JMFolio.cmd to install it.": "文字识别不可用。请运行 Start JMFolio.cmd 安装。",
    "Partial": "部分",
    "All shown": "页面所示全部",
    "Full": "完整",
    # Editing, exporting and deleting
    "Edit details · {key}": "编辑信息 · {key}",
    "Save changes": "保存修改",
    "Comic catalog.xlsx": "漫画目录.xlsx",
    "Catalog": "目录",
    "Export failed": "导出失败",
    "Exported {name}": "已导出 {name}",
    "Close its reader window before moving it to Recently Deleted.": "请先关闭它的阅读窗口，再移到最近删除。",
    "JMFolio kept the comic. Its files are in {path}.": "JMFolio 保留了这部作品，它的文件在 {path}。",
    # Recently Deleted
    "Recently Deleted…": "最近删除…",
    # The task list
    "Task list…": "任务列表…",
    "Task list": "任务列表",
    "{count} items could not be restored. See the task list.": "{count} 项未能还原，请查看任务列表。",
    "Task": "操作",
    "Comic or file": "作品或文件",
    "No tasks yet.": "还没有任务。",
    "Only unfinished and failed": "只看未完成和失败的",
    "Cancel selected": "取消所选",
    "Retry selected": "重试所选",
    "Clear finished": "清除已结束的",
    "Download": "下载",
    "Succeeded": "成功",
    "Failed": "失败",
    "Remove selected": "移除所选",
    "{problem}: {reason}": "{problem}：{reason}",
    "Details: {error}": "详细信息：{error}",
    "{count} tasks selected": "选中了 {count} 个任务",
    "Tasks: {summary}": "任务：{summary}",
    ", ": "，",
    "{count} running": "{count} 个进行中",
    "{count} waiting": "{count} 个等待",
    "{count} failed": "{count} 个出错",
    "{count} finished": "{count} 个已完成",
    "{count} canceled": "{count} 个已取消",
    "Waiting tasks do not start: {reason}": "等待中的任务已暂停：{reason}",
    "Tasks in progress": "还有任务",
    "{count} tasks are still running or waiting. Cancel them and continue?": "还有 {count} 个任务在进行或等待。取消它们并继续吗？",
    "Recently Deleted": "最近删除",
    "Item": "项目",
    "Kind": "类型",
    "Deleted on": "删除日期",
    "Comic": "作品",
    "Edition": "版本",
    "Recently Deleted is empty.": "最近删除里没有东西。",
    "Select every item in Recently Deleted.": "勾选「最近删除」里的所有项目。",
    "Restore": "还原",
    "Select what to restore first": "先选中要还原的项目",
    "Could not restore": "无法还原",
    "Restored {name}": "已还原「{name}」",
    "Restored {count} items": "已还原 {count} 项",
    "Delete permanently…": "彻底删除…",
    "Delete permanently": "彻底删除",
    "Select what to delete first": "先选中要彻底删除的项目",
    "Delete {name} permanently?\n\nIt is removed from the disk and cannot be restored.":
        "彻底删除「{name}」？\n\n它将从磁盘删除，无法还原。",
    "Delete these {count} items permanently?\n{names}\n\nThey are removed from the disk and cannot be restored.":
        "彻底删除这 {count} 项？\n{names}\n\n它们将从磁盘删除，无法还原。",
    "Could not delete": "无法删除",
    "Deleted {name} permanently": "已彻底删除「{name}」",
    "Deleted {count} items permanently": "已彻底删除 {count} 项",
    "{count} could not be deleted": "{count} 项没能删除",
    # Managing files
    "Comic is open": "作品正在阅读",
    "Close the reader of {key} first, then manage its files.": "请先关闭 {key} 的阅读窗口，再管理它的文件。",
    "Manage files · {key}": "管理文件 · {key}",
    "Details": "信息",
    "Modified": "修改日期",
    "Editions ({count})": "版本（{count}）",
    "{pages} pages · {size}": "{pages} 页 · {size}",
    "ZIP missing": "找不到 ZIP",
    "Cover": "封面",
    "No cover yet": "还没有封面",
    "Screenshots ({count})": "截图（{count}）",
    "the cover": "封面",
    "Rename…": "改名…",
    "Move…": "移动…",
    "Replace…": "替换…",
    "Move to Recently Deleted": "移到最近删除",
    "Reading the new ZIP. Please wait.": "正在读取新的 ZIP，请稍候。",
    "Select a file first": "先选中一个文件",
    "Only an edition's ZIP can be renamed": "只有版本的 ZIP 可以改名",
    "A cover stays with its comic. Use Replace… to change it.": "封面不能移到别的作品。要换封面请用「替换…」。",
    "The ZIP is missing. Import the same ZIP again to restore it.": "找不到这个 ZIP。重新导入同一个 ZIP 即可恢复。",
    "To use another screenshot, copy it and click Recognize clipboard screenshot": "要换一张截图，请复制它后点「识别剪贴板截图」",
    "This comic has no cover": "这部作品没有封面",
    "Rename edition": "版本改名",
    "New name for {name}:": "「{name}」的新名字：",
    "Could not rename": "无法改名",
    "Renamed to {name}": "已改名为「{name}」",
    "Move to another comic": "移到别的作品",
    "Move {name} to which JM number?": "把「{name}」移到哪个车牌号？",
    "{key} is not in your library yet. Add it and move the file there?": "书库里还没有 {key}。要新建它并把文件移过去吗？",
    "Could not move the file": "无法移动文件",
    "Moved {name} to {key}": "已把「{name}」移到 {key}",
    "Choose a cover image": "选择封面图片",
    "Images": "图片",
    "Could not use this image": "无法使用这张图片",
    "Could not replace the cover": "无法替换封面",
    "Replaced the cover. The old one is in Recently Deleted.": "已替换封面，旧封面在最近删除里。",
    "Added a cover": "已添加封面",
    "Choose the new ZIP": "选择新的 ZIP",
    "Reading {name}…": "正在读取「{name}」…",
    "Could not use this ZIP": "无法使用这个 ZIP",
    "Could not replace the edition": "无法替换版本",
    "Replaced the edition. The old ZIP is in Recently Deleted.": "已替换版本，旧 ZIP 在最近删除里。",
    "Move {name} to Recently Deleted?\n\nYou can restore it later from Library → Recently Deleted.":
        "把「{name}」移到最近删除？\n\n之后可以在「书库 → 最近删除」里还原。",
    "Could not move to Recently Deleted": "无法移到最近删除",
    "Moved {name} to Recently Deleted": "已把「{name}」移到最近删除",
    "Enter a name for the ZIP.": "请输入 ZIP 的名字。",
    "A file name can't contain {characters}": "文件名不能包含 {characters}",
    "{name} can't be used as a file name. Choose another name.": "「{name}」不能用作文件名，请换一个名字。",
    "This edition is no longer in the library.": "这个版本已经不在书库里了。",
    "This edition's ZIP is missing. Import the same ZIP again first.": "找不到这个版本的 ZIP。请先重新导入同一个 ZIP。",
    "This comic already has a file named {name}.": "这部作品已经有名为「{name}」的文件。",
    "{name} is no longer in this comic's folder.": "「{name}」已经不在这部作品的文件夹里了。",
    "{key} already has this edition.": "{key} 已经有这个版本。",
    "{key} already has this screenshot.": "{key} 已经有这张截图。",
    "{key} is no longer in the library.": "{key} 已经不在书库里了。",
    "{key} has no cover.": "{key} 没有封面。",
    "JMFolio kept the file. It is in {path}.": "JMFolio 保留了这个文件，它在 {path}。",
    "This is the ZIP the edition already has.": "这就是这个版本现在的 ZIP。",
    "{key} already has this ZIP as another edition.": "{key} 的另一个版本已经是这个 ZIP。",
    "JMFolio can't restore this item.": "JMFolio 无法还原这一项。",
    "JMFolio can't delete this item.": "JMFolio 无法删除这一项。",
    "{name} is in use by another program. Close it there, then try again.": "「{name}」正被别的程序使用。请在那里关闭它，再重试。",
    "A file of this item is in use by another program. Close it there, then try again.": "这一项里有文件正被别的程序使用。请在那里关闭它，再重试。",
    "The ZIP at {path} has different contents. Move it aside before restoring.":
        "{path} 里的 ZIP 内容不同。请先移走该文件，再还原。",
    # Reading
    "Not downloaded": "尚未下载",
    "This comic has not been downloaded to this device. Read online?": "这部作品还未下载到本地，是否在线阅读？",
    "This comic is downloading. Read online in the meantime?": "这部作品正在下载，是否先在线阅读？",
    "This comic is queued for download. Read online in the meantime?": "这部作品正在等待下载，是否先在线阅读？",
    "Local file missing": "找不到本地文件",
    "The local file could not be found. Read online?": "找不到本地文件，是否在线阅读？",
    "This comic is only in the cloud. Read online?": "这部作品仅保存在云端，是否在线阅读？",
    "No local file is available. Try reading online?": "本地没有可用文件，是否尝试在线阅读？",
    "Choose edition": "选择版本",
    "{number}. {edition} · {pages} pages": "{number}. {edition} · {pages} 页",
    "No pages": "没有页面",
    "Reimport this archive to rebuild its page list.": "请重新导入这个压缩包以重建页面列表。",
    "Previous": "上一页",
    "Next": "下一页",
    "First": "首页",
    "Last": "末页",
    "Enter a page from 1 to {total}": "请输入 1 到 {total} 之间的页码",
    "Single page": "单页",
    "Scroll": "连续滚动",
    "Zoom": "缩放",
    "Fit to window": "适应窗口",
    "Full screen": "全屏",
    "Exit full screen": "退出全屏",
    "Read online": "在线阅读",
    "{title} · reading online": "{title} · 在线阅读",
    "Reading online · not in your library": "在线阅读，未入库",
    "Checking R2 for {key}…": "正在检查 {key} 的 R2 云端副本…",
    "Loading {key} from R2…": "正在从 R2 加载 {key}…",
    "Loading {key} from JMComic…": "正在从 JMComic 加载 {key}…",
    "Reading {key} from R2.": "正在从 R2 阅读 {key}。",
    "Reading {key} from JMComic.": "正在从 JMComic 阅读 {key}。",
    "Could not open {key} to read online": "没能打开 {key}",
    "Could not read online": "无法在线阅读",
    "JMComic returned an empty page list for {key}. Try again?": "JMComic 返回的 {key} 页面列表为空。要重试吗？",
    "JMComic returned an empty page list. Try again in a moment.": "JMComic 返回的页面列表为空，请稍后再试。",
    "Log in to JMComic and try again?": "登录 JM 账号后重试？",
    "The site did not respond": "网站没有响应",
    "Click here to try again": "点这里重试",
    "The later chapters could not be counted: {reason} Click here to try again.": "后面章节的页数没能读到：{reason} 点这里重试。",
    "Page could not open\n{error}": "页面无法打开\n{error}",
    "Loading page {page}…": "正在加载第 {page} 页…",
    "Page {page} could not open": "第 {page} 页无法打开",
    # JM: search, downloads, login and the connection test
    "Back to library": "返回书库",
    "More results": "更多结果",
    "Search JMComic for “{text}”": "到 JM 搜索「{text}」",
    "Searching JMComic for “{text}”…": "正在 JM 搜索「{text}」…",
    "JMComic results for “{text}”: {shown} of {total}": "JM 搜索结果「{text}」：显示 {shown} 个，共 {total} 个",
    "JMComic results for “{text}”, hidden tags left out: {shown} of {total}":
        "JM 搜索结果「{text}」（已排除屏蔽的标签）：显示 {shown} 个，共 {total} 个",
    "JMComic left out the comics with these hidden tags: {tags}. Rankings and the newest uploads are not filtered.":
        "JM 已排除带这些屏蔽标签的作品：{tags}。今日、本周、本月排行和最新上架不会过滤。",
    "Nothing on JMComic matches “{text}”.": "JM 上没有和「{text}」匹配的作品。",
    "Today's ranking": "今日排行",
    "This week's ranking": "本周排行",
    "This month's ranking": "本月排行",
    "Newest uploads": "最新上架",
    "Refresh": "刷新",
    "Loading {list}…": "正在读取{list}…",
    "{list}: {shown} of {total}": "{list}：显示 {shown} 个，共 {total} 个",
    "JMComic sent nothing for this list. Click Refresh to ask again.": "JM 没有给出这个榜单的内容。点「刷新」再取一次。",
    "The comics viewed most on JMComic today.": "JM 上今天观看最多的作品。",
    "The comics viewed most on JMComic this week.": "JM 上本周观看最多的作品。",
    "The comics viewed most on JMComic this month.": "JM 上本月观看最多的作品。",
    "The comics added to JMComic last.": "JM 上最新上架的作品。",
    "Ask JMComic for this list again.": "向 JM 重新取这个榜单。",
    "Only JMComic's own lists are refreshed. To search again, press Enter in the search box.": "只有榜单可以刷新。要重新搜索，请在搜索框里按回车。",
    "Newest": "最新",
    "Most liked": "最多点赞",
    "Most viewed": "最多观看",
    "Most pictures": "最多图片",
    "Likes {count}": "点赞 {count}",
    "Views {count}": "观看 {count}",
    "On JMComic": "未入库",
    "In library": "已在书库",
    "Show in library": "在书库中查看",
    "Download and add": "下载并添加",
    "Add to library": "添加到书库",
    "Keep this comic in your library without downloading it: its details and cover are saved. Read it online from the library, or download it later.":
        "不下载，只把这部作品的资料和封面存进书库。之后可以在书库里找到它、在线阅读，也可以再下载。",
    "Adding {key} to the library…": "正在把 {key} 添加到书库…",
    "Added {key} to the library without downloading it": "已把 {key} 添加到书库（未下载）",
    "Could not add {key} to the library: {reason}": "未能把 {key} 添加到书库：{reason}",
    "Download locally": "下载到本地书库",
    "Import existing ZIP…": "导入现有 ZIP…",
    "Choose a ZIP to import into {key}": "选择要导入到 {key} 的 ZIP 文件",
    "Try again": "重试",
    "Cancel this download": "取消下载",
    "Loading details…": "正在读取详情…",
    "Loading the cover…": "正在加载封面…",
    "Cover unavailable for now": "封面暂不可用",
    "Chapters": "章节",
    "Downloading…": "下载中…",
    "Downloading · {value}%": "下载中 · {value}%",
    "Saving…": "保存中…",
    "Uploading…": "上传中…",
    "Reading online": "在线阅读",
    "Download failed · Retry": "下载失败 · 重试",
    "Upload failed · Retry": "上传失败 · 重试",
    "{count} downloads in progress or queued": "{count} 个下载进行中或已排队",
    "Waiting to download": "等待下载",
    "In download queue · No. {position}": "已加入下载队列 · 排在第 {position} 位",
    "Download failed": "下载失败",
    "Download canceled": "已取消下载",
    "Waiting, number {position} in line": "等待中，第 {position} 位",
    "Canceling…": "正在取消…",
    "Reading the comic's details…": "正在获取作品信息…",
    "Waiting for page 1 ({seconds} s)": "正在等待第 1 页（已等 {seconds} 秒）",
    "Downloaded {pages} of {total} pages": "已下载 {pages}/{total} 页",
    "Downloaded {pages} pages": "已下载 {pages} 页",
    "Packing the pages…": "正在打包…",
    "Added to the library": "已入库",
    "Removed the {pages} downloaded pages": "已清理下载的 {pages} 页",
    "Temporary files are still in {path}": "临时文件没能清理，还在 {path}",
    ". Nothing was added to the library; downloading again starts from the beginning.": "，本次未入库。重新下载将从头开始。",
    "The comic does not exist, or only logged-in accounts can see it": "作品不存在，或需要登录才能看到",
    "The comic does not exist, or this account cannot see it": "作品不存在或当前账号不可见",
    "Received {received} of {total} pages, then the site stopped responding": "已收到 {received}/{total} 页，之后网站没有响应",
    "Received {received} pages, then the site stopped responding": "已收到 {received} 页，之后网站没有响应",
    "Received {received} of {total} pages; the others did not download, and the reason is not known":
        "已收到 {received}/{total} 页，部分页面未下载，原因未确认",
    "Received {received} pages; the others did not download, and the reason is not known": "已收到 {received} 页，部分页面未下载，原因未确认",
    "The site did not respond while reading the comic's details": "获取作品信息时网站没有响应",
    "The site did not respond while reading the page list": "读取页面列表时网站没有响应",
    "The site did not respond while waiting for page 1": "等待第 1 页时网站没有响应",
    "Log in and try again": "登录后重试",
    "Downloads finished: {added} added, {failed} failed, {cancelled} canceled": "下载结束：入库 {added} 部，失败 {failed} 部，取消 {cancelled} 部",
    "Download complete · Added to library": "下载完成 · 已加入书库",
    "{count} downloads complete": "已完成 {count} 个下载",
    "Added to download queue": "已加入下载队列",
    "{count} downloads queued": "已加入 {count} 个下载任务",
    "Task started": "已加入任务列表",
    "Queue paused": "队列已暂停",
    "{amount} transferred": "已传输 {amount}",
    "Downloading · {pages}/{total} pages": "正在下载 · {pages}/{total} 页",
    "Not enough disk space. Free up space and retry.": "磁盘空间不足，请腾出空间后重试。",
    "View tasks": "查看任务",
    "Uploading to cloud…": "正在上传到云端…",
    "Reading the page list…": "正在获取页面列表…",
    "Queued {count} downloads · skipped {readable} that can be read and {queued} already queued":
        "已加入 {count} 个下载 · 跳过 {readable} 部可阅读的、{queued} 部已在队列里的",
    "Close the reader windows of {keys} first.": "请先关闭 {keys} 的阅读窗口。",
    "{count} comics selected": "选中了 {count} 部作品",
    "{readable} can be read · {missing} without a ZIP · {queued} downloading or waiting":
        "{readable} 部可阅读 · {missing} 部缺 ZIP · {queued} 部在下载或等待",
    "Download the missing ones ({count})": "下载所选缺失作品（{count}）",
    "Export selected to Excel…": "导出所选到 Excel…",
    "Move selected to Recently Deleted": "所选移到最近删除",
    "Move {count} comics to Recently Deleted?\n{keys}\n\nYou can restore them later from Library → Recently Deleted.":
        "把 {count} 部作品移到最近删除？\n{keys}\n\n之后可以在「书库 → 最近删除」里还原。",
    "Moved {count} comics to Recently Deleted": "已把 {count} 部作品移到最近删除",
    "{count} could not be moved": "{count} 部没能移动",
    "Log in to JMComic…": "登录 JM 账号…",
    "Log in to JMComic": "登录 JM 账号",
    "JM account ({name})": "JM 账号（{name}）",
    "Could not check your JM login. Your session was kept.": "暂时无法确认 JM 登录状态，已保留原来的登录信息。",
    "Your JM login expired. Log in again.": "JM 登录已过期，请重新登录。",
    "Log out of JMComic": "退出 JM 登录",
    "JMComic account": "JM 账号",
    "Level": "等级",
    "Experience": "经验",
    "Coins": "金币",
    "Favorites": "收藏",
    "{name} · Lv.{level}": "{name} · Lv.{level}",
    "{exp} of {next}": "{exp} / {next}",
    "{count} of at most {limit}": "{count} / 上限 {limit}",
    "Updated at {time}": "更新于 {time}",
    "Reading from JMComic…": "正在从 JM 读取…",
    "Open on JMComic's website": "在 JM 网站上打开",
    "Daily check-in": "每日签到",
    "This month's check-in": "本月签到",
    "✓ checked in · – missed · ★ bonus day · the boxed day is today on JMComic": "✓ 已签到 · – 漏签 · ★ 加成日 · 带框的是今天（按 JM 的日期）",
    "Mon": "一",
    "Tue": "二",
    "Wed": "三",
    "Thu": "四",
    "Fri": "五",
    "Sat": "六",
    "Sun": "日",
    "Progress: {progress}": "连续签到进度：{progress}",
    "{days} days in a row: {coins} coins and {exp} experience": "连续 {days} 天：金币 {coins}、经验 {exp}",
    "Check in": "签到",
    "Checking in…": "正在签到…",
    "Checked in: {coins} coins and {exp} experience": "签到成功：金币 +{coins}、经验 +{exp}",
    "Checked in": "签到成功",
    "Already checked in today": "今天已经签到过了",
    "The check-in did not work: {reason}": "签到未成功：{reason}",
    "The check-in did not work. Try logging in again or check the network.": "签到未成功，请尝试重新登录或检查网络。",
    "The account request failed. Try logging in again.": "账号请求失败，请尝试重新登录。",
    "Finding JMComic's website…": "正在查找 JM 网站的地址…",
    "Opened your page on JMComic's website in the browser": "已在浏览器中打开 JM 网站上的个人资料",
    "Could not find the address of your page, so JMComic's website opened on its home page":
        "没能找到个人资料页的地址，已打开 JM 网站首页",
    "Could not open JMComic's website: {reason}": "无法打开 JM 网站：{reason}",
    "Read the account's details and this month's check-in from JMComic again.": "向 JM 重新读取账号信息和本月签到。",
    "Open your page on JMComic's website in the browser. The browser logs in to the website on its own.":
        "在浏览器中打开你在 JM 网站上的个人资料。浏览器要单独登录网站。",
    "Check in for today, for its coins and experience. The day is JMComic's, by China's time.":
        "签到今天，领取金币和经验。「今天」按 JM 的日期，也就是北京时间算。",
    "End this JM session. An account and password you chose to remember stay available for the next login.":
        "退出当前 JM 账号。之前勾选记住的账号和密码，下次登录时仍会填好。",
    "Your JMComic account: its level and coins, the daily check-in, its page on the website, and logging out.":
        "你的 JM 账号：等级、金币、每日签到、网站上的个人资料，以及退出登录。",
    "Comments": "查看评论",
    "Comments {count}": "评论 {count}",
    "Read what people say about this comic on JMComic. JMFolio only shows the comments; it does not post any.":
        "看看 JM 上大家对这部作品的评论。JMFolio 只显示评论，不会发评论。",
    "Comments · {key} {title}": "评论 · {key} {title}",
    "Read the comments from JMComic again, from the newest.": "向 JM 重新读取评论，从最新的开始。",
    "Reading comments from JMComic…": "正在从 JM 读取评论…",
    "Could not read the comments: {reason}": "没能读取评论：{reason}",
    "Scroll down for more.": "往下滚动载入更多。",
    "That is every comment.": "已经是全部评论了。",
    "No one has commented on this comic yet.": "这部作品还没有评论。",
    "{total} comments, {shown} shown": "共 {total} 条评论，已显示 {shown} 条",
    "{count} comments": "共 {count} 条评论",
    "(no text)": "（没有文字）",
    "This comment gives the story away. Click to show it.": "这条评论有剧透，点击显示。",
    "Account": "账号",
    "Password": "密码",
    "Log in": "登录",
    "Logging in…": "正在登录…",
    "Enter the account name and the password.": "请输入账号和密码。",
    "Remember account and password": "记住账号和密码",
    "Could not remove the saved login files.": "未能清除保存的登录文件。",
    "Could not read the saved login.": "无法读取已保存的登录信息。",
    "Logged in, but the login files could not be saved in this library.": "登录成功，但未能将账号密码保存在这个书库里。",
    "The new copy is ready. The old login could not be completely removed.": "新副本已保存，旧版记录未能完全清除。",
    "Keep me logged in": "保持登录",
    "Logged in for this session only. {reason}": "此次登录仅在当前窗口有效。{reason}",
    "JMComic did not return a reusable login.": "JM 未返回可保存的登录会话。",
    "Logged in to JMComic as {name}": "已用 {name} 登录 JM",
    "Logged out of JMComic": "已退出 JM 登录",
    "The account name or password was not accepted.": "账号或密码不正确。",
    "JMComic has no comic with this JM number, or only logged-in accounts can see it.":
        "JM 上没有这个车牌号，或者只有登录账号才能看到。",
    "JMComic has no comic with this JM number, or this account may not see it.": "JM 上没有这个车牌号，或者当前账号无权查看。",
    "Could not reach the site. Check the network and try again.": "连不上网站，请检查网络后重试。",
    "Some pages could not be downloaded. Try again later.": "有些页面没能下载，请稍后重试。",
    "Canceled": "已取消",
    "JM features need the jmcomic package, which could not be loaded: {reason}": "JM 功能需要 jmcomic 组件，但它没能加载：{reason}",
    "Test connection…": "测试连接…",
    "JM connection and routes…": "JM 连接与线路设置…",
    "JM connection and routes": "JM 连接与线路设置",
    "Service route": "服务线路",
    "Route settings…": "线路设置…",
    "Route {number}": "线路 {number}",
    "Automatic (recommended)": "自动选择（推荐）",
    "Saved route (unverified)": "已保存的线路（待验证）",
    "Automatic routing": "自动选线",
    "Preferred route": "优先线路",
    "Backup route": "备用线路",
    "Click to view JM connection and routes.": "点击查看 JM 连接状态和线路设置。",
    "View response times, check the connection or choose a preferred route.":
        "查看各条线路的响应时间、检测连接，或选择优先使用的线路。",
    "Automatic uses a working route on this network. If a preferred route fails, another is tried.":
        "自动选择当前网络可用的线路。指定的优先线路无法连接时，会自动尝试其他线路。",
    "Prefer selected route": "优先使用所选线路",
    "Use automatic selection": "恢复自动选择",
    "Try this route first on the next connection. Other routes remain available.":
        "下次连接时先尝试这条线路，如果连接失败会自动尝试其他线路。",
    "Remove the preference and let JMFolio choose a working route.": "取消优先线路，让 JMFolio 自动选择可用线路。",
    "{state} · Next connection: {route}": "{state}　·　下次连接：{route}",
    "Route use": "使用情况",
    "Response time": "响应时间",
    "Selected server: {host}": "所选线路的域名：{host}",
    "Select a route to see its server.": "选中一条线路可查看域名，也可设为优先线路。",
    "In use": "正在使用",
    "In use · Preferred": "正在使用 · 优先",
    "Preferred": "优先使用",
    "Timed out": "连接超时",
    "Slow": "响应较慢",
    "Available": "可用",
    "{ms} ms": "{ms} 毫秒",
    "{host} · {time}": "{host} · {time}",
    "Image loading failed. Select a comic and test again.": "图片加载失败，请选中作品后重新检测。",
    "The choice applies next time you connect. Testing also checks the first image of {key}.":
        "线路设置在下次连接时生效。检测时也会尝试加载 {key} 的第一页。",
    "The choice applies next time you connect. Select a comic before opening this window to test images.":
        "线路设置在下次连接时生效。要检测图片，请先选中一部作品再打开此窗口。",
    "Check routes again": "重新检测线路",
    "JM disconnected": "JM 未连接",
    "JM connected": "JM 已连接",
    "Connecting to JM…": "JM 连接中…",
    "JM connection failed": "JM 连接失败",
    "Open JM connection page": "打开 JM 连接页",
    "Connected as a guest. Log in to JMComic to see your favorites.":
        "当前以访客身份连接。登录 JM 账号后可查看收藏。",
    "JMComic is still connecting. Try this action again once connected.": "正在连接 JMComic，请在连接完成后再试一次。",
    "A JMComic reader is opening. Close it before disconnecting.": "正在打开 JM 在线阅读窗口，请等待窗口打开并关闭它，再断开连接。",
    "Connect to JMComic": "连接 JMComic",
    "18+ content warning": "18+ 内容提示",
    "Continue to JMComic": "继续连接 JMComic",
    "JMComic may contain adult content (18+). Continue only if you are at least 18 and local law allows access.":
        "JMComic 可能包含成人内容（18+）。如果你未满 18 岁，或当地法律不允许访问，请取消。",
    "Connected to JMComic": "已连接 JMComic",
    "Disconnect from JMComic": "断开 JMComic 连接",
    "Retry connection": "重新连接 JMComic",
    "Disconnected from JMComic. Saved login settings have not changed.": "已断开 JMComic 连接。书库里保存的登录设置不变。",
    "Open Explore to connect to JMComic. This does not send a request.": "打开「探索 JMComic」。确认连接后才会访问站点。",
    "Close the JMComic readers before disconnecting.": "请先关闭正在从 JMComic 读取书页的阅读窗口，再断开连接。",
    "JM downloads or checks are still active. Wait for them to finish or cancel them in the task list.":
        "还有 JM 下载或核对任务。请等待任务完成，或在任务列表中取消任务后再断开连接。",
    "Stop using JMComic for now. Your saved login stays in this library.": "停止本次连接。已保存的登录信息仍保留在书库中。",
    "Connect to search JMComic, read online or access your favorites. Local comics are always available.":
        "连接后可以搜索作品、在线阅读或查看收藏。阅读本地漫画无需连接。",
    "JMFolio will contact JMComic directly. A saved login will be checked after connecting.":
        "确认后，JMFolio 会直接访问 JMComic。如果你选择过「保持登录」，连接后会检查登录状态。",
    "Enter a JM number or keywords to search, or choose a list above to browse.":
        "输入 JM 号或关键词，按回车搜索。也可以点击上方的榜单浏览作品。",
    "A saved session is checked only when you connect. Remembering your password lets JMFolio fill it in and retry an expired login once.":
        "手动连接 JMComic 后才会检查登录状态。记住密码可自动填表，已保存的登录状态过期时会尝试重新登录一次。",
    "Connect and check": "连接并核对更新",
    "Connect and download": "连接并下载",
    "Connect and log in": "连接并登录",
    "Connect and read": "连接并在线阅读",
    "Connect and retry": "连接并重试",
    "Connect and search": "连接并搜索",
    "Connect and test": "连接并测试",
    "Connect and view comments": "连接并查看评论",
    "Check {count} comics against JMComic and update matching details and files?":
        "要从 JMComic 核对 {count} 部作品，并更新匹配的资料和文件吗？",
    "Check {key} against JMComic and update matching details and files?":
        "要从 JMComic 核对 {key}，并更新匹配的资料和文件吗？",
    "Download {key} from JMComic?": "要从 JMComic 下载 {key} 吗？",
    "Download {count} comics from JMComic?": "要从 JMComic 下载 {count} 部作品吗？",
    "Connect to JMComic to use your account.": "使用账号功能需要先连接 JMComic。",
    "To read {key} online, connect to JMComic.": "在线阅读 {key} 需要连接 JMComic。",
    "Send this search to JMComic?\n{text}": "要把以下搜索内容发送给 JMComic 吗？\n{text}",
    "Comments on {key} are loaded from JMComic.": "要从 JMComic 加载 {key} 的评论吗？",
    "Some failed downloads or checks need JMComic. Retry all failed tasks?": "部分下载或核对任务需要连接 JMComic。要重试所有失败的任务吗？",
    "Test the JMComic catalog and, if selected, this comic’s images.": "将测试 JMComic 的目录服务。如果选中了一部漫画，还会测试它的图片能否加载。",
    "About JMFolio…": "关于 JMFolio…",
    "About JMFolio": "关于 JMFolio",
    "JMFolio is an open-source project for technical research and discussion, released under the MIT License.":
        "本项目以技术研究与交流为目的，采用 MIT License 开源。",
    "The software is provided “as is”, without warranty of any kind, express or implied. See {file} for the full license and disclaimer.":
        "软件按现状提供，不附带任何明示或暗示的担保。完整许可及免责条款请参阅 {file} 文件。",
    "Connecting to JMComic…": "正在连接 JMComic…",
    "Could not connect to JMComic": "无法连接至 JMComic",
    "Catalog service": "目录服务",
    "Comic images": "漫画图片",
    "Not tested": "未测试",
    "Not tested · select one comic to test its images": "未测试 · 选中一部作品可以测试它的图片",
    "Testing…": "正在测试…",
    "The catalog is reachable": "目录可访问",
    "Images of {key} can be loaded": "{key} 的图片可以读取",
    "Last test: {time}": "最近一次测试：{time}",
    "JMFolio now uses JM component {version}": "JMFolio 已改用 JM 组件 {version}",
    "JM component {version} did not load, so JMFolio keeps the one it had.": "JM 组件 {version} 没能加载，JMFolio 继续用原来的。",
    "JM component {version} is ready. It will be used after disconnecting from JMComic or restarting.":
        "JM 组件 {version} 已准备好，断开 JM 连接后或下次启动时开始使用。",
    "Checking JM service routes…": "正在检测 JM 服务线路…",
    "This route is no longer listed. Check the routes again.": "这条线路已不在列表中，请重新检测线路。",
    "None of the {count} JM routes responded correctly. Check your network or open Route settings to retry.":
        "已检测 {count} 条 JM 线路，均未正常响应。请检查网络，或打开「线路设置」重试。",
    "JM component: {version}": "JM 组件：{version}",
    "JM component: {version} (built in)": "JM 组件：{version}（内置）",
    "Could not update the JM component: {error}": "无法更新 JM 组件：{error}",
    "The JM component could not be installed: {error}": "无法安装 JM 组件：{error}",
    # What buttons do, and why they cannot be used
    "Not available now":
        "现在不能用",
    "This cannot be used right now.":
        "这个按钮现在不能用。",
    "JMFolio is finishing its downloads or opening another window. Try again in a moment.":
        "JMFolio 正在结束下载或打开另一个窗口，请稍后再试。",
    "A check is running.":
        "正在检查，请稍等。",
    "A search is running. Wait for it to finish.":
        "正在搜索，请等它结束。",
    "Type a JM number or keywords in the box first.":
        "请先在搜索框里输入车牌号或关键字。",
    "Every selected comic can already be read, or is downloading or waiting.":
        "选中的作品都已经可以阅读，或者已在下载或等待中。",
    "Results on JMComic are handled one at a time.":
        "JM 上的结果一次只能处理一部。",
    "Add ZIPs, an Excel catalog or listing screenshots to the library. The originals stay where they are.":
        "把 ZIP、Excel 目录或作品页截图加入书库。原件留在原处。",
    "Log in for account-only comics. You can keep your login in this library.":
        "登录后可查看仅账号可见的作品。可在当前书库保持登录。",
    "Check whether JMComic can be reached from this computer.":
        "测试这台电脑能不能连上 JM。",
    "Your own comics. Typing in the box filters them, and nothing goes online.":
        "你自己的作品。在搜索框里输入就筛选，不联网。",
    "Connect to JMComic here, then search or choose a list to browse.":
        "在这里手动连接 JMComic，连接后可以搜索作品或选择榜单。",
    "Search JMComic for what is in the box. A whole JM number looks up that one comic.":
        "到 JM 搜索搜索框里的内容。输入完整的车牌号就直接查这一部。",
    "The order of the results. JMComic does the sorting, so another order searches again.":
        "结果的顺序。排序由 JM 完成，所以换一种会重新搜索。",
    "Tick several comics to act on them together: a click on a comic ticks or unticks it. Without it, hold {key} and click, or hold Shift and click to select a range.":
        "勾选多部作品一起操作：点一部作品就勾选或取消它。不开这个开关时，按住 {key} 点选，或按住 Shift 连选。",
    "Open the reader on this comic, at the page you stopped at.":
        "打开阅读器，从上次读到的那一页继续。",
    "Open the reader on this comic.":
        "打开阅读器读这部作品。",
    "Change this comic's title, author, tags and other details yourself.":
        "手动修改这部作品的标题、作者、标签等信息。",
    "Check this comic's details and local ZIPs against JMComic. Its saved screenshot can supply missing details.":
        "按 JM 核对作品资料和本地 ZIP。JM 取不到时，可用保存的截图核对资料。",
    "This comic's ZIPs, cover and screenshots: rename, move, replace or remove them.":
        "这部作品的 ZIP、封面和截图：改名、移动、替换或移除。",
    "Take this out of the library. It can be put back from Library → Recently Deleted.":
        "把它移出书库。之后可以在「书库 → 最近删除」里还原。",
    "Take the selected comics out of the library. They can be put back from Library → Recently Deleted.":
        "把选中的作品移出书库。之后可以在「书库 → 最近删除」里还原。",
    "Go through what was recognized from the screenshot where it differs from the saved details.":
        "逐项核对截图识别结果和已保存信息不一致的地方。",
    "Download this comic from JMComic to your local library. If you have write access to R2, "
    "you can also choose cloud storage.":
        "从 JMComic 下载这部作品到本地书库。若有 R2 写入权限，也可以选择保存到云端。",
    "Download this comic from JMComic and add it to the library.":
        "从 JM 下载这部作品并加入书库。",
    "Choose a ZIP on this computer. In the preview, click “Import selected” to add it as an edition of this comic.":
        "选择电脑上已有的 ZIP 文件。在预览中点「导入所选」，将它添加为当前作品的一个版本。",
    "Go to this comic in your library.":
        "到书库里查看这部作品。",
    "Stop this download. The pages it has fetched are removed.":
        "停止这次下载，已经下载的页面会被清理。",
    "Stop checking this comic's details.":
        "停止校验这部作品的信息。",
    "Start this again.":
        "重新开始这一项。",
    "Log in to JMComic, then start this again.":
        "先登录 JM 账号，然后重新开始这一项。",
    "Download every selected comic that has no file yet. Those that can be read or are downloading are skipped.":
        "下载选中的作品里还没有文件的那些。已经能读的和正在下载的会跳过。",
    "Check the details and ZIPs of each selected comic, one after another.":
        "逐部核对所选作品的资料和 ZIP。",
    "Write the selected comics to an Excel workbook, with their covers.":
        "把选中的作品导出到 Excel 工作簿，带封面。",
    "Leave JMComic and show your own comics again.":
        "离开 JM，回到你自己的书库。",
    "Show the next page.":
        "显示下一页结果。",
    "Look for a newer JMFolio. It downloads in the background and installs when JMFolio next starts.":
        "检查有没有新版本。新版本在后台下载，下次启动时安装。",
    "The language of the interface. The window opens again in it.":
        "界面的语言。更换后窗口会重新打开。",
    "Light or dark colors, or whichever the system uses.":
        "浅色或深色，或者跟随系统。",
    "Open the task list.":
        "打开任务列表。",
    "Stop asking JMComic, and check the waiting comics from their saved screenshots.":
        "不再向 JM 取信息，改用保存的截图校验还在等待的作品。",
    "Hide the tasks that finished or were canceled.":
        "不显示已完成和已取消的任务。",
    "Stop the ticked tasks that are running or waiting.":
        "停止勾选的、正在进行或等待中的任务。",
    "Start the ticked tasks that failed or were canceled again.":
        "重新开始勾选的、失败或已取消的任务。",
    "Take finished and canceled tasks off this list. Nothing in the library changes.":
        "把已完成和已取消的任务从列表里拿掉，书库不受影响。",
    "Tick a task that is running or waiting first.":
        "请先勾选一个正在进行或等待中的任务。",
    "Tick a task that failed or was canceled first.":
        "请先勾选一个失败或已取消的任务。",
    "Tick a task that is over first: one that finished, failed or was canceled.":
        "请先勾选一个已结束的任务：已完成、失败或已取消的。",
    "Take the ticked tasks that are over off this list, also the ones that failed. Nothing in the library changes.":
        "把勾选的已结束任务从列表里移除，失败的也可以移除。书库不受影响。",
    "No task has finished or been canceled yet.":
        "还没有已完成或已取消的任务。",
    "Close this window.":
        "关闭这个窗口。",
    "Close this window and change nothing.":
        "关闭这个窗口，不做任何改动。",
    "Put the ticked items back where they were, with their details and reading position.":
        "把勾选的项目放回原处，作品信息和阅读进度一起回来。",
    "Delete the ticked items from the disk to free space. This cannot be undone.":
        "把勾选的项目从磁盘上删除，腾出空间。无法还原。",
    "Open the folder in the file manager.":
        "在文件管理器里打开这个文件夹。",
    "Give this edition a name, to choose it by when reading.":
        "给这个版本起个名字，阅读时按名字选版本。",
    "Move this file to another JM number.":
        "把这个文件移到另一个车牌号下面。",
    "Put another picture or ZIP in its place. An edition keeps its name and reading position.":
        "换成另一张图片或另一个 ZIP。版本会保留名字和阅读进度。",
    "Tick every file that can be imported.":
        "勾选所有可以导入的文件。",
    "Untick every file.":
        "取消所有勾选。",
    "Add more files to this list.":
        "再往这个列表里添加文件。",
    "Copy the ticked files into the library. The originals stay where they are.":
        "把勾选的文件复制进书库。原件留在原处。",
    "Tick at least one file that can be imported first, and wait for a running import to finish.":
        "请先勾选至少一个可以导入的文件；有导入在进行时请等它结束。",
    "Save what you changed and close this window.":
        "保存修改并关闭这个窗口。",
    "Go to the first page.":
        "到第一页。",
    "Previous page (↑ or ←).": "上一页（↑ 或 ←）。",
    "Next page (↓ or →).": "下一页（↓ 或 →）。",
    "Go to the last page.":
        "到最后一页。",
    "This is the first page.":
        "已经是第一页了。",
    "This is the last page.":
        "已经是最后一页了。",
    "Show one page at a time.":
        "一次显示一页。",
    "Show the pages one under another and scroll through them.":
        "把页面上下连在一起，滚动着看。",
    "Make the page smaller.":
        "缩小页面。",
    "Make the page larger.":
        "放大页面。",
    "The page cannot get smaller than this.":
        "已经是最小了。",
    "The page cannot get larger than this.":
        "已经是最大了。",
    "Show the whole page in the window.":
        "让整页刚好放进窗口。",
    "Fill the screen with the reader. Shortcut: F11.":
        "让阅读器占满屏幕。快捷键：F11。",
    "Go back to a window. Shortcut: Esc or F11.":
        "回到窗口。快捷键：Esc 或 F11。",
    "This comic is being downloaded into your library.":
        "这部作品正在下载到书库。",
    "This comic is in your library now.":
        "这部作品已经在书库里了。",
    "Send the account name and the password to JMComic.":
        "把账号和密码发给 JM 验证。",
    "Close JMFolio, install the version that was downloaded and open it again.":
        "关闭 JMFolio，安装已下载的新版本，再重新打开。",
    "No newer version has been downloaded yet.":
        "还没有下载好的新版本。",
    "Look for a newer version now.":
        "现在检查有没有新版本。",
    "Open JMFolio's download page in the browser.":
        "在浏览器里打开 JMFolio 的下载页。",
    "Look for a newer version a few seconds after each start.":
        "每次启动几秒后自动检查有没有新版本。",
    "Leave the saved details as they are and drop what was recognized.":
        "保留已保存的信息，丢弃这次识别的结果。",
    "Close this window and decide another time.":
        "先关闭这个窗口，以后再决定。",
    "Save the ticked values in place of the saved ones.":
        "用勾选的值替换已保存的值。",
    "Tick to save this value.":
        "勾选后保存这个值。",
    "Make the marked part of the screenshot this comic's cover.":
        "把截图里框出的部分作为这部作品的封面。",
    "Leave the comic without a cover.":
        "不设封面。",
    "Choose another folder for the library, or the folder of a library you already have.":
        "换一个文件夹放书库，或者选一个已有的书库文件夹。",
    "Close JMFolio without choosing a location.":
        "不选位置，关闭 JMFolio。",
    "Keep the library in this folder and open JMFolio.":
        "把书库放在这个文件夹里，并打开 JMFolio。",
    "Use what you entered.":
        "使用输入的内容。",
    # Dialogs
    "OK": "确定",
    "Cancel": "取消",
    "Enter a whole number.": "请输入整数。",
    "Enter a number from {minimum} to {maximum}.": "请输入 {minimum} 到 {maximum} 之间的数字。",
}
