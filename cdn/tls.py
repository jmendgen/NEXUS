"""One TLS context for every HTTPS request the CDN makes: certificates are always checked.

python.org builds of Python on macOS can ship without root certificates (until "Install Certificates.command"
is run), which makes every HTTPS request fail. Then the system bundle (/etc/ssl/cert.pem) or certifi is loaded
instead. Verification is never switched off: a site whose certificate can't be checked is an error.
"""
import ssl

CA_FILES = ("/etc/ssl/cert.pem",)


def make_context():
    ctx = ssl.create_default_context()
    if not ctx.cert_store_stats().get("x509_ca"):
        for path in CA_FILES:
            try:
                ctx.load_verify_locations(cafile=path)
                return ctx
            except (OSError, ssl.SSLError):
                pass
        try:
            import certifi  # noqa: PLC0415
            ctx.load_verify_locations(cafile=certifi.where())
        except Exception:  # noqa: BLE001
            pass
    return ctx


CONTEXT = make_context()
