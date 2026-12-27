"""Reminders that leave the app: email and calendar."""
import datetime as dt
import html
import smtplib
import ssl
import subprocess
import sys
import uuid
from email.message import EmailMessage
from email.utils import formatdate, make_msgid

from .text import readable

SERVICE = "arXiv to you"
# address ending -> (server, port, security, help)
SMTP = {
    "gmail.com": ("smtp.gmail.com", 465, "ssl"), "googlemail.com": ("smtp.gmail.com", 465, "ssl"),
    "vt.edu": ("smtp.gmail.com", 465, "ssl"),
    "outlook.com": ("smtp-mail.outlook.com", 587, "starttls"), "hotmail.com": ("smtp-mail.outlook.com", 587, "starttls"),
    "yahoo.com": ("smtp.mail.yahoo.com", 465, "ssl"), "icloud.com": ("smtp.mail.me.com", 587, "starttls"),
    "me.com": ("smtp.mail.me.com", 587, "starttls"), "fastmail.com": ("smtp.fastmail.com", 465, "ssl"),
    "qq.com": ("smtp.qq.com", 465, "ssl"), "163.com": ("smtp.163.com", 465, "ssl"),
}


class NotifyError(Exception):
    """A readable problem sending a reminder."""


def smtp_for(address):
    return SMTP.get(address.rsplit("@", 1)[-1].lower().strip())


# ---------------------------------------------------------------- wording
def headline(new, waiting):
    n = len(new)
    if n:
        extra = f" ({waiting} waiting in all)" if waiting > n else ""
        return f"{n} new paper{'s' * (n != 1)} for you{extra}"
    return f"{waiting} paper{'s' * (waiting != 1)} still waiting to be read"


def why(p):
    out = []
    for r in p["reasons"]:
        if r["kind"] == "topic":
            out.append(r["text"])
        elif r["kind"] == "author":
            out.append("by " + r["text"])
        elif r["kind"] == "similar":
            out.append("like “" + shorten(readable(r["text"]), 60) + "”")
    return out


def shorten(s, n):
    return s if len(s) <= n else s[:n].rsplit(" ", 1)[0].rstrip(" ,.:;") + "…"


def people(p, n=4):
    a = p["authors"]
    return ", ".join(a[:n]) + (f" and {len(a) - n} more" if len(a) > n else "")


# ---------------------------------------------------------------- email
def _keyring():
    import keyring
    return keyring


def set_password(user, password):
    try:
        _keyring().set_password(SERVICE, user, password)
    except Exception as e:
        raise NotifyError("This computer's password store isn't available, so the password wasn't saved.") from e


def has_password(user):
    try:
        return bool(user and _keyring().get_password(SERVICE, user))
    except Exception:
        return False


def digest(new, older):
    """(plain text, html) for the email."""
    text, rows = [], []

    def block(title, papers):
        if not papers:
            return
        text.append(title + "\n")
        rows.append(f'<h2 style="font:600 14px sans-serif;color:#5b6673;margin:26px 0 4px">{title}</h2>')
        for p in papers:
            t, link = readable(p["title"]), "https://arxiv.org/abs/" + p["id"]
            text.append(f"* {t}\n  {people(p)}\n  {link}\n  Why: {'; '.join(why(p))}\n")
            rows.append(
                f'<div style="padding:12px 0;border-bottom:1px solid #e3e7eb">'
                f'<a href="{link}" style="font:600 17px Georgia,serif;color:#0f4c81;text-decoration:none">{html.escape(t)}</a>'
                f'<div style="font:14px sans-serif;color:#3c4650;margin-top:4px">{html.escape(people(p))}</div>'
                f'<div style="font:13px sans-serif;color:#5b6673;margin-top:4px">{html.escape("; ".join(why(p)))}</div></div>')
    block("New for you", new)
    block("Still waiting", older)
    foot = "Sent by arXiv to you on your computer. Mark papers as read there to stop these reminders."
    text.append(foot)
    return "\n".join(text), (f'<div style="max-width:640px;margin:auto">{"".join(rows)}'
                             f'<p style="font:12px sans-serif;color:#5b6673">{foot}</p></div>')


def send_email(settings, subject, text, body, invite=None, password=None):
    user, to = settings["smtp_user"].strip(), (settings["email_to"] or settings["smtp_user"]).strip()
    if "@" not in to or "@" not in user:
        raise NotifyError("Enter the email address to send from and to.")
    if not settings["smtp_host"]:
        raise NotifyError("Enter your mail provider's outgoing (SMTP) server.")
    if password is None:
        try:
            password = _keyring().get_password(SERVICE, user)
        except Exception as e:
            raise NotifyError("This computer's password store isn't available.") from e
    if not password:
        raise NotifyError("Enter an app password for " + user + ".")
    m = EmailMessage()
    m["Subject"], m["From"], m["To"] = subject, f"arXiv to you <{user}>", to
    m["Date"], m["Message-ID"] = formatdate(localtime=True), make_msgid(domain=user.split("@")[-1])
    m.set_content(text)
    m.add_alternative(body, subtype="html")
    if invite:
        m.add_attachment(invite.encode(), maintype="text", subtype="calendar", filename="reading.ics",
                         params={"method": "REQUEST", "charset": "utf-8"})
    ctx = ssl.create_default_context()
    try:
        if settings["smtp_security"] == "ssl":
            server = smtplib.SMTP_SSL(settings["smtp_host"], int(settings["smtp_port"]), timeout=30, context=ctx)
        else:
            server = smtplib.SMTP(settings["smtp_host"], int(settings["smtp_port"]), timeout=30)
        with server:
            if settings["smtp_security"] != "ssl":
                server.starttls(context=ctx)          # never send the password unencrypted
            server.login(user, password)
            server.send_message(m)
    except smtplib.SMTPAuthenticationError as e:
        raise NotifyError(f"{settings['smtp_host']} refused the sign-in. Most providers, Gmail included, need an "
                          "app password here instead of your normal one.") from e
    except (smtplib.SMTPException, OSError) as e:
        raise NotifyError(f"Couldn't send through {settings['smtp_host']}: {e}") from e


