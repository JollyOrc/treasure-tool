"""US-2 | AC-2 to AC-5: brings pages to the web host by encrypted FTP."""
import ftplib
import io
import re
import ssl
import urllib.error
import urllib.request

from treasure import passwords

FRONT = b'<!DOCTYPE html>\n<meta charset="utf-8"><meta name="robots" content="noindex"><title></title>\n'


class PublishError(Exception):
    pass


def check_folder(folder: str, only_this_site=False):
    """US-2 | AC-3: the app may only write below one named folder.

    The top folder is allowed if the account sees nothing but this website.
    """
    if folder == "/" and only_this_site:
        return
    if not re.fullmatch(r"/?[\w.][\w.-]*(/[\w.][\w.-]*)*", folder, re.A) or {".", ".."} & set(folder.split("/")):
        raise ValueError(f"The folder on the web host is not usable: {folder!r}")


def fetch(url: str) -> bytes:
    """What a player's phone would get."""
    try:
        request = urllib.request.Request(url, headers={"User-Agent": "treasure-tool", "Cache-Control": "no-cache"})
        with urllib.request.urlopen(request, timeout=15) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        raise PublishError(f"the address answers with error {e.code}") from e
    except (OSError, ValueError) as e:
        reason = getattr(e, "reason", e)
        if isinstance(reason, ssl.SSLCertVerificationError):
            raise PublishError("the certificate of the address is not valid") from e
        raise PublishError(f"the address cannot be reached ({reason})") from e


class _Socket(ssl.SSLSocket):
    def unwrap(self):
        """Now and then the goodbye fails with TLS 1.3, although all data was sent (seen on GitHub's Linux).

        It need not stop the upload: the server still has to confirm the transfer, and every page is
        compared at its public address before it counts.
        """
        try:
            return super().unwrap()
        except ssl.SSLError as e:
            if "SHUTDOWN_WHILE_IN_INIT" not in str(e):
                raise


class _Connection(ftplib.FTP_TLS):
    """Many servers want file transfers to reuse the encryption of the login."""

    def __init__(self, **more):
        super().__init__(**more)
        self.context.sslsocket_class = _Socket

    def ntransfercmd(self, cmd, rest=None):
        conn, size = ftplib.FTP.ntransfercmd(self, cmd, rest)
        if self._prot_p:
            conn = self.context.wrap_socket(conn, server_hostname=self.host, session=self.sock.session)
        return conn, size


class Ftps:
    """Never replaces or deletes a page. The password is never sent in the clear."""

    def __init__(self, host, user, folder, only_this_site=False, port=21, context=None, password=passwords.load):
        """password: a function from user name to password or None."""
        check_folder(folder, only_this_site)
        self._host, self._user, self._folder, self._port = host, user, folder, port
        self._context, self._password = context, password

    def upload(self, pages: dict):
        """pages: code -> bytes. Returns (codes with other content, cause or None).

        Raises PublishError if nothing could be uploaded at all. A cause means
        that the connection broke on the way: some pages may be missing.
        """
        ftp, other = self._connect(), set()
        try:
            if "index.html" not in self._names(ftp, "."):
                self._put(ftp, "", FRONT)  # so that nobody can list the addresses
            for code, data in pages.items():
                if not self._new_folder(ftp, code):
                    there = self._get(ftp, f"{code}/index.html")
                    if there is not None or "index.html" in self._names(ftp, code):
                        if there != data:
                            other.add(code)
                        continue
                self._put(ftp, f"{code}/", data)
            return other, None
        except (ftplib.Error, OSError, EOFError) as e:
            return other, f"The upload stopped: {str(e) or 'connection lost'}"
        finally:
            ftp.close()

    def test(self):
        """US-4 | AC-1: signs in and looks at the folder; changes nothing."""
        ftp = self._connect()
        try:
            self._names(ftp, ".")
        except (ftplib.Error, OSError, EOFError) as e:
            raise PublishError(f"The folder cannot be read ({e or 'connection lost'})") from e
        finally:
            ftp.close()

    def _connect(self):
        try:
            password = self._password(self._user)
        except passwords.PasswordError as e:
            raise PublishError(str(e)) from e
        if not password:
            raise PublishError("There is no password for the web host yet. Enter it in the settings")
        ftp = _Connection(context=self._context or ssl.create_default_context(), timeout=30)
        try:
            ftp.connect(self._host, self._port)
            try:
                ftp.auth()
            except ftplib.Error as e:
                raise PublishError("The web host does not offer encryption. Nothing was sent") from e
            try:
                ftp.login(self._user, password, secure=False)  # encrypted since auth()
            except ftplib.error_perm:
                raise PublishError("The password for the web host was not accepted") from None
            ftp.prot_p()
            try:
                ftp.cwd(self._folder)
            except ftplib.error_perm as e:
                raise PublishError(f"The folder {self._folder} was not found on the web host") from e
            return ftp
        except ssl.SSLCertVerificationError as e:
            ftp.close()
            raise PublishError("The web host's identity could not be confirmed. Nothing was sent") from e
        except PublishError:
            ftp.close()
            raise
        except (ftplib.Error, OSError, EOFError) as e:
            ftp.close()
            raise PublishError(f"The web host cannot be reached ({e or 'connection lost'})") from e

    @staticmethod
    def _names(ftp, folder):
        try:
            return {n.rsplit("/", 1)[-1] for n in ftp.nlst(folder)}
        except ftplib.Error as e:
            if str(e).startswith(("450", "550")):  # some servers say this for an empty folder
                return set()
            raise

    @staticmethod
    def _new_folder(ftp, code):
        """True if it was made now, so it is certainly empty."""
        try:
            ftp.mkd(code)
            return True
        except ftplib.error_perm:
            return False

    @staticmethod
    def _get(ftp, path):
        """None if the file is missing or cannot be read."""
        out = io.BytesIO()
        try:
            ftp.retrbinary(f"RETR {path}", out.write)
        except ftplib.error_perm:
            return None
        return out.getvalue()

    @staticmethod
    def _put(ftp, folder, data):
        """The page appears under its name only when it is complete."""
        ftp.storbinary(f"STOR {folder}index.part", io.BytesIO(data))
        ftp.rename(f"{folder}index.part", f"{folder}index.html")
