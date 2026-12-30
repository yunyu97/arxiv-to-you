# arXiv to you

<img src="packaging/logo.png" width="140" alt="Logo: a magnifying glass over lines of text, with a bell">

A desktop app that reads the new arXiv papers every day and reminds you about the ones close to your research. Papers keep
coming back in your reminders until you mark them as read.

Downloads for Windows, macOS and Linux are on the [releases page](https://github.com/yunyu97/arxiv-to-you/releases/latest).
On Windows, installing a newer version first closes and uninstalls the older one, and shows that step; your papers and settings
are kept.

## Set it up

Open the app and paste one link. It works out your topics, arXiv categories and collaborators from:

| Source | What to paste |
| --- | --- |
| INSPIRE | `https://inspirehep.net/authors/…` or an identifier such as `Yulun.Li.1` |
| Google Scholar | your profile link (`…/citations?user=…`), first page of papers |
| ORCID | the link or just the iD |
| arXiv | your author page, `https://arxiv.org/a/…`, or a single paper |
| Your website | the app follows its links to the services above, and reads arXiv links and listed interests |
| BibTeX | any `.bib` file, for example exported from Scholar |

You can add several, and edit every topic, person and category under **My research**. The app looks at your pages again once a
week for new papers.

A profile can also be tuned by hand: a file in `arxivtoyou/presets/` replaces the automatic topics for one website address.

## Your papers

Every paper shows its arXiv number, which you can select and copy or search for. **Save** keeps a paper on the Saved list, read or
not, and **Download PDF** there puts it in your Downloads folder.

## Reminders

- **Desktop notification** after the daily check, and again later that day if papers are still unread.
- **Email** through your own mail account. Use an app password; it is stored in the computer's password store, never in a file.
- **Reading time**: a slot on days with new papers. On Windows and Linux the app can keep it itself and notify you when it
  starts, with no calendar needed. Or it goes straight into classic Outlook or Apple Calendar, opens in your calendar app
  ready to save (Linux), or travels as an invitation with the email (Google Calendar, Outlook.com).

The app must be running, so it starts with the computer and stays by the clock. If the computer was off, it catches up on every
day it missed.

## How papers are chosen

Each title and abstract gets a score from your topics (weighted by importance), likeness to your own papers compared with the
ordinary paper of the day, and people you follow. Every paper shows why it was picked. **More like this** and **Not for me** teach
the ranking. Everything is computed on your computer; it only contacts arXiv, the profile pages you add, and your mail server.

## Run from source

```
pip install -r requirements.txt
python run.py
python -m pytest tests
```

`.github/workflows/build.yml` tests and builds the Windows installer, Linux AppImage and Mac app. Pushing a tag such as `v1.0.0`
publishes them as a release. `demo.yml` records the demo video from `demo/record_demo.py`.

Thank you to arXiv for use of its open access interoperability. This app is not affiliated with arXiv. MIT licence.
