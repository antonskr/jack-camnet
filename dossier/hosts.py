"""Temporary public hosting for an image, needed by Yandex CBIR by URL."""
import hashlib

from .net import TransportError

CATBOX = "https://catbox.moe/user/api.php"


def _multipart(blob):
    boundary = "----dossier" + hashlib.md5(blob[:64]).hexdigest()
    head = (f"--{boundary}\r\nContent-Disposition: form-data; "
            f'name="reqtype"\r\n\r\nfileupload\r\n'
            f"--{boundary}\r\nContent-Disposition: form-data; "
            f'name="fileToUpload"; filename="face.jpg"\r\n'
            f"Content-Type: image/jpeg\r\n\r\n").encode()
    tail = f"\r\n--{boundary}--\r\n".encode()
    return head + blob + tail, f"multipart/form-data; boundary={boundary}"


def upload(transport, path):
    """Upload a file to catbox, return a public https URL."""
    with open(path, "rb") as f:
        blob = f.read()
    body, ctype = _multipart(blob)
    try:
        resp = transport.fetch(CATBOX, data=body, headers={"Content-Type": ctype},
                               via="direct")
    except TransportError as e:
        raise RuntimeError(f"хостинг недоступен: {e.reason}")
    url = resp.text.strip()
    if not url.startswith("http"):
        raise RuntimeError(f"хостинг ответил: {url[:80]}")
    return url
