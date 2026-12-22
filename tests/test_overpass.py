"""Overpass yedek sunucu testi (terrain/sources/osm.py → _overpass). Ağa çıkmaz: urlopen taklit edilir."""
import io
import json
import urllib.error

import pytest

from terrain.sources import osm


def test_ilk_sunucu_cokunce_siradakine_gecilir(monkeypatch):
    tried = []

    def fake_urlopen(req, timeout):
        tried.append(req.full_url)
        if len(tried) == 1:                                    # ana sunucu: 502
            raise urllib.error.HTTPError(req.full_url, 502, "Bad Gateway", {}, None)
        return io.BytesIO(json.dumps({"elements": [1, 2]}).encode())

    monkeypatch.setattr(osm.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(osm.time, "sleep", lambda s: None)
    assert osm._overpass("q", "deneme", timeout=1) == {"elements": [1, 2]}
    assert tried == osm.OVERPASS_URLS[:2]                      # beklemeden doğrudan ikinci sunucu


def test_hepsi_cokerse_anlasilir_hata(monkeypatch):
    def fake_urlopen(req, timeout):
        raise urllib.error.HTTPError(req.full_url, 502, "Bad Gateway", {}, None)

    monkeypatch.setattr(osm.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(osm.time, "sleep", lambda s: None)
    with pytest.raises(RuntimeError, match="Overpass"):
        osm._overpass("q", "deneme", timeout=1, retries=2)
