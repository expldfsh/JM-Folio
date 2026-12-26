<p align="center"><img src="assets/JMFolio-128.png" width="128" height="128" alt="JMFolio icon"></p>
<h1 align="center">JMFolio</h1>
<p align="center">Keep your comics together and pick up where you left off.</p>

<p align="center">
  <a href="https://github.com/expldfsh/JM-Folio/releases"><img alt="Latest public release" src="https://img.shields.io/github/v/release/expldfsh/JM-Folio?label=release"></a>
  <a href="https://github.com/expldfsh/JM-Folio/actions/workflows/build.yml"><img alt="Package builds" src="https://github.com/expldfsh/JM-Folio/actions/workflows/build.yml/badge.svg"></a>
  <a href="https://github.com/expldfsh/JM-Folio/stargazers"><img alt="GitHub stars" src="https://img.shields.io/github/stars/expldfsh/JM-Folio"></a>
  <a href="LICENSE"><img alt="MIT license" src="https://img.shields.io/badge/license-MIT-blue"></a>
</p>

<p align="center"><a href="https://github.com/expldfsh/JM-Folio/releases"><b>Download JMFolio</b></a> · <a href="#start">Getting started</a> · <a href="#examples">Demos</a> · <a href="docs/user-guide.en.md">User guide</a> · <a href="CONTRIBUTING.md#english">Contribute</a> · <a href="README.md">简体中文</a></p>

**JMFolio is an open-source desktop comic reader for Windows, macOS and Linux.**

Import your ZIP or CBZ files, browse covers and tags, and read one page at a time or scroll continuously. Each edition of a book keeps its own reading position.

Local reading needs no account. To use online features, open **Explore JMComic** and click **Connect to JMComic**. Starting JMFolio, switching libraries and opening Explore leave JMComic disconnected.

![My library in JMFolio with six covers on the left and details for After Hours on the right](docs/media/library-en.png)

## What can you do with JMFolio?

