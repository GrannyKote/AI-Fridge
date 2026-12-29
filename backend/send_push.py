"""Single scheduler tick. Dry-run unless explicitly enabled AND invoked with --send."""
import argparse
import json
import logging
from pathlib import Path
import re

from app.config import settings
from app.services import push
from app.services.push_dispatch import run


def live_transport():
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
    from pywebpush import Vapid, WebPushException, webpush
    from requests import Session

    path = Path(settings.push_private_key_file)
    if (not settings.push_send_enabled or not push.enabled() or not path.is_absolute()
            or not path.is_file() or not re.fullmatch(
                r"mailto:[a-zA-Z0-9._+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}", settings.push_subject)):
        raise ValueError("Invalid sender configuration")
    # No from_file fallback: a missing file must never create a replacement key.
    signer = Vapid.from_pem(path.read_bytes())
    if signer.public_key.public_bytes(Encoding.X962, PublicFormat.UncompressedPoint) != push._decode(
            settings.push_public_key, 65):
        raise ValueError("Mismatched VAPID configuration")
    push.cipher()  # Fail before claiming any deliveries if the storage key cannot load.

    class DirectSession(Session):
        def post(self, url, **kwargs):
            if not push.valid_endpoint(url):
                raise ValueError("Unsupported provider")
            kwargs["allow_redirects"] = False
            return super().post(url, **kwargs)

    def send(info, message):
        with DirectSession() as session:
            session.trust_env = False
            try:
                return webpush(subscription_info=info, data=json.dumps(message, ensure_ascii=False),
                    vapid_private_key=signer, vapid_claims={"sub": settings.push_subject},
                    requests_session=session, timeout=5, ttl=900, verbose=False).status_code
            except WebPushException as error:
                return getattr(error.response, "status_code", None)
    return send


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--send", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.send and (not settings.push_send_enabled or not push.enabled()):
            print('{"disabled":true}')
            return 2
        stats = run(transport=live_transport() if args.send else None)
        print(json.dumps(stats, sort_keys=True))
        return int(bool(stats["failed"]))
    except Exception:
        print('{"error":"push_unavailable"}')
        return 2


if __name__ == "__main__":
    logging.disable(logging.CRITICAL)
    raise SystemExit(main())
