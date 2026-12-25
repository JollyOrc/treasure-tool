# Treasure Tool

Want to hand out players loot, but don't want it immediately known what value it
is, or what exactly "that plain golden ring" does? Press a button, the app will
roll on the relevant table and a small label comes out of the printer: “Golden ring, 
warm to the touch” , and a QR code. Whoever scans it reads what the ring really is.

Treasure Tool draws random treasures from your own notes, prints a 12 × 29 mm
label for each and puts the text behind it on your own website. It uses the 
Fichero printer, a cheap Bluetooth thermal label printer sold at Action. 
Internally it's an AiYin D11s made by Xiamen Print Future Technology. 

> This project was created with AI agents. None of the code was written by
> hand. I am not a developer; use this at your own discretion.

<img width=500 alt="image" src="https://github.com/user-attachments/assets/6d3bb0d0-9b77-48c5-aec1-eceac3eac5e5" />


## What you need

- **A Fichero D11s label printer** with 12 × 29 mm labels. Other printers do not work.
- **A computer with Bluetooth** and Python 3.11 or newer.
- **Web space with encrypted FTP** (FTPS, “explicit TLS”) and a short web
  address. Plain FTP and SFTP are not supported.

| | Runs | Printing tried |
|---|---|---|
| macOS | yes | yes |
| Linux (needs BlueZ and a password store such as GNOME Keyring or KWallet) | tested automatically | no |
| Windows | tested automatically | no |

If you print from Linux or Windows, please open an issue and say how it went.

## Install and start

With [pipx](https://pipx.pypa.io/) and git:

```
pipx install git+https://github.com/JollyOrc/treasure-tool
treasure-tool
```

The app opens in your browser. It answers only to your own computer. On a Mac,
`treasure-tool --make-mac-app` puts an app to double-click into your
Applications folder; macOS then asks once whether it may use Bluetooth.

## Settings

The first start opens the settings page; later it is behind the **Settings** button.

- **Folder with the treasure notes:** any folder with Markdown files, for
  example one in an Obsidian vault. The app only reads them.
  There are two notes in [examples](examples) to start with.
- **Web address:** at most 34 characters, such as `https://example.org/t/`.
  With 18 or fewer the QR code is smaller and the label has more room for words.
- **Upload:** server, user name, password and the folder that the web address
  shows. **Test connection** signs in and looks, but uploads nothing. If you
  can, make an FTP account that sees only this one folder. Then the folder is
  `/`, and you tick the box below it.

The password goes into your system's password store, never into a file.

## Write treasures

One note is one button. Each heading is a treasure: the heading is printed, the
text below it goes online.

```markdown
# Golden ring, warm to the touch
Its wearer always knows where the nearest coast is.

*Worth 40 GP.*

# Ring of black glass #unique
The **Night Ring**. Once a day it puts out every candle nearby.

%% Private: the thieves' guild wants it back. %%
```

- `#unique` marks a treasure that is drawn only once.
- Text between `%%` marks or in `<!-- -->` stays private.
- Press **Publish** after writing. Only treasures that are online can be drawn.
- Drawing and printing these works without internet, reading the QR code does not.

### Random values

A note that starts like this holds values instead of treasures:

```markdown
---
label: ask
---
- 4 × *Worth 50 GP.*
- 1 × *Worth 250 GP.*
- Worthless.
```

Its button asks what the players found, draws a value (the number in front says
how likely it is), puts the page online and prints the label. This needs internet.

## Good to know

- **The pages are public.** Their addresses cannot be guessed and search
  engines are asked not to list them, but whoever has the link can read them.
- **Pages are never changed or deleted**, so old labels keep working. An
  edited treasure gets a new page.
- **Moving to another web address:** change it in the settings and press
  **Publish**. Labels already printed point to the old address, so leave the
  old pages there.
- **If your web host loses its files:** *Publishing → Upload everything again*.
- Pages and the record of printed labels are kept in a `data` folder beside the
  settings file. The settings page shows where that is. Include it in your backup.

## For developers

```
python -m venv .venv
.venv/bin/pip install -e ".[test]"
.venv/bin/python -m pytest
```

What the app does and how it is tested is in [docs/requirements.md](docs/requirements.md).

## Licence

[MIT](LICENSE). The label font Gelasio has its own open licence, and the printer
commands come from [fichero-printer](https://github.com/0xMH/fichero-printer);
see the [notices](THIRD-PARTY-NOTICES.md).
