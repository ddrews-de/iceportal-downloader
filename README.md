# iceportal-downloader

Works only when connected to the WifionICE wifi and the website iceportal.de is online.

As the title describes...
A script which downloads all offerd newspapers, magazins and audiobooks from the deutsche bahn iceportal. Potcasts will be ignored.
It will test, if the pdf or the audiobook is already downloaded. You can delete/move the mp3, m4b and pdf files, to save space.
The test is looking for the .json file in the audiobooks subfolder or the .done file (including the date of the release date)
To download te files again, the best way is to delete the corresponding folder.
It will run even on Android in Termux.

![iceportal-downloader demo](https://github.com/ddrews-de/iceportal-downloader/blob/master/git.gif)

## Setup Windows, Mac, Linux

1. `git clone https://github.com/ddrews-de/iceportal-downloader.git`
2. cd iceportal-audiobooks-downloader
3. python -m venv .venv (make sure you are using python > 3.4)
4. .venv\Scripts\Activate.ps1 (depending on OS)
5. python -m pip install -r requirements.txt
6. python main.py
7. enjoy

### Usage options

By default, `python main.py` downloads both newspapers/magazines and audiobooks. You can limit the download with CLI flags:

* `python main.py --newspapers` (or `-n`, `--pdfs`, `--zeitungen`) – download newspapers and magazines (Zeitungskiosk) only
* `python main.py --audiobooks` (or `-a`) – download audiobooks only
* `python main.py --help` – show all options

### Audiobook file names

After an audiobook has been downloaded, its track numbers are padded with leading zeros (`_01`, `_001`, ...) if it has more than nine tracks, so the files sort correctly everywhere.

## Audiobookshelf metadata

main.py writes a `metadata.json` (Audiobookshelf format: title, series, authors, narrators, chapters, ...) into every downloaded audiobook folder.
For folders that were downloaded before, run `python create_metadata.py [audiobooks]`.
Existing `metadata.json` files are kept; use `--force` to overwrite them.
Pass `--asin` (when online, outside WifionICE) to look up missing ASINs via the public Audible catalog API (`api.audible.de`, with `co.uk`/`com` fallback for English titles). With `--asin` alone, existing `metadata.json` files only have a missing `asin` filled in; combine with `--force` to regenerate everything.

## Setup Termux on Android

1. Download Termux (<https://github.com/termux/termux-app>)
2. Run the following in the app
   1. pkg update && pkg upgrade
   2. termux-setup-storage
      (to access the files <https://wiki.termux.com/wiki/Termux-setup-storage>)
   3. pkg install python git
   4. git clone <https://github.com/ddrews-de/iceportal-downloader.git>
   5. cd iceportal-audiobooks-downloader
   6. pip install -r requirements.txt
   7. python main.py

### To-Do

* check for the website
* add dynamic selection for types (magazin, newspaper, podcasts, audiobooks)
* extract new cookie automatically
* Update/completing Termux documantations
