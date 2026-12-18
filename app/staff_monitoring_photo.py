"""Bounded public profile-photo retrieval with an initials fallback at the PDF layer."""
import http.client
import ipaddress
import socket
import ssl
from io import BytesIO
from urllib.parse import parse_qs, quote, urlencode, urljoin, urlsplit
from PIL import Image, ImageOps, UnidentifiedImageError

MAX_BYTES = 2 * 1024 * 1024


class PublicHTTPSConnection(http.client.HTTPSConnection):
    def __init__(self, host, address):
        super().__init__(host, timeout=2, context=ssl.create_default_context())
        self.address = address

    def connect(self):
        raw = socket.create_connection((self.address, 443), self.timeout)
        try:
            self.sock = self._context.wrap_socket(raw, server_hostname=self.host)
        except Exception:
            raw.close()
            raise


def profile_photo(url):
    """No credentials, local addresses, unbounded downloads or retained image metadata."""
    if not url:
        return None
    try:
        parts = urlsplit(url)
        if parts.hostname == 'drive.google.com':
            file_id = parse_qs(parts.query).get('id', [''])[0]
            if '/file/d/' in parts.path:
                file_id = parts.path.split('/file/d/', 1)[1].split('/')[0]
            if file_id:
                url = 'https://drive.google.com/thumbnail?' + urlencode({'id': file_id, 'sz': 'w256'})
        for _ in range(4):
            parts = urlsplit(url)
            if parts.scheme != 'https' or not parts.hostname or parts.username or parts.password or parts.port not in {None, 443}:
                return None
            addresses = {row[4][0] for row in socket.getaddrinfo(parts.hostname, 443, type=socket.SOCK_STREAM)}
            if not addresses or any(not ipaddress.ip_address(address).is_global for address in addresses):
                return None
            connection = PublicHTTPSConnection(parts.hostname, sorted(addresses)[0])
            try:
                path = quote(parts.path or '/', safe='/%:@!$&\'()*+,;=-._~') + ('?' + parts.query if parts.query else '')
                connection.request('GET', path, headers={'Accept': 'image/*', 'User-Agent': 'PathExaminations/StaffFeedback'})
                response = connection.getresponse()
                if response.status in {301, 302, 303, 307, 308}:
                    target = response.getheader('Location')
                    if not target:
                        return None
                    url = urljoin(url, target)
                    continue
                if response.status != 200:
                    return None
                length = response.getheader('Content-Length')
                if length and (not length.isdigit() or int(length) > MAX_BYTES):
                    return None
                payload = response.read(MAX_BYTES + 1)
                if len(payload) > MAX_BYTES:
                    return None
            finally:
                connection.close()
            with Image.open(BytesIO(payload)) as original:
                if original.width * original.height > 16000000:
                    return None
                photo = ImageOps.fit(ImageOps.exif_transpose(original).convert('RGB'), (256, 256))
                photo.info.clear()
                output = BytesIO(); photo.save(output, format='PNG')
                return output.getvalue()
        return None
    except (OSError, ValueError, http.client.HTTPException, UnidentifiedImageError, Image.DecompressionBombError):
        return None
