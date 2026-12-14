<p align="center"><img src="assets/JMFolio-128.png" width="128" height="128" alt="JMFolio icon"></p>
<h1 align="center">JMFolio</h1>
<p align="center">For when you remember the number.</p>

<p align="center">
  <a href="https://github.com/expldfsh/JM-Folio/releases"><img alt="Latest public release" src="https://img.shields.io/github/v/release/expldfsh/JM-Folio?label=release"></a>
  <a href="https://github.com/expldfsh/JM-Folio/actions/workflows/build.yml"><img alt="Package builds" src="https://github.com/expldfsh/JM-Folio/actions/workflows/build.yml/badge.svg"></a>
  <a href="https://github.com/expldfsh/JM-Folio/stargazers"><img alt="GitHub stars" src="https://img.shields.io/github/stars/expldfsh/JM-Folio"></a>
  <a href="LICENSE"><img alt="MIT license" src="https://img.shields.io/badge/license-MIT-blue"></a>
</p>

<p align="center"><a href="https://github.com/expldfsh/JM-Folio/releases"><b>Download JMFolio</b></a> · <a href="#start">Getting started</a> · <a href="#examples">Demos</a> · <a href="docs/user-guide.en.md">User guide</a> · <a href="CONTRIBUTING.md#english">Contribute</a> · <a href="README.md">简体中文</a></p>

**JMFolio is a third-party desktop reader and library manager for JMComic.** Search for doujinshi by JM number, read online or download a copy for offline reading.

If you want to come back to a book later, save just the listing and cover. You can also browse your JMComic favorites or import ZIPs you already have. Keep an original and a translation under the same JM number, each with its own reading position.

![My library in JMFolio with six covers on the left and details for After Hours on the right](docs/media/library-en.png)

## What can you do with JMFolio?

