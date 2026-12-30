"""Odswiezanie tokenu CareLink: nazwa pliku, szyfrowanie hasla, uruchamianie logowania."""
import base64, json, os, subprocess, sys, threading, unicodedata

BASE = os.path.dirname(os.path.abspath(__file__))
TOKENS = os.path.join(BASE, "json_files")
VENV = os.path.join(BASE, ".venv_carelink")
REQ = "https://raw.githubusercontent.com/ondrej1024/carelink-python-client/a627bd955932c06b3619a58332830b8ffdafddc7/requirements.txt"

status = {}  # id pacjenta -> {"state": running|ok|error, "msg": str}
_busy = threading.Lock()


def token_name(name):
    """'Jaś Łąka' -> 'JAS_LAKA.json'"""
    text = name.upper().replace("Ł", "L")
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    words = "".join(c if c.isalnum() else " " for c in text).split()
    return ("_".join(words) or "PACJENT") + ".json"


def _dpapi(data, encrypt):
    import ctypes
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("n", wintypes.DWORD), ("p", ctypes.POINTER(ctypes.c_char))]

    buf = ctypes.create_string_buffer(data, len(data))
    src, out = Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), Blob()
    fn = ctypes.windll.crypt32.CryptProtectData if encrypt else ctypes.windll.crypt32.CryptUnprotectData
    if not fn(ctypes.byref(src), None, None, None, None, 0, ctypes.byref(out)):
        raise OSError("Blad szyfrowania Windows (DPAPI)")
    try:
        return ctypes.string_at(out.p, out.n)
    finally:
        ctypes.windll.kernel32.LocalFree(out.p)


def protect(password):
    if not password or os.name != "nt":
        return password
    return "dpapi:" + base64.b64encode(_dpapi(password.encode(), True)).decode()


def unprotect(stored):
    if not stored.startswith("dpapi:"):
        return stored
    return _dpapi(base64.b64decode(stored[6:]), False).decode()


def _python():
    """Osobne srodowisko: selenium-wire gryzie sie z nowym Flaskiem (biblioteka blinker)."""
    py = os.path.join(VENV, "Scripts" if os.name == "nt" else "bin", "python")
    ready = os.path.join(VENV, "ready")
    if not os.path.exists(ready):
        subprocess.run([sys.executable, "-m", "venv", VENV], check=True)
        subprocess.run([py, "-m", "pip", "install", "--no-cache-dir", "-r", REQ], check=True)
        open(ready, "w").close()
    return py


def _run(pid, patient, filename, on_success):
    tmp = os.path.join(TOKENS, f".tmp_{pid}.json")
    try:
        os.makedirs(TOKENS, exist_ok=True)
        if os.path.exists(tmp):
            os.remove(tmp)
        data = {"login": patient.get("carelink_login", ""),
                "password": unprotect(patient.get("carelink_password", "")),
                "us": bool(patient.get("carelink_us")), "out": tmp}
        subprocess.run([_python(), os.path.join(BASE, "carelink_login.py")],
                       input=json.dumps(data), text=True, check=True)
        with open(tmp, encoding="utf-8") as f:
            token = json.load(f)
        if not all(k in token for k in ("access_token", "refresh_token", "client_id")):
            raise ValueError("Niepelny token")
        os.replace(tmp, os.path.join(TOKENS, filename))  # stary plik znika dopiero teraz
        on_success(filename)
        status[pid] = {"state": "ok", "msg": "Token odnowiony"}
    except Exception as exc:
        status[pid] = {"state": "error", "msg": f"Logowanie nieudane: {type(exc).__name__} (szczegoly w konsoli)"}
        print("CareLink:", exc)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
        _busy.release()


def start(patient, filename, on_success):
    if not _busy.acquire(blocking=False):
        return False
    status[patient["id"]] = {"state": "running", "msg": "Trwa logowanie (okno Firefox)..."}
    threading.Thread(target=_run, args=(patient["id"], patient, filename, on_success), daemon=True).start()
    return True
