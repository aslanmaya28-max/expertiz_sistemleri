# -*- coding: utf-8 -*-
"""Modül 4: 2026 MTV tarifesi, yıllık yakıt gideri ve ağsız gizleme."""
import io
import socket

import pdfplumber

from yerimebak_ai_v5.services import ownership_cost as oc
from yerimebak_ai_v5.services.valuation_report_pdf import build_pdf


def test_mtv_2026_bilinen_ornekler_ve_yil_siniri():
    # 2025 1.0 TSI (1-3 yaş, <=1300 cc): 5.750 - 6.902 TL
    m1 = oc.calculate_mtv_2026(year=2025, fuel="Benzin", engine_cc=1000, tariff_year=2026)
    assert m1["min"] == 5750 and m1["max"] == 6902 and m1["yasGrubu"] == "1-3"
    assert "İlk tescil yılı model yılı kabul edildi" in m1["not"]

    # 2022 1.6 Dizel (4-6 yaş, 1301-1600 cc): 7.510 - 9.012 TL
    m2 = oc.calculate_mtv_2026(year=2022, fuel="Dizel", engine_cc=1600, first_reg_year=2022, tariff_year=2026)
    assert m2["min"] == 7510 and m2["max"] == 9012 and m2["yasGrubu"] == "4-6"
    assert "İlk tescil yılı model yılı kabul edildi" not in m2["not"]

    # 2016 1.6 Benzin (2017 öncesi tescil, 7-11 yaş): tek tutar 4.354 TL (I/A)
    m3 = oc.calculate_mtv_2026(year=2016, fuel="Benzin", engine_cc=1600, first_reg_year=2016, tariff_year=2026)
    assert m3["min"] == 4354 and m3["max"] == 4354

    # 2025 Elektrikli 160 kW (1-3 yaş): 14.586 - 17.505 TL (%25 kuralı)
    m4 = oc.calculate_mtv_2026(year=2025, fuel="Elektrik", ev_kw=160, tariff_year=2026)
    assert m4["min"] == 14586 and m4["max"] == 17505
    assert "Elektrikli" in m4["not"]

    # 2026 dışında yıl -> MTV satırı gösterilmez
    assert oc.calculate_mtv_2026(year=2025, fuel="Benzin", engine_cc=1000, tariff_year=2027) is None
    # Elektrikli araçta kW yoksa uydurma yok
    assert oc.calculate_mtv_2026(year=2025, fuel="Elektrik", ev_kw=None, tariff_year=2026) is None


def test_yakit_fiyati_yoksa_satir_gizli_ve_toplam_etiketli():
    ai_data = {
        "tuketim": {"deger": 5.8, "birim": "L/100 km", "kaynakUrl": "https://www.skoda.com.tr/kamiq"},
    }
    res = oc.build_ownership_cost(
        brand="Skoda", model="Kamiq", year=2025, km=18000, package="1.0 TSI Premium",
        fuel="Benzin", piyasa_degeri=1_810_000, tariff_year=2026,
        fuel_prices={}, ai_data=ai_data, allow_network=False,
    )
    assert res["mtv"] is not None
    assert res["yakit"] is None
    assert "bakim" not in res and "alternatifler" not in res
    assert res["toplam"]["eksikKalemVar"] is True
    assert "Gösterilen kalemler" in res["toplam"]["etiket"]
    assert res["toplam"]["min"] == 5750 and res["toplam"]["max"] == 6902

    # Yakıt fiyatı verilince 15.000 km x 5.8 / 100 x 45 = 39.150 -> 39.200 TL
    res2 = oc.build_ownership_cost(
        brand="Skoda", model="Kamiq", year=2025, km=18000, package="1.0 TSI Premium",
        fuel="Benzin", piyasa_degeri=1_810_000, tariff_year=2026,
        fuel_prices={"benzin": 45.0, "effective_date": "2026-12-01", "note": "EPDK"},
        ai_data=ai_data, allow_network=False,
    )
    assert res2["yakit"]["min"] == 39200
    assert res2["toplam"]["eksikKalemVar"] is False
    assert res2["toplam"]["min"] == 5750 + 39200