| Feature | How it works |
| --- | --- |
| [Search JMComic](#examples) | Look up a JM number, search by keyword or browse new releases and rankings. |
| [Read online](docs/user-guide.en.md#read) | Turn pages or scroll continuously, jump to a chapter and read comments and replies. |
| [Download books](docs/user-guide.en.md#online) | Save a book as you read, queue missing ZIPs in batches and check progress or retry from the bottom of the window. |
| [JM account](#favorites) | Browse favorites folders, check your level and coins, and check in daily. |
| [Import a listing](#listing) | Extract the JM number, title and author locally from a screenshot of a JMComic listing. |
| [Organize your library](#library) | Combine tags, storage and status filters, hide unwanted tags and export a reading list to Excel. |
| [Private cloud library](#cloud) | Connect your own Cloudflare R2 bucket to read the same collection on multiple computers. |

<a id="start"></a>

## Download and install

On the [releases page](https://github.com/expldfsh/JM-Folio/releases), match the end of the file name to your system below. Python is included.

| Windows 10+ (x64) | macOS 15+ (Apple silicon) | macOS 15+ (Intel) | Linux x64 (glibc 2.39+) |
| --- | --- | --- | --- |
| `windows-x64-setup.exe` | `macos-arm64.dmg` | `macos-x86_64.dmg` | `linux-x64.tar.gz` |

The first time you open JMFolio, choose a folder for your library. It holds your downloaded ZIPs, reading positions and any login details you choose to save.

- **Have a JM number?** Look it up in **Explore JMComic** and choose **Read online**.
- **Have a ZIP?** Drop it into the window or choose **Import → Import files…**. On an Intel Mac, use the menu. Tick the ZIP in the preview and click **Import selected**. Double-click the book in **My library** to start reading.

[Installation instructions](docs/user-guide.en.md#install) · [Try After Hours (sample ZIP, 6 pages in Japanese)](docs/examples/JM9900000101.zip) · [1.0.3 changes](docs/releases/1.0.3.md#english)

<a id="examples"></a>

## Search JMComic and read online

Open **Explore JMComic**, type a JM number or keywords and press Enter. Select a result, then choose an action on the right.

- **Read online** opens the reader right away. You can still click **Download to library** while reading.
- **Add to library** saves just the listing and cover. Open **My library** later to read it online or download it.
- **Download and add** saves the entire book for offline reading. Keep browsing and click the progress area at the bottom to check the queue.

![Looking up a JM number in Explore JMComic, opening the online reader and turning to page two](docs/media/online-en.gif)

Search cover previews stay in memory. Closing the reader clears temporary pages fetched from JMComic. ZIPs you downloaded to your library stay there. [Reader controls](docs/user-guide.en.md#read) · [Where files go](docs/user-guide.en.md#files)

<a id="favorites"></a>

## Your JMComic account and favorites

Click **Log in to JMComic…** at the top right. In **My favorites**, switch between folders, sort by date added or last updated, and pick a book to read online or download. To add or remove a favorite, visit the JMComic website.

<a href="docs/user-guide.en.md#account"><img src="docs/media/favorites-en.png" width="430" alt="Three books in the sample account's My favorites tab"></a>

Click **JM account** to see your level, experience, coins and monthly check-in calendar. [Sign-in, daily check-in and saved logins](docs/user-guide.en.md#account)

<a id="listing"></a>

## Add a catalog entry from a JMComic listing screenshot

Copy a screenshot of the book's **JMComic listing** with the **JM number, title and author** clearly visible. Choose **Import → Recognize clipboard screenshot**. JMFolio reads the text on your device to fill in the catalog entry. When it recognizes the layout, it can also crop the cover from the screenshot.

![A sample JMComic listing beside the title After Hours, author Mori and cover extracted from it](docs/media/ocr-en.png)

[Download the sample listing screenshot](docs/examples/listing.png) · [Review the recognized details](docs/user-guide.en.md#screenshot)

<a id="library"></a>

## Organize your collection

- **Pick up where you left off.** Choose **Last read** under **View & sort**. Double-click a local book to resume, choosing an edition if you have more than one.
- **Narrow down the list.** To find Chinese-language books you can read right now, combine the `中文` tag with **Status → Ready** under **Filter**. This also works in the large icon view. Hidden tags stay visible below the search box.
- **Check for updates on JMComic.** **Library tools → Update all comics from JM…** checks details and matching ZIPs across the entire library, including books hidden by filters or tags. New versions can replace existing files. Review the scope before confirming.

[Tags, editions and files](docs/user-guide.en.md#organize) · [Check for JMFolio updates](docs/user-guide.en.md#help)

## Back up a reading list and download missing books

Moving to a new computer? Choose **Library → Export to Excel…** and import the workbook into your new library. Turn on **Multi-select**, tick the books you want and click **Download the missing ones**. The demo selects three books. One already has a local copy, so only two enter the queue.

![The Excel import preview, three selected books and two completed downloads](docs/media/excel-en.gif)

The workbook restores catalog entries and cover thumbnails. To keep your own translations, ZIPs, notes and reading positions, [back up the whole library](docs/user-guide.en.md#files).

[Download the sample workbook](docs/examples/field-notes.en.xlsx) · [Export, import and download missing books](docs/user-guide.en.md#excel)

<a id="cloud"></a>

## Set up a private cloud library (optional)

Connect your own Cloudflare R2 bucket to read the same books on multiple computers. Read directly from the cloud or save a ZIP locally. Each computer keeps its own notes and reading positions. For local use, a folder on your computer is enough. [Set up an R2 library](docs/user-guide.en.md#r2)

## Contribute to JMFolio

[Report a bug or suggest an improvement](https://github.com/expldfsh/JM-Folio/issues/new/choose). Translations, documentation, tests and code are welcome. Start from **dev** and send regular PRs to **dev**. **main** holds the stable release.

[Contribution guide](CONTRIBUTING.md#english) · [Setup, tests and project structure](docs/development.md) · [Good first issues](https://github.com/expldfsh/JM-Folio/labels/good%20first%20issue)

## About JMFolio

JMFolio is an independent open-source project with no official affiliation with JMComic. Online features rely on JMComic's services. The project does not host or distribute books from JMComic. Please follow local laws and the terms of the services you use.

The screenshots and recordings show JMFolio in use. You can read the sample ZIP offline and import the listing screenshot or workbook. The books, author names, account and JM numbers are fictional. The cover art and pages are AI-generated. The online demos use simulated data. To try a real download, choose a book you can access on JMComic.

## Acknowledgements

JM search, account access and page retrieval use [JMComic-Crawler-Python](https://github.com/hect0x7/JMComic-Crawler-Python). On-device text recognition uses [Tesseract](https://github.com/tesseract-ocr/tesseract), [tesserocr](https://github.com/sirfz/tesserocr) and the [tessdata_fast](https://github.com/tesseract-ocr/tessdata_fast) language data.

[openpyxl](https://openpyxl.readthedocs.io/) reads and writes Excel files. [Pillow](https://python-pillow.org/) handles images, [TkinterDnD2](https://github.com/Eliav2/tkinterdnd2) and [TkDnD](https://github.com/petasis/tkdnd) handle file drops, and [Boto3](https://github.com/boto/boto3) connects to R2.

JMFolio is released under the MIT license. Each package includes the full third-party notices in `licenses/THIRD-PARTY-NOTICES.txt`. [License](LICENSE) · [OCR data notice](tessdata/NOTICE.txt) · [Run from source](docs/development.md)
