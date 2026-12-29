"""Статическая проверка конфигурации, не проверка сертификата домена."""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


class DeployConfig(unittest.TestCase):
    def test_receipt_ocr_in_both_images(self):
        for dockerfile in ("backend/Dockerfile", "backend/tools/pilot.Dockerfile"):
            runtime = (ROOT / dockerfile).read_text().rsplit("FROM ", 1)[-1]
            for package in ("tesseract-ocr", "tesseract-ocr-rus", "tesseract-ocr-eng"):
                self.assertIn(package, runtime.split(), dockerfile)
        for folder in ("backend", "frontend"):
            self.assertIn("**/.env*", (ROOT / folder / ".dockerignore").read_text().splitlines())

    def test_utf8(self):
        self.assertIn('charset="UTF-8"', (ROOT / "frontend/app/index.html").read_text(encoding="utf-8"))
        self.assertIn("charset utf-8;", (ROOT / "frontend/nginx.conf").read_text(encoding="utf-8"))
        for folder in ("frontend/app/src", "backend/app"):
            for path in (ROOT / folder).rglob("*"):
                if path.suffix in (".jsx", ".js", ".py", ".css"):
                    self.assertNotIn("\ufffd", path.read_text(encoding="utf-8"), str(path))

    def test_proxy_scheme(self):
        compose = (ROOT / "docker-compose.yml").read_text()
        caddy = (ROOT / "caddy/Caddyfile").read_text()
        nginx = (ROOT / "frontend/nginx.conf").read_text()
        self.assertIn("CADDY_HTTPS_PORT:-443}:443", compose)
        self.assertIn("{$DOMAIN} {", caddy)
        self.assertIn("header_up X-Forwarded-Proto {scheme}", caddy)
        self.assertIn("default $http_x_forwarded_proto;", nginx)
        self.assertIn("proxy_set_header X-Forwarded-Proto $forwarded_proto;", nginx)