# ---------------------------------------------------------------- calendar
def event_time(settings, now=None):
    """The next reading slot: today if it is still ahead, otherwise a quarter of an hour from now."""
    now = now or dt.datetime.now()
    h, m = map(int, settings["calendar_time"].split(":"))
    start = now.replace(hour=h, minute=m, second=0, microsecond=0)
    if start < now + dt.timedelta(minutes=5):
        start = (now + dt.timedelta(minutes=15)).replace(second=0, microsecond=0)
        start -= dt.timedelta(minutes=start.minute % 5)
    return start, start + dt.timedelta(minutes=int(settings["calendar_minutes"]))


def event_text(papers):
    title = f"Read {len(papers)} arXiv paper{'s' * (len(papers) != 1)}"
    return title, "\n\n".join(f"{readable(p['title'])}\nhttps://arxiv.org/abs/{p['id']}" for p in papers[:15])


def _fold(line):
    """iCalendar lines hold at most 75 bytes."""
    out, cur = [], ""
    for c in line:
        if len((cur + c).encode()) > 73:
            out.append(cur)
            cur = " "
        cur += c
    return "\r\n".join(out + [cur])


def ics(papers, start, end, organizer=None, attendee=None):
    title, notes = event_text(papers)

    def esc(s):
        return s.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")

    def utc(t):
        return t.astimezone(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//arXiv to you//EN",
             "METHOD:" + ("REQUEST" if attendee else "PUBLISH"), "BEGIN:VEVENT", f"UID:{uuid.uuid4()}@arxiv-to-you",
             "DTSTAMP:" + utc(dt.datetime.now()), "DTSTART:" + utc(start), "DTEND:" + utc(end),
             "SUMMARY:" + esc(title), "DESCRIPTION:" + esc(notes)]
    if attendee:
        lines += [f"ORGANIZER;CN=arXiv to you:mailto:{organizer}",
                  f"ATTENDEE;CN={attendee};PARTSTAT=NEEDS-ACTION;RSVP=TRUE:mailto:{attendee}"]
    lines += ["BEGIN:VALARM", "ACTION:DISPLAY", "DESCRIPTION:" + esc(title), "TRIGGER:-PT5M", "END:VALARM",
              "END:VEVENT", "END:VCALENDAR", ""]
    return "\r\n".join(_fold(x) for x in lines)


def outlook_installed():
    """Classic Outlook can take events directly; the new Outlook and Windows Calendar cannot."""
    if sys.platform != "win32":
        return False
    import winreg
    try:
        winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, r"Outlook.Application\CLSID"))
        return True
    except OSError:
        return False


OUTLOOK = r"""
$ErrorActionPreference = 'Stop'
$d = [Console]::In.ReadToEnd() | ConvertFrom-Json
$i = (New-Object -ComObject Outlook.Application).CreateItem(1)
$i.Subject = $d.title; $i.Body = $d.notes
$i.Start = [datetime]::ParseExact($d.start, 'yyyy-MM-dd HH:mm', $null); $i.Duration = $d.minutes
$i.ReminderSet = $true; $i.ReminderMinutesBeforeStart = 5; $i.BusyStatus = 0
$i.Save()
"""
MAC = """on run argv
set {theTitle, theNotes, secs, mins} to argv
set d to (current date) + (secs as integer)
tell application "Calendar"
  set c to first calendar whose writable is true
  tell c
    set e to make new event with properties {summary:theTitle, description:theNotes, start date:d, end date:d + (mins as integer) * 60}
    tell e to make new display alarm at end with properties {trigger interval:-5}
  end tell
end tell
end run"""


def add_event(settings, papers, folder, open_file):
    """Put a reading slot in the calendar. Raises NotifyError with a readable reason."""
    import json
    start, end = event_time(settings)
    title, notes = event_text(papers)
    minutes = int(settings["calendar_minutes"])
    try:
        if settings["calendar_via"] == "outlook" and sys.platform == "win32":
            data = json.dumps({"title": title, "notes": notes, "minutes": minutes,
                               "start": start.strftime("%Y-%m-%d %H:%M")})       # ASCII-only JSON
            subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", OUTLOOK], input=data,
                           text=True, capture_output=True, timeout=90, check=True, creationflags=0x08000000)
            return
        if sys.platform == "darwin":
            secs = str(int((start - dt.datetime.now()).total_seconds()))
            subprocess.run(["osascript", "-e", MAC, title, notes, secs, str(minutes)],
                           capture_output=True, timeout=90, check=True)
            return
    except (subprocess.SubprocessError, OSError) as e:
        raise NotifyError("Your calendar app didn't accept the event.") from e
    f = folder / "reading.ics"
    f.write_bytes(ics(papers, start, end).encode())
    if not open_file(f):
        raise NotifyError("No calendar app on this computer opens .ics files. "
                          "Choose “Invitation by email” instead, or install a calendar app.")
