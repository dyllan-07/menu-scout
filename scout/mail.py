"""Optional: send one email at a time from the user's own Gmail (Dec 11, owner). Off until they connect it.
The app password goes in the computer's own password store (Keychain on a Mac, Credential Manager on Windows),
never in a file. Only the address and display name are in settings.json. No bulk sending, on purpose."""
import re
import smtplib
import threading
from email.message import EmailMessage
from email.utils import formataddr, make_msgid

from . import store

SERVICE = "Menu Scout Gmail"
_lock = threading.Lock()  # one send at a time, so a double click can't send twice


def _keyring():
    try:
        import keyring
        if keyring.get_keyring().priority < 1:
            raise RuntimeError
        return keyring
    except Exception:
        raise ValueError("This computer's password store isn't available, so Gmail can't be connected safely. Use Open in Gmail instead.")


def _login(addr, pw):
    try:
        smtp = smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=30)
    except OSError:
        raise ValueError("Couldn't reach Gmail. Check your internet connection and try again.")
    try:
        smtp.login(addr, pw)
        return smtp
    except smtplib.SMTPAuthenticationError:
        smtp.close()
        raise ValueError("Gmail didn't accept that. Use a 16-letter app password, not your normal password.")
    except (smtplib.SMTPException, OSError):
        smtp.close()
        raise ValueError("Gmail didn't respond properly. Try again in a minute.")


def account():
    """{'email', 'name'} if connected, else None."""
    return store.settings().get("gmail") or None


def connect(addr, name, pw):
    addr, name, pw = addr.strip(), " ".join(name.split())[:80], re.sub(r"\s", "", pw)
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", addr) or not pw.isascii():
        raise ValueError("Enter your Gmail address and the 16-letter app password.")
    if not name or not pw:
        raise ValueError("Fill in your name, Gmail address and app password.")
    kr = _keyring()
    _login(addr, pw).close()  # checks it works; sends nothing
    old = account()
    try:
        kr.set_password(SERVICE, addr, pw)
    except Exception:
        raise ValueError("Couldn't save the password in this computer's password store.")
    s = store.settings()
    s["gmail"] = {"email": addr, "name": name}
    store.save_settings(s)
    if old and old["email"] != addr:
        _forget(kr, old["email"])


def _forget(kr, addr):
    try:
        kr.delete_password(SERVICE, addr)
    except kr.errors.PasswordDeleteError:
        pass  # already gone


def disconnect():
    acc = account()
    if acc:
        _forget(_keyring(), acc["email"])
        s = store.settings()
        s.pop("gmail", None)
        store.save_settings(s)


def history(aid, pid, to):
    """Earlier emails to this restaurant or this address, newest first."""
    return store.query("SELECT to_email, sent_at FROM sent WHERE (area_id=? AND place_id=?) OR lower(to_email)=lower(?) ORDER BY id DESC",
                       (aid, pid, to))


def send(aid, pid, allowed, to, subject, body, again=False):
    acc = account()
    if not acc:
        raise ValueError("Connect your Gmail first.")
    if to not in allowed:  # only addresses found on this restaurant's own site
        raise ValueError("That address wasn't found on this restaurant's website.")
    subject, body = " ".join(subject.split()), body.strip()
    if not subject or not body:
        raise ValueError("The email needs a subject and some text.")
    if re.search(r"\[[^\]\n]{1,40}\]", subject + "\n" + body):
        raise ValueError("There's still a blank to fill in, like [Your name]. Fill it in before sending.")
    with _lock:
        past = history(aid, pid, to)
        if past and not again:
            return {"already": past[0]["sent_at"]}
        pw = _keyring().get_password(SERVICE, acc["email"])
        if not pw:
            raise ValueError("Your Gmail password isn't saved on this computer any more. Disconnect and connect again.")
        msg = EmailMessage()
        msg["From"], msg["To"], msg["Subject"] = formataddr((acc["name"], acc["email"])), to, subject
        msg["Message-ID"] = make_msgid(domain=acc["email"].split("@")[1])
        msg.set_content(body)
        smtp = _login(acc["email"], pw)
        try:
            smtp.send_message(msg)
        except smtplib.SMTPRecipientsRefused:
            raise ValueError("Gmail refused that address. Nothing was sent.")
        except smtplib.SMTPResponseException as e:
            raise ValueError(f"Gmail refused to send it (code {e.smtp_code}). You may have hit its daily limit. Nothing was sent.")
        except (smtplib.SMTPException, OSError):
            raise ValueError("The connection dropped while sending. Check your Gmail Sent folder before trying again.")
        finally:
            smtp.close()
        at = store.now()
        store.write("INSERT INTO sent (place_id, area_id, from_email, to_email, subject, body, message_id, sent_at) VALUES (?,?,?,?,?,?,?,?)",
                    (pid, aid, acc["email"], to, subject, body, msg["Message-ID"], at))
        store.write("INSERT INTO notes (place_id, area_id, contacted_at, updated_at) VALUES (?,?,?,?) "
                    "ON CONFLICT(place_id, area_id) DO UPDATE SET contacted_at=excluded.contacted_at", (pid, aid, at, at))
        return {"sent_at": at}
