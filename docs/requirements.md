# Treasure Tool: requirements and test plan

The app for the game master's computer: read the treasure notes, draw at
random, print a label, publish the page behind it, keep a record.

Every test uses invented treasures in temporary folders and a pretend printer.
No test touches the real vault, the real record or the real printer.

## US-1: Draw and print at the table

### AC-1: Reading the notes

One note is one category, named after the file. Each heading starts an entry;
the text below it, up to the next heading, is the long text. `#unique` in the
heading marks a one-off and is not printed.

- Example: `Potions.md` with `# A blue potion #unique` gives category
  "Potions" with the unique entry "A blue potion".
- Tests: several entries; properties block at the top; text before the first
  heading (reported); heading without text (reported); `#` inside a code block
  is not a heading; two entries with the same heading (reported); empty note;
  empty folder; missing folder; umlauts; a note that is not UTF-8 (reported,
  the other notes still load).
- The notes are byte for byte the same afterwards.

### AC-2: Private text stays private

`%% ... %%` is removed from short and long text. Links to notes become plain
text: `[[Kari|the south]]` becomes "the south", `[[Kari]]` becomes "Kari".

HTML comments are treated the same way. If a comment is never closed, nobody
can tell which text was meant to be private: that entry and everything below it
in the note is held back and reported.

- Tests: comment within a line and over several lines; a comment containing a
  heading; a comment that is never closed, also with closed ones after it; embedded pictures and notes (left out and reported).

### AC-3: Drawing

Every drawable entry in the category is equally likely. An entry that is not
published, or a unique entry that was already printed, cannot be drawn.

- Tests: with a fixed random source, each of the entries is reached equally
  often; repeats happen; a unique entry comes once, also after a restart; a
  category with nothing left says so and prints nothing; an entry edited since
  it was published is not drawn.

### AC-4: The label

232 x 96 dots. Short text as large as fits on the left, QR code on the right.
The address is the one from the settings plus 10 random characters.

- Tests: the QR code is read back from the finished image and gives exactly
  the address; the empty border around it is wide enough; no text outside its
  area or in the code's border; one word, long text, umlauts; text that does
  not fit at 6 pt is reported before the game and cannot be drawn.

### AC-5: Printing

The printer is checked first. Not found, cover open, no paper or too hot:
nothing is drawn, and the app names the cause. If printing fails after the
draw, the draw is kept unseen with "Print again" and "Put back".

- Tests: each cause; failure half way; "Print again" gives the same treasure
  and address; "Put back" makes a unique entry drawable again; two quick
  clicks print one label; a printer that stops answering ends in a message.

### AC-6: The record

Time, category, short text and "Print again" for each label. The long text
stays hidden until opened. "Put back" asks before it acts.

- Tests: survives a restart; a crash during saving leaves the old record
  readable; a damaged record is reported and never overwritten.

### AC-7: The page in the browser

One large button per category and the printer's state at the top. The page
never shows what was drawn unless asked. The app answers only to this Mac.

- Tests: categories appear with their names, also names with special
  characters; the reply to a draw does not contain the text; other computers
  in the network and other websites cannot trigger a print; it works with
  Wi-Fi off (nothing is loaded from the internet).

## US-2: Publish the pages

Status: approved 2026-12-25.

### AC-1: The page

One static file per treasure: short text as title, long text below, large
serif on parchment, dark version for dim rooms. No branding, category, date or
link to other treasures. Search engines are asked not to list it.

- Paragraphs, line breaks, lists, bold, italics, quotes and web links are
  shown as such. Everything else appears as the plain text it is.
- Tests: each of these; HTML or script in a note is shown as text and never
  runs; umlauts; nothing is loaded from elsewhere; no category, note name or
  private comment anywhere in the file; readable at phone width.

### AC-2: What "Publish" does

New and changed entries get a page and are uploaded. An entry becomes
drawable only after its page was fetched over its public address and matches.

- Tests: first publish; nothing new (nothing is uploaded); an edited entry gets
  a new address and the old page stays as it was; an entry removed from the
  notes keeps its page; entries with a problem are skipped and named; a second
  click while publishing does nothing; no printing trouble while publishing.

### AC-3: Old pages are safe

Nothing on the server is ever changed or deleted. A file that is already there
with other content is reported and left alone. The app writes only below its
one folder, because other websites may live in the same webspace.

The upload uses encrypted FTP, which shared web hosts commonly offer. A new
page gets a new folder, which the server refuses to create twice. The top
folder `/` is allowed only if the settings say `"only_this_site": true`: the
account then sees nothing but this website.

- Tests: existing file with the same and with other content; a folder setting
  that is empty or contains `..` is refused, `/` too without the setting; no
  command that deletes is ever sent; a page that exists but cannot be read is
  left alone.

### AC-4: When something goes wrong

