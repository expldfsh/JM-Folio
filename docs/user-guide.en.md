# JMFolio user guide

[Home](../README.en.md) · [简体中文](user-guide.md)

JMFolio is an [open-source desktop comic reader](../README.en.md#license). Choose a library folder and [import a ZIP or CBZ](#import) to read offline. A JM number groups editions of a book in your library.

**Online features require a manual connection.** Choose **Explore JMComic → Connect to JMComic**. Starting JMFolio, switching libraries and opening Explore leave JMComic disconnected. [When does JMFolio go online?](#online)

[Install](#install) · [Import files](#import) · [Search and download](#online) · [Read and view comments](#read) · [Account and favorites](#account) · [Listing screenshots](#screenshot) · [Excel catalogs](#excel) · [Organize the library](#organize) · [Files and backups](#files) · [R2 cloud library](#r2) · [Updates and troubleshooting](#help)

<a id="install"></a>

## Install JMFolio and open your first comic

Get the file for your computer from [GitHub Releases](https://github.com/expldfsh/JM-Folio/releases). Each file name starts with JMFolio and the version number. Match the ending in the table below. Python is included.

| Computer | File name ends in | How to open it |
| --- | --- | --- |
| Windows 10 or later, x64 | `windows-x64-setup.exe` | Run the installer. The default is a folder you own. Desktop and Start menu shortcuts are unchecked by default. For the portable version, extract `windows-x64.zip` and run `JMFolio.exe`. |
| macOS 15 or later, Apple silicon | `macos-arm64.dmg` | Open the disk image, drag the **whole JMFolio folder** into Applications, then open the app inside it. |
| macOS 15 or later, Intel | `macos-x86_64.dmg` | Follow the same steps. Check the chip under Apple menu → About This Mac. If using the ZIP, put the app inside a writable folder of its own. |
| Linux x64, glibc 2.39 or later | `linux-x64.tar.gz` | Extract and run `JMFolio/JMFolio`. The interface uses the system's Fontconfig, FreeType and Expat. Opening links requires `xdg-open` or `gio`. Run `./JMFolio --install-launcher` in the program folder to create `JMFolio.desktop` there. To add it to your menu, name its directory, for example `./JMFolio --install-launcher "$HOME/.local/share/applications"`. |

If your system asks about the app on first launch, make sure you downloaded your copy from this project's release page. On Windows, SmartScreen shows launch options under **More info**. On macOS, after trying to open the app, look in **System Settings → Privacy & Security**. [Apple's guide to opening apps](https://support.apple.com/en-us/102445)

On first launch, check the folder and available space in **Choose a location**. Click **Use this location** or **Change…** to pick another folder.

- **Find a book on JMComic.** Choose **Explore JMComic → Connect to JMComic**, enter a JM number or keywords and press Enter. Select a result and click **Read online**.
- **Read a local ZIP or CBZ.** Drag the file into the window or click **Import → Import files…**. On an Intel Mac, use the menu. Select the file in the preview, click **Import selected** and double-click the book in **My library**. That edition will reopen where you left off.

To try the reader offline, open the [After Hours sample ZIP (6 pages in Japanese)](examples/JM9900000101.zip), click **Download raw file** on GitHub and import it. The sample JM number is fictional. Use a real JM number for online searches.

![The first-launch folder picker showing the library location and available space](media/first-library-en.png)

<a id="import"></a>

## Import files

Drop ZIPs, CBZs, Excel catalogs and JMComic listing screenshots together. The preview shows comic numbers and page counts, catalog row counts, screenshot details or the reason a file could not be read. You can drop more files into the open preview. Dropping a folder picks up ZIPs, CBZs and Excel catalogs directly inside it.

- **Missing or conflicting numbers.** The preview looks for a title, authors, chapter and JM number in embedded metadata. If the number conflicts with the filename or selected book, double-click the row to confirm where it belongs. Importing into an existing book fills empty fields. You can also supply a number manually.
- **Several editions for one book.** Different versions can share a JM number. Each keeps its own reading position. The preview marks editions you already have.
- **Original files.** JMFolio copies the selected files into the library. Your originals stay where they were.

<a id="exchange"></a>

### Export comics or metadata

Select one or more books in **My library** and choose **Library → Export comics…**. When there are several local editions, JMFolio uses the most recently read one. You can export metadata without a local copy or a JM connection.

- **Keep the original archive.** Select **Original ZIP, unchanged** for an exact copy, including any extra files in the archive.
- **Read in another app.** Select **CBZ with ComicInfo.xml** to export ordered pages with their chapter boundaries.
- **Organize metadata.** Choose any of `ComicInfo.xml`, `metadata.opf`, `meta_jm.json` and `meta_jm.yml`. Include a local cover if available. Generated metadata excludes notes, reading positions and login details.

Each book gets a new folder under `Exports/` in the current library. Exporting twice keeps both copies. To keep personal settings and reading positions, [back up the entire library](#files).

<a id="online"></a>

## Connect to JMComic manually

1. Open **Explore JMComic**, or click **Open JM connection page** at the top right. Opening the page leaves JMComic disconnected.
2. Click **Connect to JMComic** and read the 18+ warning. If you meet the requirements and want to proceed, choose **Continue to JMComic**. JMFolio checks the site and then checks any saved session according to your [login settings](#account). You can connect without an account. If the connection fails, choose **Retry connection** or return to **My library** to read a local file.
3. Once you see **JM connected** on the right of the tab bar, enter a JM number or keywords and press Enter, or choose a list. Connecting alone loads no books.

**Check the connection.** The right side of the tab bar always shows the JM connection status. Gray means **JM disconnected**, amber means **Connecting to JM…**, green means **JM connected** and red means **JM connection failed**. Hover over the status to see whether you are a guest or signed in, or to see why the connection failed.

<a id="routes"></a>

### Choose and check routes

Click the JM status at the top right or choose **Library tools → JM connection and routes…**. Viewing the settings and choosing a route never start a connection.

- **Automatic (recommended).** After you confirm, JMFolio first tries the last working service route for this library. On first use or if that route fails, it compares valid replies from several servers and favors a quick response. It does not look up your location.
- **Prefer a route.** Choose a service route in **Explore JMComic** or select a row in settings to see the server name and click **Prefer selected route**. The change applies on your next connection. Current downloads and readers continue uninterrupted. If your preferred route fails, JMFolio tries a backup. Choose **Use automatic selection** to clear the preference.
- **Check response times.** While disconnected, click **Connect and test** and review the 18+ prompt. While connected, click **Check routes again**. The table shows response times and status. **Not tested** means that route has not been checked yet. Retesting does not force a change to the active session.
- **Search works but images fail.** Images use separate servers with automatic retries. Select a comic in your library or search results before opening settings and running a test. JMFolio checks the catalog and that book’s first image separately. The image test uses the library’s temporary folder and cleans up afterwards.

Only the preferred and last working service routes are saved in this library’s `settings.json`. Response times, failures and image routes stay in memory.

### Connecting and disconnecting from the library

**Starting from the library.** While disconnected, a JM search, online read, comment lookup, download, book update or connection test opens a prompt explaining what needs JMComic. For example, **Connect and read** continues opening the selected comic after connecting. Choose **Cancel** to stay disconnected. ZIP import, screenshot recognition, local filtering and local reading all work without JMComic.

**Disconnecting and reconnecting.** The 18+ warning appears each time you reconnect or retry a failed connection. It stays out of the way while connected. Choose **Disconnect from JMComic** next to the status in **My library**, **Explore JMComic** or **My favorites**. Close any JM online readers first. Let queued or active JM downloads and checks finish, or cancel them in **Library → Task list…**. Disconnecting clears the online results and keeps your library and saved login. Connect manually after each restart or library switch.

**Other connections.** [App updates](#help) and [R2](#r2) use separate settings. An enabled startup update check and a configured R2 refresh can still run while JM is disconnected. Some earlier recordings below omit the manual connection step.

### Search, read online and download

- **Search your library.** In **My library**, filter by title, author, tag or JM number as you type. If nothing matches, you can send the same search to JMComic.
- **Search JMComic.** Once connected, enter a JM number or keywords, then press Enter or click **Search JMComic**. Open **Search filters…** for category, subcategory, year and month. Choose **Oldest first** or sort by likes, views or image count. A JM number opens a single book regardless of keyword filters.
- **Browse by category.** For keyword searches, category filters apply to each page returned by JM. If a page has no matches, continue to the next one when available. Open **Categories & tags** to browse by category or trending tag directly.
- **Browse updates.** Choose new or updated books, daily, weekly and monthly rankings, weekly picks or series. **Random picks** gets a batch from JM. To pick one of your own books instead, use the random selection in **My library** after filtering.

Select a book to see its details and cover. Choose an action based on what you want to keep.

| Goal | Button | What JMFolio saves |
| --- | --- | --- |
| Read now | Read online | Pages read from JM stay in memory. Click **Download locally** while reading to keep the whole book. |
| Save for later | Add to library | The listing and cover. Return to **My library** to read online or download the book. |
| Read offline | Download and add | The full ZIP and catalog entry once the download passes verification. |

**Add to library** leaves your [JMComic favorites](#account) unchanged. Cover previews in search results, rankings and favorites stay in memory.

**Already have a library entry but no file?** In the details panel, click **Download locally** to get the comic from JMComic. If the ZIP or CBZ is already on your computer, click **Import existing ZIP or CBZ…**, choose the file, then click **Import selected** in the preview. This adds the file as an edition of the selected comic.

**Where is my download?** The bottom of the window confirms when you queue a comic. Select it to see its place in the queue, the pages downloaded and the percentage. While waiting for page one or packing the ZIP, JMFolio shows the current step. You can switch tabs and still see the active download and how many tasks are waiting. In the online reader, the download button shows progress and lets you retry a failed download.

**View or cancel tasks.** Click the progress area or open **Library → Task list…**. New downloads leave this window closed. Closing it lets downloads continue, and JMFolio remembers its size and position. Only a complete, checked book is added. A canceled task reports how many partial pages were cleared. If pages are missing, the connection fails or the disk fills up, the failure or pause stays visible at the bottom. Click it to see the reason, fix the problem and select **Try again**.

**Retry missing pages.** After an interrupted download, the task details show how many pages are available for reuse. **Retry missing pages** reuses verified pages that still match and fetches damaged or missing ones. Removing the task, disconnecting from JM, switching accounts or closing the library clears the partial download.

In **Library → Download settings…**, choose the number of simultaneous requests and optionally enter allowed image extensions, such as `JPG, PNG, WebP`. Leave the list blank to accept all formats. If the list excludes a page, the download stops to prevent saving an incomplete book.

<a id="read"></a>

## Read a comic and view its comments

Select one book in **My library**. The orange button at the top opens the book, resumes at the saved page or starts **Read online**. If you have several local editions, choose one using its page count and saved position.

**Read online** checks R2 first. If you haven’t set up R2 or it confirms there’s no copy, JMFolio opens the book directly from JMComic when connected. If disconnected, read the 18+ notice and choose **Connect and read** to continue. The status bar shows which source JMFolio is checking or loading.

Double-clicking a book or pressing Enter looks for a local ZIP first. If it’s missing, JMFolio asks whether to read online. When JMComic is the only option and you’re disconnected, the connection prompt also names the book. Press Esc to cancel. To keep a local copy, use **Download locally** for JMComic or **Save to this device** for R2.

- **Turn or jump to a page.** In either mode, press ↑ or ← for the previous page and ↓ or → for the next. Hold an arrow to keep turning pages. In scroll mode, Page Up and Page Down move one screen at a time. Home and End jump to the first and last pages. Enter a page number for the book or the current chapter and press Enter to jump. While editing a page number or choosing a chapter, the arrow keys stay in that control.
- **Zoom and resume.** Use Ctrl with plus or minus (Command on Mac). **Fit to window** restores the fit, F11 opens full screen and Esc leaves it. Local editions remember their reading positions individually. JM online reading preloads a few pages. Save that book in the same session to continue from the page you reached.
- **Comments.** Use **Comments** from the details panel or reader toolbar. Public comments need a JMComic connection but no account. Scroll to load more, read replies below their parent comment, and click a spoiler to reveal it. You can copy text, refresh or retry a failed page. Sign in to post publicly, reply or delete comments identified as yours. Check the account and text before posting.

![Two sample comments, with a reply below the first and the second hidden as a spoiler](media/comments-en.png)

<a id="account"></a>

## JMComic account, favorites and daily check-in

1. Choose **Explore JMComic → Connect to JMComic**, then click **Log in to JMComic…** at the top right. With **Keep me logged in** selected, JMFolio checks the saved session only when you manually connect again. If it has expired and the library remembers the password for that account, JMFolio tries to sign you back in once. If the password is missing or the attempt fails, click **Log in again…** at the top right. A network error during the check leaves your saved session in place.
2. Open **My favorites** next to **Explore JMComic**. Pick a favorites folder or sort by when you added a book or when it was updated. Scroll to fetch more, or choose **Load all** and **Stop loading**. The search box filters the favorites already loaded.
3. Select a favorite to read it online or download it. If loading a favorites page is interrupted, entries you already see can still be queued by JM number. Retry the page with **Load the rest**. If JM rejects a request, use the sign-in option when prompted. Use **Manage JM folders…** to create and rename folders or delete empty ones.
4. Select a comic in Explore or Favorites and open **JM account actions…** to save, move or remove a favorite, like a comic or track a series. If JM confirms the favorite but the move is uncertain, check the folder and move the favorite if necessary. Removing a favorite keeps your local copy.
5. Click **JM account (your name)** to see your level, experience, coins and calendar. Choose **Check in** for today, based on Beijing time. Select a missed date in the current month to make up a check-in. Review the prompt first as JM may charge your account.
6. Open **My JM activity** for your profile, viewing history, tracked series and favorite tags. Removing a JM history entry keeps your local reading position.

If a request times out, refresh and check the result before submitting again. JMFolio does not automatically resend a comment, like or check-in after a timeout. If your login has expired, choose **Log in again…**.

<img src="media/favorites-en.png" width="510" alt="Three sample books in My favorites"> <img src="media/account-en.png" width="263" alt="The sample account details, check-in calendar and Check in button">

**Will JMFolio sign me back in after I log out?** Disconnecting keeps your saved login. Logging out in the account window clears the session and keeps you signed out the next time you connect. On its own, **Remember account and password** fills in both fields and waits for you to click **Log in**.

**Where are my account and password saved?** Select **Remember account and password** and sign in once. JMFolio encrypts both fields in `.jm-login.enc` and generates a key in `.jm-login.key`. Both files live in the selected library on Windows, macOS and Linux. Clear the checkbox to delete both files from this copy of the library.

**A copy of the entire library can fill in the password too.** Keep backups private. Before sharing a library, log out of JM, clear the remembered login and check `Connections/` for personal R2 connections. Existing backups keep their own copies.

<a id="screenshot"></a>

## Import a catalog entry from a JMComic listing screenshot

Capture the **JMComic listing** with the **JM number, title and author** clearly visible. Include the cover if possible. JMFolio reads the text locally using OCR and uses the JM number to create an entry or fill in missing details. It can also crop the cover when it recognizes the layout.

1. **Import the listing screenshot.** Copy it and choose **Import → Recognize clipboard screenshot**, or press Ctrl+V in the main window (Command+V on Mac). For a saved PNG, JPEG or WebP, choose **Import → Import files…**, tick the file and click **Import selected**.
2. **Confirm the JM number.** If prompted, check the number against the listing or enter it manually. When importing a file, you can also double-click the screenshot's row in the preview to correct the number.
3. **Review the details.** Find the JM number in **My library**. If **Review recognition** appears, open it to check each field. The screenshot adds catalog details only. Choose **Read online** or **Download locally** to read the book. To check the details and existing files online, choose **Update details… → Check for updates on JM**.

![The sample listing beside the recognized title After Hours, author Mori and page count of six](media/ocr-en.png)

Try it with the [sample listing screenshot](examples/listing.png). On Linux, pasting images requires `wl-clipboard` on Wayland or `xclip` on X11. Importing a saved screenshot also works.

The tags on this screenshot need a second look. **Review recognition** shows the original text alongside the saved tag and a suggested reading. Edit and apply the suggestion, or keep the tag you already have.

![Reviewing the saved Romance tag alongside the suggested tags Romance and Office from the screenshot](media/review-en.png)

<a id="excel"></a>

## Export and import an Excel catalog

Choose **Library → Export to Excel…** for your whole catalog. For a subset, turn on **Multi-select**, tick the books and use the Excel export button in the side panel. The workbook includes cover thumbnails. Its column headings follow the interface language, and JMFolio reads catalogs exported in either language.

To bring your reading list to another computer, follow these steps.

1. Drop the `.xlsx` into the new library. Review it and click **Import selected**. Missing covers are filled in by default. To use the workbook's covers throughout this batch, select **Replace existing covers with Excel covers**. Replaced covers go to Recently Deleted.
2. In **My library**, turn on **Multi-select**, tick the books you want and click **Download the missing ones**. For JM downloads, connect manually or choose **Connect and download** when prompted. For example, if one of three books already has a readable ZIP, only the other two need downloading. Click the progress area at the bottom to see both tasks.
3. You can retrieve books on demand while the source still has them and your account can access them. To keep a personal translation, a specific ZIP, your notes or reading positions, [back up the entire library](#files).

![The exported worksheet, import preview, selected books and two completed downloads](media/excel-en.gif)

Try importing the [sample ZIP](examples/JM9900000101.zip) before the workbook. One of the three books will have a file and the other two will have catalog entries. The numbers are fictional and the animation uses simulated downloads. To download real books, use titles you can access on JM. [English workbook](examples/field-notes.en.xlsx) · [Chinese workbook](examples/field-notes.xlsx)

<a id="organize"></a>

## Organize your library and check for updates on JMComic

<a id="random"></a>

**Pick at random.** In **My library**, click **Pick at random** next to **Filter**. The list, cards or large icons scroll to the chosen book and its details appear on the right. Picking works offline. Open the reader when you’re ready by clicking **Read**, **Continue** or **Read online**.

By default, JMFolio picks from your entire library, excluding books with hidden tags. Searches and filters for tags, storage location and status narrow the selection to all matching books, including those outside the current screen. To pick a Chinese-language book stored locally, for example, select the Chinese tag and **Local only** first.

Hover over the button to see how many books are eligible. Click again for a different book if there’s more than one. A single match is selected directly. If the button is disabled, change the search or filters, or import a book.

In **My library**, you can filter the list, cards or large icons directly. **Ready** includes books with a readable local file or a verified cloud copy. For example, select **Filter → Storage location → Cloud only** to see just the books stored in the cloud. Use **Status** to find books that are ready to read, have no file, have a queued or active transfer, or failed to download. Each menu shows the count for each available choice. A selected choice stays visible even if its count drops to zero.

Combine these filters with search terms and tags. Switching views keeps your choices. Click the × beside a filter under the search box to remove it. Choose **Filter → Clear filters (keep hidden tags)** to remove included tags, storage and status filters together. The search text and saved hidden tags stay in place. Storage and status filters apply only to **My library** for this session. They leave **Explore JMComic** and **My favorites** unchanged.

Choose **View & sort** to switch between the list, cards and large icons. In all three views, sort by date added, date updated, last read, JM number, title, author, status or storage location. Select the same sort again to reverse it. In list view you can also click column headings to sort and drag the dividers to resize columns. The **Added on** line in book details shows local time down to the second. Other dates still show just the calendar day.

Click **Filter → Tags…** to open **Filter by tags**. Included tags appear in green and hidden tags in red at the top, even while you search the tag list. Click × beside a tag to remove it.

- **Include** a tag by clicking its name, the box on the left or a tag in a book’s details. Select both **Chinese** and **Full color** to see books with both tags. **Clear included** removes your selections and keeps hidden tags hidden. Included tags reset when you restart.
- **Hide** a tag by checking the box on the right, or right-click it in the details panel and choose to hide it. This removes it from your included tags and hides books with that tag across restarts. To remove every exclusion in this library, click **Unhide all…** and confirm. Your included tags stay selected.
- **Missing a book?** Look at **Hidden**. Tags affecting the current results appear first, with the number of books each hides. The total at the bottom counts each book once, even if it has several hidden tags. Check **Hidden only** to review the full list, or click × on a red tag under the main library search box to unhide it.
- **Sort and navigate.** Counts update in place, even when they drop to zero. Click **Comics** to sort by the latest counts or **Tag** to sort by name. The full list and **Hidden only** each keep their own search, order and scroll position. In the list, use the arrow keys to move, Space or Enter to toggle inclusion, Shift + Space to toggle hiding and Esc to close the window.

For keyword searches in **Explore JMComic**, JMFolio adds JMComic’s `-tag` exclusion for each hidden tag. This can also exclude books whose title contains the word. JMFolio skips tags containing spaces or starting with a plus or minus sign. Rankings, newest uploads and **My favorites** are unaffected.

Use **Multi-select**, Ctrl / Command or Shift to select several books.

- **Files and covers.** In **Manage files…**, rename editions, change the cover, replace a ZIP, or move a misplaced edition or screenshot to the right JM number. The reading position follows the edition.
- **Edit a title or write a note.** Select a book and choose **Update details… → Edit manually**. You can change the title, author or tags, or write in the **Notes** field and click **Save changes**.
- **Check a book or the entire library.** Connect to JMComic first. **Update details… → Check for updates on JM** checks the book's details and files online and automatically updates matching ZIPs. **Library tools → Update all comics from JM…** shows the number of books before starting, including books hidden by filters and excluded tags. A writable cloud library can also receive updated details and matching files. Follow progress in the task list. To update the app itself, use **Check for updates** at the bottom right. An updated ZIP is checked before it replaces the old local copy, which goes to Recently Deleted. When an imported personal edition cannot be matched, JMFolio preserves it and can save a later JM version separately.
- **Remove a book.** Select one book and choose **Delete…** or press Delete. **Remove local files only** moves the ZIPs to Recently Deleted and keeps the catalog entry and cover. **Remove from this library** moves the entry, local reading progress and files together. Choose one local action. If you keep the cloud copy, the book still appears in your library.
- **Restore a file or free up space.** In **Library → Recently Deleted…**, select the books or files to restore. **Delete permanently…** removes the selected copies from disk after confirmation.
- **Appearance and shortcuts.** Change the language or light/dark appearance at the bottom right. Changing language or interface zoom reopens the window. Changing the appearance takes effect immediately. The main window opens at the size it had when you last closed it, maximized if it was. Hover over a disabled button to see what it needs.

<a id="files"></a>

## Where are my files? How do I move or back them up?

| What | Where it goes |
| --- | --- |
| Default library | `Data` in the program folder on Windows and Linux, or `~/Documents/JMFolio` on macOS. You can choose another folder on first launch. |
| Books and reading positions | `Books/` holds ZIPs, saved covers and imported screenshots. `catalog.sqlite` holds the catalog and local reading positions. `settings.json` holds library settings, including the window size and hidden tags. |
| Online reading and temporary files | JM pages are decoded in memory. Closing the reader releases that cache. Temporary R2 ZIPs, drag-and-drop files and download pages retained for retry stay in `.jmfolio-temp/` under the library. Closing the reader clears its temporary R2 ZIP. Reopening the same library cleans up after an unexpected exit. |
| Exported copies | A new folder per book in `Exports/` under the current library. |
| JM login | **Keep me logged in** uses `.jm-session.json`. **Remember account and password** uses `.jm-login.enc` and `.jm-login.key`. All three files are in the library. |
| Connections and updates | Saved R2 connections live in `Connections/`. The program folder holds the last library location and program updates. Excel exports go wherever you choose. |

**Switch library…** opens another folder. The previous library stays where it was. To **move or back up** a library, close JMFolio, copy the whole library folder, then open the copy with **Library → Switch library…**. That copy also includes any login session and cloud credentials stored there. Keep it private.

To uninstall on Windows, close the app and run `unins000.exe` from the installation folder. **Also delete the library** is unchecked by default. Confirming it permanently deletes the entire folder shown. For a portable installation with the library inside `Data`, back it up before deleting the program folder. With the default Mac layout the app is in Applications and the library is in Documents.

The Windows installer and uninstaller use the system temporary directory while running and clean up on normal exit. To skip that step, extract the portable ZIP straight into a folder you choose.

<a id="r2"></a>

## Connect your own Cloudflare R2 library (optional)

A folder on your computer is all you need for everyday use. Choose R2 if you want to manage your own storage bucket and access keys and use the same ZIPs across devices. Each device keeps its own catalog, notes and reading positions.

### Prepare a bucket in Cloudflare

1. In the Cloudflare dashboard open **R2 Object Storage → Overview → Create bucket**. Choose a name such as `my-comic-library` and create it. You will enter the bucket name separately in JMFolio.
2. Back on the R2 **Overview**, open **API Tokens → Manage** and create an R2 API token. For a device that manages the library, choose **Object Read & Write** and limit it to this bucket. To give someone reading access, create separate **Object Read** credentials for the bucket.
3. Save the **Access Key ID** and **Secret Access Key**. Cloudflare shows the secret once. Copy the **S3 API endpoint**. To find the address again later, return to the R2 Overview. A default-region endpoint looks like `https://<ACCOUNT_ID>.r2.cloudflarestorage.com`. Use the address shown for your bucket. [Cloudflare's setup instructions](https://developers.cloudflare.com/r2/get-started/s3/) · [R2 permissions](https://developers.cloudflare.com/r2/api/tokens/)

### Connect from JMFolio

Open **Library → Connect to database… → New R2 connection**. Choose your own connection name. Enter the S3 endpoint, bucket name, Access Key ID and Secret Access Key in their own fields. The default folder prefix is `JMFolio`. Use the same prefix on devices that share a library. Click **Save and connect**, then **Test connection…** to see whether access is read-only or read/write. **Connect / refresh** reloads the cloud catalog.

When you reopen a library connected to R2, **Refresh R2 catalog** appears at the bottom of the window. Click the progress area or **Task list…** in the connection window to see the connection name and number of records checked, or to cancel. Clicking **Connect / refresh** during a refresh opens the current task. If it fails, select the task to see the reason and retry.

| What you enter | What it is for |
| --- | --- |
| R2 access keys | Cloudflare issues them. They determine which buckets you can read or write. Anyone using a shared copy gets those same rights. |
| File passphrase when creating a connection | Choose a passphrase to encrypt the credential file saved on this device. Leaving it empty stores the access keys in plain text in that file. You can remember the passphrase in the library’s `Connections/` folder. Anyone with the whole library can then unlock the connection. |
| Passphrase when exporting a connection | This protects the exported `.jmfolio-r2` file. It can differ from your local passphrase. The recipient uses the export passphrase when importing that file. Leaving it empty puts the keys in plain text in the exported file. |

![The new R2 connection dialog filled with an example endpoint and dummy credentials](media/r2-en.png)

On the second device, drag the `.jmfolio-r2` into the main window or choose **Import connection…**. JMFolio keeps a copy under `Connections/` in this library, so the received file can be moved or deleted. Share credential files privately.

If an older version remembered a passphrase in the system keyring, select the connection and click **Move previous passphrase**. JMFolio verifies the portable copy before clearing the old entry. Export produces a single `.jmfolio-r2` file. Its recipient uses the export passphrase you chose.

### Try one book on two devices

1. On device A, select a book with a local ZIP and choose **Upload to cloud**. Look for **Local and cloud** when it finishes. With write access you can also send a batch of imported ZIPs or JM downloads to the device, the cloud or both.
2. On device B, connect to the same bucket and prefix, then click **Connect / refresh**. Select a **Cloud only** book and choose **Save to this device**. Once checked and saved, it can be read offline. Use **Import existing bucket ZIPs…** to add existing ZIPs in the bucket to its catalog.
3. To read once, choose **Read online**. If there are several cloud editions, select one. JMFolio verifies the temporary ZIP and removes it when the reader closes. When R2 confirms there’s no copy, JMFolio opens the book directly from JMComic if connected. If disconnected, choose **Connect and read** to proceed. If the cloud check fails, choose **Retry R2** or **Read from JMComic**.

![The storage column showing three books kept locally, in both locations and in the cloud](media/cloud-status-en.png)

**Different editions** means this computer and the cloud have different versions of the same book. Choose **Resolve editions…** to see how many versions will be transferred or removed. **Use cloud editions** downloads missing editions and moves extra local ZIPs to Recently Deleted. **Use local editions** uploads missing editions and permanently deletes extra cloud ZIPs for everyone using the bucket. When several books are selected, the two replacement actions are still available directly.

For **Cloud unverified**, refresh the catalog. If the connection fails, compare the endpoint, bucket and prefix on both devices. A read-only connection allows reading and saving files locally. Uploads and cloud deletion require write access.

**Permanently delete cloud copies.** Under **Delete…**, select cloud deletion alone or together with one local action. The final confirmation permanently removes all cloud editions of the book for everyone sharing the bucket. Recently Deleted cannot restore those copies. When only one action is available, the confirmation opens directly. Combined actions run locally first. If the cloud step fails, retry just that step in the task list.

**Disconnect** allows you to reconnect later. **Delete local credential file** shows the file it will delete from this device. The bucket and other copies of the credential stay available. To revoke a shared key, manage its R2 token in Cloudflare.

<a id="help"></a>

## Updates and troubleshooting

- **How do I update the app?** **Check for updates** at the bottom right downloads a release. It installs on the next launch, or you can choose **Restart and update**. You can turn off the startup check in the same window. The project can also publish a separate JM component update. While connected, JMFolio waits for you to disconnect or restart before using it. When the program folder is read-only, use the releases page. On Windows, install over the old copy. When moving portable versions, keep the library and `.folio-library`.
- **An older Linux version won't start or update.** If startup fails with a missing `XML_GetCurrentLineNumber64` symbol, or you see a certificate error and the **Releases page** button fails, open the [releases page](https://github.com/expldfsh/JM-Folio/releases) directly in your browser. Download the `linux-x64.tar.gz` package for 1.1.1 or later and extract it into a new folder. Quit the old version, start the new one and select your existing library. Keep the old `Data/` folder if it contains your library. If the certificate error persists, check the system clock, proxy settings and any custom `SSL_CERT_FILE` or `SSL_CERT_DIR` values.
- **Local reading works but JM does not load.** Select a comic, click the JM status and [check the catalog and image services](#routes). If a book requires an account, log in and retry. A failed page in the online reader has its own retry action.
- **Do I need extra software?** The release packages include their runtime. The install and screenshot sections cover Intel Mac file import and Linux clipboard support. To run from source, test or build a package, see the [developer notes](development.md).
