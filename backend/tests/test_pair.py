import re

import pytest

from app import pair
from app.config import settings


class _Req:
    def __init__(self, headers=None, query=None):
        self.headers = {"host": "demo.example.com", **(headers or {})}
        self.query_params = query or {}

        class _U:
            scheme = "https"
        self.url = _U()


def test_public_home_never_carries_the_token(monkeypatch):
    monkeypatch.setattr(settings, "app_token", "s3cret-token-value")
    anon = _Req()
    assert "t=" not in pair.pair_url(anon)                         # the QR on a public page has no key in it
    assert "s3cret" not in pair.home_html(anon) and "s3cret" not in pair.pair_html(anon, "")
    assert "Enter your access code" in pair.pair_html(anon, "")     # the pair page asks for the code instead


def test_owner_with_the_token_gets_a_qr_that_carries_it(monkeypatch):
    monkeypatch.setattr(settings, "app_token", "s3cret-token-value")
    owner = _Req(query={"token": "s3cret-token-value"})
    assert "t=s3cret-token-value" in pair.pair_url(owner)
    assert pair.authed(_Req(headers={"x-equal-token": "s3cret-token-value"}))
    assert not pair.authed(_Req(query={"token": "wrong"}))


def test_no_token_configured_keeps_the_open_behaviour(monkeypatch):
    monkeypatch.setattr(settings, "app_token", "")
    assert pair.pair_url(_Req()).endswith("/pair") and pair.authed(_Req())
