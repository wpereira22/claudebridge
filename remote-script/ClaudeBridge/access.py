"""Who may talk to the bridge.

The rules, in one place:

- On a loopback address (the default) nothing needs setting up.
- On any other address the bridge does not start without a shared key.
- Once a key exists, every request must send it, from any address, as
  "Authorization: Bearer <key>".
- Requests made by a web page are refused, with or without a key.

Only the standard library is used, and only parts of it that Ableton Live's
bundled Python has. No message built here contains the key.
"""
import hmac
import os
import re

KEY_ENV = "CLAUDEBRIDGE_KEY"
MIN_KEY_LENGTH = 20
REALM = "ClaudeBridge"

_LOOPBACK_V4 = re.compile(r"127\.\d{1,3}\.\d{1,3}\.\d{1,3}")
_KEY = re.compile(r"[\x21-\x7e]{%d,512}" % MIN_KEY_LENGTH)


class AccessError(Exception):
    """The bridge must not start. The message says why and what to do."""


def is_loopback(host):
    """True only for addresses that other machines cannot reach."""
    host = str(host).strip().lower()
    return host == "localhost" or _LOOPBACK_V4.fullmatch(host) is not None


def load_key(key_file, environ=None):
    """Return the shared key, or None when no key is set up.

    CLAUDEBRIDGE_KEY wins over the file. A key that is present but unusable is
    an error, never "no key": a typo must not leave the bridge open.
    """
    environ = os.environ if environ is None else environ
    key = environ.get(KEY_ENV, "").strip()
    source = "the %s environment variable" % KEY_ENV

    if not key:
        path = os.path.expanduser(key_file)
        source = "the key file %s" % path
        if not os.path.exists(path):
            return None
        try:
            # Windows does not report these permission bits.
            if os.name == "posix" and os.stat(path).st_mode & 0o077:
                raise AccessError("%s can be read by other users. Run: chmod 600 '%s'"
                                  % (source, path))
            with open(path, encoding="utf-8") as f:
                key = f.read().strip()
        except (OSError, UnicodeError) as e:
            raise AccessError("%s could not be read (%s)."
                              % (source, type(e).__name__)) from None

    if _KEY.fullmatch(key) is None:
        raise AccessError("%s must hold one line of at least %d plain characters with "
                          "no spaces. Make one with: openssl rand -hex 32"
                          % (source, MIN_KEY_LENGTH))
    return key


def check_bind(host, key):
    """Raise AccessError if this address would leave the bridge open."""
    if not key and not is_loopback(host):
        raise AccessError("bind_host is '%s', which other computers can reach, and no key "
                          "is set. See 'Using it from another computer' in the README." % host)


def refuse(headers, key):
    """Return None if the request may go on, else (status, message)."""
    # Browsers add these headers themselves and a page cannot remove them.
    # Typing the address into the address bar sends "none", which is allowed.
    if headers.get("Origin") or headers.get("Sec-Fetch-Site", "none").lower() != "none":
        return 403, "requests from web pages are not accepted"

    if key:
        scheme, _, sent = (headers.get("Authorization") or "").strip().partition(" ")
        if not sent.strip() or scheme.lower() != "bearer":
            return 401, "this bridge needs a key: send 'Authorization: Bearer <key>'"
        if not hmac.compare_digest(sent.strip().encode("utf-8", "replace"), key.encode("utf-8")):
            return 401, "wrong key"
        return None

    # Without a key, only answer to a local name. This stops a web site that
    # points its own domain name at 127.0.0.1 (DNS rebinding).
    host = headers.get("Host")
    if host and not is_loopback(host.rsplit(":", 1)[0]):
        return 403, "without a key the bridge only answers to localhost or 127.0.0.1"
    return None


def safe_name(name):
    """Return name if it is usable as a plain file name, else raise ValueError."""
    if (not isinstance(name, str) or not name.strip() or len(name) > 100
            or name.startswith(".") or re.search(r"[/\\:\x00-\x1f]", name)):
        raise ValueError("name must be a plain file name: no slashes, no colons, "
                         "no leading dot, at most 100 characters")
    return name
