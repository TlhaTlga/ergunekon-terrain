"""
terrain/provenance.py testleri.                                       (paket: tests, modül: test_provenance)

Künyenin işe yaraması için parmak izi iki şeyi doğru yapmalı:
  - içerik aynıysa AYNI kalmalı (yoksa her açılışta "değişmiş" deriz, uyarı anlamını yitirir)
  - içerik değişince DEĞİŞMELİ (yoksa farkı kaçırırız)
"""
import os
import time

from terrain.provenance import code_digest, config_digest, file_time, files_span


def test_ayar_parmak_izi_bicimden_bagimsiz_degerlere_bagli():
    a = {"profiles": {"arac": {"v": 40}}, "classes": [1, 2]}
    b = {"classes": [1, 2], "profiles": {"arac": {"v": 40}}}          # aynı değerler, başka sıra
    assert config_digest(a) == config_digest(b)
    assert config_digest(a) != config_digest({**a, "classes": [1, 3]})


def test_kod_parmak_izi_dosya_degisince_degisir(tmp_path):
    (tmp_path / "terrain").mkdir()
    f = tmp_path / "terrain" / "x.py"
    f.write_text("a = 1\n")
    d1 = code_digest(tmp_path)
    assert code_digest(tmp_path) == d1                                 # değişmedi: aynı
    f.write_text("a = 2\n")
    assert code_digest(tmp_path) != d1                                 # tek karakter: farklı
    f.write_text("a = 1\n")
    (tmp_path / "terrain" / "y.py").write_text("")                     # yeni (boş) dosya da değişikliktir
    assert code_digest(tmp_path) != d1
    (tmp_path / "service").mkdir()
    d2 = code_digest(tmp_path)
    (tmp_path / "service" / "viewer.html").write_text("<p>")          # görüntüleyici değişti: ALAN kodu değişmez
    assert code_digest(tmp_path) == d2


def test_dosya_tarihleri(tmp_path):
    assert file_time(tmp_path / "yok.tif") is None
    a, b = tmp_path / "a.tif", tmp_path / "b.tif"
    a.write_bytes(b"1"); b.write_bytes(b"2")
    now = time.time()
    os.utime(a, (now - 86400 * 30, now - 86400 * 30))                  # a: 30 gün önce inmiş
    span = files_span([a, b, tmp_path / "yok.tif"])
    assert span["files"] == 2 and span["first"] == file_time(a) and span["last"] == file_time(b)
    assert files_span([tmp_path / "yok.tif"]) is None
