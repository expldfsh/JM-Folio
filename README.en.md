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

JMFolio is a desktop comic library organized by JM number. Import your ZIPs, fill in book details from a screenshot, or search JMComic to read online and download. Your books, reading progress and any login you choose to remember live in the library folder you select.

![JMFolio showing six covers on the left and details for After Hours on the right](docs/media/library-en.png)

## Using the library in 1.0.3

- **Find a book.** Open **Filter** in any view to combine storage, status and tags. **View & sort** switches between the list, cards and large icons. Hidden tags remain visible below the search box.
- **Resume reading.** Double-click to open a local book or choose an edition. If the file is unavailable, press Enter to accept online reading, or click **Read online** in the details to skip the prompt.
- **Follow downloads.** The button and footer show progress immediately. Click the footer to inspect or retry tasks. To check book details and matching files, choose **Library tools → Update all comics from JM…**.

[Full 1.0.3 release notes](docs/releases/1.0.3.md#english)

<a id="start"></a>

## Getting started

On the [releases page](https://github.com/expldfsh/JM-Folio/releases), match the end of the file name to your computer. For example, the Windows installer ends in `-windows-x64-setup.exe`. Each download includes Python.

| Windows 10+ (x64) | macOS 15+ (Apple silicon) | macOS 15+ (Intel) | Linux x64 (glibc 2.39+) |
| --- | --- | --- | --- |
| `windows-x64-setup.exe` | `macos-arm64.dmg` | `macos-x86_64.dmg` | `linux-x64.tar.gz` |

1. Open JMFolio and choose a folder for your library.
2. Drop a comic ZIP into the window, tick it in the preview, then click **Import selected**. You can also click **Import → Import files…**. Use that button on an Intel Mac. [Read After Hours (6 pages in Japanese)](docs/examples/JM9900000101.zip)
3. Select the book in **My library** and click **Read**. Next time it opens on the page you left. [Installation instructions](docs/user-guide.en.md#install)

<a id="examples"></a>

## Add a book from a screenshot

Copy a listing screenshot and click **Import → Recognize clipboard screenshot**. JMFolio reads the JM number, title and other details on your device. Here it recognized the title *After Hours* and the author Mori, then cropped the cover from the left side of the screenshot.

![The sample listing beside the cover and details JMFolio read from it](docs/media/ocr-en.png)

[Download the sample screenshot](docs/examples/listing.png) · [Read and review the details](docs/user-guide.en.md#screenshot)

## Read online

In **Explore JMComic**, search by JM number or keyword, select a result and click **Read online**. To keep the whole book, click **Download to library** in the reader. To keep a book for later without downloading it, click **Add to library**: you can find it in your library and read it online from there. Search cover previews stay in memory. Closing the reader clears the temporary pages fetched from JM. [Reader controls](docs/user-guide.en.md#read) · [Where files go](docs/user-guide.en.md#files)

![Opening a search result in the online reader and turning from page one to page two](docs/media/online-en.gif)

## Back up a reading list with Excel

Export an Excel catalog from the **Library** menu, then drop it into JMFolio on another computer. Tick the books you want and click **Download the missing ones**. Here the catalog has three books and the new library already has one, so only two downloads enter the queue. Back up the entire library if you want to keep specific ZIPs or reading positions.

![Importing the three-book catalog, selecting the books and seeing two completed downloads](docs/media/excel-en.gif)

[Download the sample catalog](docs/examples/field-notes.en.xlsx) · [Export, import and download missing books](docs/user-guide.en.md#excel)

## Account and library

- **Favorites and check-in.** Sign in to browse your JM favorites, read a book or download it. Click **JM account** to see your level, experience, coins and monthly check-in calendar. Select both **Keep me logged in** and **Remember account and password** to let JMFolio try signing you back in once if your session has expired when you reopen the library. [Account and favorites guide](docs/user-guide.en.md#account)
- **Reading and organizing.** Filter by tags or hide the tags you do not want to see, keep multiple editions and jump to a page or chapter. Open a book's comments and replies from its details or the reader. [Organize your library](docs/user-guide.en.md#organize) · [Read and view comments](docs/user-guide.en.md#read)
- **Your own cloud library (optional).** If you manage your own cloud storage, connect a Cloudflare R2 bucket to share ZIPs across computers. A folder on your computer is enough for local reading. [Set up an R2 library](docs/user-guide.en.md#r2)

<a href="docs/user-guide.en.md#account"><img src="docs/media/favorites-en.png" width="430" alt="My favorites showing three books in the sample account"></a>

[Account and check-in calendar](docs/user-guide.en.md#account) · [Verify and update books](docs/user-guide.en.md#organize) · [Check for app updates](docs/user-guide.en.md#help)

All screenshots and animations show the running app. You can read the sample ZIP offline and import the screenshot or workbook. The books, author names, account and JM numbers are fictional. The cover art and comic pages are AI-generated. The online demos use simulated responses. To try a real download, use a book you can access on JM.

## Contributing

[Report a bug or suggest an improvement](https://github.com/expldfsh/JM-Folio/issues/new/choose). Translations, documentation, tests and code are welcome. Start from **dev** and send regular PRs to **dev**. **main** holds the stable release.

[Contribution guide](CONTRIBUTING.md#english) · [Setup, tests and project structure](docs/development.md) · [Good first issues](https://github.com/expldfsh/JM-Folio/labels/good%20first%20issue)

## Acknowledgements

JM search, account access and page retrieval use [JMComic-Crawler-Python](https://github.com/hect0x7/JMComic-Crawler-Python). On-device text recognition uses [Tesseract](https://github.com/tesseract-ocr/tesseract), [tesserocr](https://github.com/sirfz/tesserocr) and the [tessdata_fast](https://github.com/tesseract-ocr/tessdata_fast) language data.

[openpyxl](https://openpyxl.readthedocs.io/) reads and writes Excel files. [Pillow](https://python-pillow.org/) handles images, [TkinterDnD2](https://github.com/Eliav2/tkinterdnd2) and [TkDnD](https://github.com/petasis/tkdnd) handle file drops, and [Boto3](https://github.com/boto/boto3) connects to R2.

JMFolio is released under the MIT license. Each package includes the full third-party notices in `licenses/THIRD-PARTY-NOTICES.txt`. [License](LICENSE) · [OCR data notice](tessdata/NOTICE.txt) · [Run from source](docs/development.md)