- Tests: no internet; wrong password; the server's certificate is not valid or
  it offers no encryption (the upload stops before the password is sent); connection lost half way (what is online counts, the
  rest is tried again next time); page uploaded but not reachable, for example
  because of the certificate: it stays "not published", with the cause.

### AC-5: The password

It is entered once, kept in the system's password store (US-4), and never appears in
a file, a log, a message or the list of running programs.

- Tests: searched for in all files, messages and program calls after a
  publish; a missing password gives a message that says where to enter it.

### AC-6: Edited one-offs

If a `#unique` entry was printed and then edited, "Publish" asks: same treasure
(stays out) or a new one (can be drawn).

The question comes only if a handed-out one-off has gone from the same note and
its text is similar.

- Tests: both answers; no answer (it is not published); two edits in a row.

### AC-7: Refilling a lost host

"Upload everything again" puts all pages, old ones too, back at their
addresses from the local copy.

- Tests: an empty server is filled with identical files.

Tests use a pretend server in a temporary folder. The real server is used once,
by hand, with one invented treasure.

## US-3: Random values with a label written at the table

Status: approved 2026-12-25.

The game master names a find on the spot; the app draws what it is worth.

### AC-1: Value notes

A note with `label: ask` in its properties is a value category. Each list line
is one value with its weight: `- 7 × *Worth 250 GP.*` is seven times as likely
as a line with 1. A line without a number counts once.

- Tests: weights are respected; repeats happen, also of values with weight 1;
  a line that is not a list line, or has weight 0, is reported; private text
  stays out; a note without values is reported; normal notes work as before.

### AC-2: Asking for the text

The button opens a field for the label text. Every press asks again. Text that
is empty or does not fit the label is refused before anything is drawn, and
stays in the field. Cancel does nothing.

- Tests: empty, too long, a character the label cannot show, umlauts; HTML in
  the text is shown as text on the page.

### AC-3: Draw, upload, print

Printer check, draw, upload, check at the public address, print. Every press
makes a new page at a new address, also for the same text and value. The page
shows the text as title and the value below. The app does not tell the value.

- Tests: the order; the same text twice gives two addresses; the reply does not
  contain the value; two quick clicks make one treasure; "Publish" ignores value
  notes; "Upload everything again" includes the new pages.

### AC-4: When something goes wrong

- Tests: printer not ready: nothing drawn or uploaded; no internet or a failed
  upload: no label and no record, the cause is named and the text stays in the
  field; print fails after the upload: "Print again" gives the same treasure.

## US-4: Ready for other people

Status: approved 2026-12-25.

Somebody who finds the project on GitHub can install it, enter their own
settings and use it, without editing a file.

### AC-1: Settings in the app

A "Settings" page holds the notes folder, the web address, and for encrypted
FTP the host, port, user, folder and "this account sees only this website".
The first start opens it. Without web settings the app opens and says what is
missing. Existing settings files keep working unchanged.

- Tests: first start without a file; each wrong entry is named beside its field
  and nothing is saved; a saved change counts at once; "Test connection" says
  what is wrong and uploads nothing; a damaged settings file is reported and
  never overwritten; an existing settings file gives the same behaviour as before.

### AC-2: The password

It is typed into the settings page and kept in the system's own password store
(macOS Keychain, Windows Credential Manager, Linux Secret Service). The page
never shows it again. A password that is already in the keychain keeps working.

- Tests: searched for in all files, messages and replies; no password store on
  the computer gives a message, never a file with the password in it.

### AC-3: Longer web addresses

Addresses of up to 34 characters, also with a folder (`https://example.org/t/`).
Up to 18 characters the label stays as it is; longer ones use a QR code one
size larger.

- Tests: shortest, longest and one too long; both sizes read back from the
  finished image; text never touches the code.
- By hand: one label with a long address, scanned with a phone.

### AC-4: Changing the address later

Pages count as "not published" until they are found at the new address. Labels
already printed keep their old address, and the settings page says so.

- Tests: change, publish again, same codes; nothing is deleted at the old place.

### AC-5: macOS, Windows, Linux

One install command and one start command on all three. The label font comes
with the project (Gelasio, open licence). The double-click app stays Mac only.

- Tests: the whole test suite on Linux before publishing, and on all three
  systems by GitHub on every change. Printing is tried only on a Mac; the README says so.

### AC-6: Fit to be seen

README for newcomers (what it needs, install, settings, writing notes, limits),
example notes, MIT licence, credits, AI disclaimer. No personal details in the
files or the published history.

- Tests: a search of files and history for names, addresses and accounts; a
  fresh copy installed by following the README to the letter.

## Not tested automatically

- The real printer, paper and phones: by hand, with a short list.
- Starting by double-click and the Bluetooth permission: by hand.
- The real web host and certificate: by hand.
