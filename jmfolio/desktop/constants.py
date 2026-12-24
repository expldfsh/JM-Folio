"""Stable labels, stored setting names and desktop limits."""

FLAGS = ("--create", "--switch", "--self-test", "--self-test-child", "--after-update")

# The side with the buttons and the details of what is selected, and the cover shown there.
SIDE_WIDTH = 360

SIDE_COVER = (320, 340)

# The text in the side's panels wraps at this width: the side less its padding and the place of its scroll bar.
PANEL_WRAP = SIDE_WIDTH - 40

# The zoom of the interface, chosen in the View menu and saved in the library.
ZOOMS = (0.5, 0.75, 1.0, 1.25, 1.5, 1.75, 2.0)

# The main window's size when JMFolio was last closed, and whether it was maximized, saved in the library
# (see remember_window).
WINDOW_SETTING = "window"

# So does an appearance chosen in it; without one, the system's setting stays.
THEMES = {"system": "Follow system", "light": "Light", "dark": "Dark"}

HEAD = [
    "JM number",
    "Clean title",
    "Author",
    "Cover",
    "Tags",
    "Tag coverage",
    "Pages",
    "Listed",
    "Updated",
    "Uploader",
    "Listing title",
    "Description",
    "Work / series",
    "Notes",
    "Characters",
]

IMAGE_FORMATS = {".webp", ".jpg", ".jpeg", ".png", ".gif"}
COMIC_PAGE_FORMATS = IMAGE_FORMATS | {".avif", ".bmp"}

SWIPE_PAGE = 60  # touchpad movement that turns a page in single-page reading

# Tag coverage is stored in English and shown in the interface language.
COVERAGE = ("Partial", "All shown", "Full")

CHECKED, UNCHECKED = "☑", "☐"

# The status line at the bottom left says what JMFolio is doing or has just done, and its color says how that
# went: green for what worked, red for what failed, yellow for what was canceled or left undone without
# anything having gone wrong, and the usual color for everything else.
STATUS_COLORS = {"ok": "success", "failed": "error", "stopped": "warning"}

# The hidden tags, {key: spelling}: a comic with any of them is not listed in the library. They are saved in the
# library, so they stay hidden after a restart, until they are shown again. A hidden tag is not chosen as well.
HIDDEN_SETTING = "hidden_tags"

# How a task ended, by its state: the word that starts its status wherever it is shown, and the role of the
# color the word and the task's row in the task list have.
RESULTS = {"done": ("Succeeded", "success"), "cancelled": ("Canceled", "warning"), "failed": ("Failed", "error")}

# Pages fetched ahead of the one being read.
PAGES_AHEAD = 3

# Column headings by column id.
COLUMN_LABELS = {
    "JM": "JM number",
    "Title": "Title",
    "Author": "Author",
    "Status": "Status",
    "Location": "Storage location",
}

# Orders offered next to the search box. The three dates are not columns: when the comic was added to the
# library and last read come from the catalog, and "Date updated" is the comic's own date, the day its listing
# was updated or else the day it was listed (see comic_day). Comics without the date stay at the end.
SORTS = {"added": "Date added", "updated": "Date updated", "read": "Last read", **COLUMN_LABELS}

TIME_SORTS = ("added", "updated", "read")

# The orders JMComic offers for a search, in the same box while its tab is shown. The site does the sorting,
# so choosing one searches again. The choice lasts for this run.
JM_SORTS = {"latest": "Newest", "likes": "Most liked", "views": "Most viewed", "pictures": "Most pictures", "old": "Oldest first"}

# The list as a table, as cards or as a grid of covers; the choice is kept in the library, for both tabs. A
# library that has not chosen shows the grid. The choice got a new name in the settings when the grid became
# what a library starts with, so a view saved under the old name, "view", is not carried over.
VIEW_LABELS = {"list": "List", "cards": "Cards", "tiles": "Large icons"}

VIEW_SETTING = "list_view"

# Until something is searched for, Explore JMComic shows one of the site's own lists, the newest uploads first.
# The one looked at last is kept for this run, and so is what each list gave, so that going back to a list does
# not ask the site again.
BROWSE_LABELS = {
    "latest": "Newest uploads",
    "updates": "Recently updated",
    "weekly": "Weekly picks",
    "serial": "Weekly series",
    "category": "Browse categories",
    "random": "Random picks",
    "history": "JM viewing history",
    "tracking": "Tracked series",
    "day": "Today's ranking",
    "week": "This week's ranking",
    "month": "This month's ranking",
}

# My favorites lists the comics that the account which is logged in has marked on JMComic. The site gives
# them a page at a time, 20 comics. A page is fetched when the list on screen ends less than a screenful below
# what is seen: when the tab opens, and then as the list is scrolled toward its end. So scrolling down goes
# through every favorite, and the site is asked for no more than is looked at. Load all fetches the rest in one
# go, a page after another and a moment apart, for looking through the whole list with the search box. What was
# fetched is kept for this run, for each folder and order, as Explore's lists are. run counts the times the list
# was started anew: a page that arrives for an earlier start is dropped. all is set while Load all is at work,
# and check is the look at the end of the list that waits to be taken.
FAVORITE_SORTS = {"added": "Date favorited", "updated": "Date updated"}

FAVORITES_PAUSE = 300

# The cover of a JM result is fetched when the result is selected, shown from memory and never written to
# disk. The covers seen last stay, so going back to a result does not ask the site again.
COVERS_KEPT = 20

# In the card views every result in view gets its cover: so many are kept as the site sent them, small files,
# and so many are asked for at a time.
COVER_FILES_KEPT = 200

COVER_REQUESTS = 3

# A selected result is looked up once the selection has rested this long, in milliseconds: stepping through
# the rows with the arrow keys asks the site about none of them.
DWELL = 300

MENU_SWITCH, MENU_EXPORT, MENU_TRASH = 0, 1, 2