| Feature | What you can do |
| --- | --- |
| [Reader](docs/user-guide.en.md#read) | Resume a book, jump to a page or chapter, zoom in or read in full screen. |
| [Library](#library) | Filter by tag, location and status. Back up a reading list to Excel. |
| [Screenshot import](#listing) | Extract a JM number, title and author on your device. |
| [Private cloud library](#cloud) | Connect your own Cloudflare R2 bucket to read on multiple computers. |
| [Online features](#examples) | Manually connect to JMComic to search, read or download. Sign in to manage [favorites](#favorites), follow series and reply to comments. |

<a id="start"></a>

## Download and install

On the [releases page](https://github.com/expldfsh/JM-Folio/releases), match the end of the file name to your system below. Python is included.

| Windows 10+ (x64) | macOS 15+ (Apple silicon) | macOS 15+ (Intel) | Linux x64 (glibc 2.39+) |
| --- | --- | --- | --- |
| `windows-x64-setup.exe` | `macos-arm64.dmg` | `macos-x86_64.dmg` | `linux-x64.tar.gz` |

The first time you open JMFolio, choose a folder for your library. It holds your downloaded ZIPs, reading positions and any login details you choose to save.

- **Have a ZIP or CBZ?** Drop it into the window or choose **Import → Import files…**. On an Intel Mac, use the menu. Tick the file in the preview and click **Import selected**. Double-click the book in **My library** to start reading.
- **Want to read online?** Choose **Explore JMComic → Connect to JMComic**. Once connected, enter a JM number or keywords and press Enter.

[Installation instructions](docs/user-guide.en.md#install) · [Try After Hours (sample ZIP, 6 pages in Japanese)](docs/examples/JM9900000101.zip) · [1.1.0 changes](docs/releases/1.1.0.md#english)

You can read the sample ZIP offline. The sample books, author names, account and JM numbers are fictional. The covers and pages are AI-generated.

<a id="library"></a>

## Organize your collection

- **Pick up where you left off.** Choose **Last read** under **View & sort**. Double-click a local book to resume, choosing an edition if you have more than one.
- **Turn pages with the arrow keys.** In either reading mode, press ↑ or ← for the previous page and ↓ or → for the next.
- **Narrow down the list.** To find Chinese-language books you can read right now, combine the `中文` tag with **Status → Ready** under **Filter**. This also works in the large icon view. Hidden tags stay visible below the search box.
- **Pick at random.** In **My library**, click **Pick at random** to see the details of a book from the current results. Click again for another pick, or open the reader when you’re ready. [How picks work](docs/user-guide.en.md#random)
- **Export comics.** Select books and choose **Library → Export comics…** to save original ZIPs, CBZs with chapters or just the metadata under `Exports/` in your library. [Import and export](docs/user-guide.en.md#exchange)
- **Check for book updates.** After you connect to JMComic, **Library tools → Update all comics from JM…** checks details and matching ZIPs across the entire library, including books hidden by filters or tags. New versions can replace existing files. Review the scope before confirming.

[Tags, editions and files](docs/user-guide.en.md#organize) · [Check for JMFolio updates](docs/user-guide.en.md#help)

## Back up and move your reading list

Moving to a new computer? Choose **Library → Export to Excel…** and import the workbook into your new library. Turn on **Multi-select**, tick the books you want and click **Download the missing ones**. Downloads from JMComic require a manual connection. The demo selects three books. One already has a local copy, so only two enter the queue.

![The Excel import preview, three selected books and two completed downloads](docs/media/excel-en.gif)

The workbook restores catalog entries and cover thumbnails. To keep your own translations, ZIPs, notes and reading positions, [back up the whole library](docs/user-guide.en.md#files).

[Download the sample workbook](docs/examples/field-notes.en.xlsx) · [Export, import and download missing books](docs/user-guide.en.md#excel)

<a id="listing"></a>

## Add a catalog entry from a JMComic listing screenshot

Copy a screenshot of the book's **JMComic listing** with the **JM number, title and author** clearly visible. Choose **Import → Recognize clipboard screenshot**. JMFolio reads the text on your device to fill in the catalog entry. When it recognizes the layout, it can also crop the cover from the screenshot.

![A sample JMComic listing beside the title After Hours, author Mori and cover extracted from it](docs/media/ocr-en.png)

[Download the sample listing screenshot](docs/examples/listing.png) · [Review the recognized details](docs/user-guide.en.md#screenshot)

<a id="cloud"></a>

## Set up a private cloud library (optional)

Connect your own Cloudflare R2 bucket to read the same books on multiple computers. Read directly from the cloud or save a ZIP locally. Each computer keeps its own notes and reading positions. For local use, a folder on your computer is enough. [Set up an R2 library](docs/user-guide.en.md#r2)

**Read online** uses the R2 copy first. If you haven’t set up R2 or it confirms there’s no copy, JMFolio opens the book directly from JMComic when connected. If disconnected, choose **Connect and read** to continue.

<a id="examples"></a>

## Connect to JMComic when you need it

After each launch or library switch, open **Explore JMComic** and click **Connect to JMComic**. Read the prompt and choose whether to continue. Once you confirm, JMFolio checks the site and any saved login. It waits for you to search or choose a list before loading books.

JMFolio selects a service route automatically. Click the JM status at the top right to [check response times, choose a preferred route or troubleshoot images](docs/user-guide.en.md#routes). Opening settings never starts a connection.

If you start an online read, download, comment lookup or book update while disconnected, a prompt explains what needs JMComic. Confirm to connect and continue, or cancel to stay disconnected.

The right side of the tab bar shows your JM connection status on every tab. Once connected, choose **Disconnect from JMComic** there, even in **My library**. Your saved login stays in the library. App updates and R2 use separate settings. [Connection guide](docs/user-guide.en.md#online)

**Select a search result to see these options on the right.**

- **Read online** opens the reader right away. You can still click **Download locally** while reading.
- **Add to library** saves just the listing and cover. Open **My library** later to read it online or download it.
- **Download and add** saves the entire book for offline reading. Keep browsing and click the progress area at the bottom to check the queue.

![Looking up a JM number in Explore JMComic, opening the online reader and turning to page two](docs/media/online-en.gif)

Online demos use simulated data. Some recordings show an earlier version and omit the manual connection step.

Filter keyword results by category, year or month, choose a sort order, or explore weekly picks, series and trending tags. Cover previews and pages read online from JM stay in memory. [Reader controls](docs/user-guide.en.md#read) · [Where files go](docs/user-guide.en.md#files)

<a id="favorites"></a>

## Your JMComic account and favorites

After connecting, click **Log in to JMComic…** at the top right. Open **My favorites** to switch or manage folders. Select an online book and choose **JM account actions…** to save, move or remove a favorite, like a book or follow a series. These actions affect the JM account and leave local files untouched.

<a href="docs/user-guide.en.md#account"><img src="docs/media/favorites-en.png" width="430" alt="Three books in the sample account's My favorites tab"></a>

Click **JM account** to see your level, experience, coins and monthly check-in calendar. Open **My JM activity** for viewing history, followed series and favorite tags. [Sign-in, daily check-in and saved logins](docs/user-guide.en.md#account)

## Contribute to JMFolio

[Report a bug or suggest an improvement](https://github.com/expldfsh/JM-Folio/issues/new/choose). Translations, documentation, tests and code are welcome. Start from **dev** and send regular PRs to **dev**. **main** holds the stable release.

[Contribution guide](CONTRIBUTING.md#english) · [Setup, tests and project structure](docs/development.md) · [Good first issues](https://github.com/expldfsh/JM-Folio/labels/good%20first%20issue)

## Acknowledgements

JM search, account access and page retrieval use [JMComic-Crawler-Python](https://github.com/hect0x7/JMComic-Crawler-Python). On-device text recognition uses [Tesseract](https://github.com/tesseract-ocr/tesseract), [tesserocr](https://github.com/sirfz/tesserocr) and the [tessdata_fast](https://github.com/tesseract-ocr/tessdata_fast) language data.

[openpyxl](https://openpyxl.readthedocs.io/) reads and writes Excel files. [Pillow](https://python-pillow.org/) handles images, [TkinterDnD2](https://github.com/Eliav2/tkinterdnd2) and [TkDnD](https://github.com/petasis/tkdnd) handle file drops, and [Boto3](https://github.com/boto/boto3) connects to R2.

Each package includes the full third-party notices in `licenses/THIRD-PARTY-NOTICES.txt`. [OCR data notice](tessdata/NOTICE.txt) · [Run from source](docs/development.md)

## License

JMFolio is an open-source project for technical research and discussion, released under the [MIT License](LICENSE).

The software is provided “as is”, without warranty of any kind, express or implied. See [LICENSE](LICENSE) for the full license and disclaimer.