def test_ag_yokken_yalniz_mtv_gosterilir_ve_ag_cagrisi_yapilmaz(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "")

    def forbidden(*args, **kwargs):
        raise AssertionError("OPENROUTER_API_KEY boşken ağ çağrısı yapılmamalı")

    monkeypatch.setattr(socket.socket, "connect", forbidden)
    res = oc.build_ownership_cost(
        brand="Skoda", model="Kamiq", year=2025, km=18000, package="1.0 TSI", fuel="Benzin", piyasa_degeri=1_810_000,
        tariff_year=2026,
    )
    # MTV resmî tarifeden (yapay zekâsız) hesaplanır; yakıt satırı kaynaksız olduğu için gizli.
    assert res["mtv"]["min"] == 5750 and res["yakit"] is None
    assert res["toplam"]["eksikKalemVar"] is True
    # Tarife yılı dışında ve motor hacmi bilinmiyorsa bölüm hiç yok.
    assert oc.build_ownership_cost(brand="Skoda", model="Kamiq", year=2025, km=18000, package="Premium",
                                   fuel="Benzin", tariff_year=2026) is None


def test_modul_4_pdf_enflasyon_sonrasi_yerlesir():
    ai_data = {
        "tuketim": {"deger": 5.8, "birim": "L/100 km", "kaynakUrl": "https://www.skoda.com.tr/kamiq"},
    }
    maliyet = oc.build_ownership_cost(
        brand="Skoda", model="Kamiq", year=2025, km=18000, package="1.0 TSI Premium",
        fuel="Benzin", piyasa_degeri=1_810_000, tariff_year=2026,
        fuel_prices={"benzin": 45.0, "effective_date": "2026-12-01", "note": "EPDK"},
        ai_data=ai_data, allow_network=False,
    )
    report = {
        "arac": {"marka": "Skoda", "model": "Kamiq", "yil": 2025, "km": 18000, "yakit": "Benzin", "vites": "Otomatik", "ilanFiyati": 1795000},
        "degerleme": {"temizPiyasaDegeri": 1810000, "aiDegeri": 1810000, "piyasaDegeri": 1810000, "toplamDegerKaybiTutar": 0,
                      "tavsiyeFiyat": 1750000, "adilFiyatAraligi": {"min": 1645000, "max": 1970000}, "kalemler": []},
        "piyasa": {"emsalSayisi": 5, "ortalama": 1810000, "medyan": 1810000, "kaynaklar": []},
        "getiri": {"aylikEnflasyonYuzde": 1.0, "yillikEnflasyonYuzde": 12.7, "alisFiyati": 1750000,
                   "altiAy": {"ay": 6, "tahminiDeger": 1850000, "getiriTl": 100000, "getiriYuzde": 5.7},
                   "birYil": {"ay": 12, "tahminiDeger": 1940000, "getiriTl": 190000, "getiriYuzde": 10.9},
                   "aciklama": "Tahmin."},
        "sahipOlmaMaliyeti": maliyet,
        "rapor": {"id": "m4", "report_no": "YD 2026-000046", "created_at": "2026-12-03T10:00:00+00:00",
                  "verification_code": "YD-MOD4-0046"},
    }
    with pdfplumber.open(io.BytesIO(build_pdf(report))) as doc:
        text = " ".join("\n".join(p.extract_text() or "" for p in doc.pages).split())
    assert text.index("Enflasyona göre değer tahmini") < text.index("Alırsanız yıllık sabit giderler")
    assert "MTV (yıllık motorlu taşıtlar vergisi)" in text
    assert "5.750 – 6.902 TL" in text
    assert "39.200 TL" in text
    assert "Bu bütçeye alternatifler" not in text
