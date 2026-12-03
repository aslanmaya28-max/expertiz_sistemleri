# -*- coding: utf-8 -*-
"""Piyasa takibi: arabam.com arama sonuç listesinin ayrıştırılması."""
from yerimebak_ai_v5.api.v1.endpoints.market_admin import _known_brands
from yerimebak_ai_v5.services.manual_market import _split_model, parse_search_page

# Sayfa metni (innerText): hücreler alt alta, araya sekme+satır sonu girer.
DIKEY = (
    "\t\nSeat Arona 1.0 EcoTSI Xperience\n\t\nAKBAŞ OTOMOTİV'DEN HATASIZ ARONA\n\t\n2024\n\t\n85.000 KM\n\t\nMavi\n"
    "\t\n1.440.000 TL\n\t\n01 Aralık 2026\n\t\nSakarya\nArifiye\n"
    "\t\nSeat Arona 1.0 EcoTSI Style\n\t\nSahibinden temiz\n\t\n2023\n\t\n55.000 KM\n\t\nBeyaz\n"
    "\t\n1.375.000 TL\n\t\n02 Aralık 2026\n\t\nİstanbul\nKadıköy\n"
)

# Ctrl+C kopyası: hücreler sekmeyle yan yana; indirimli ilanda eski ve yeni fiyat birlikte.
YATAY = (
    "Mercedes - Benz C 200 d AMG\tSATILIK C 200 d 160 hp\t2022\t60.000 KM\tSiyah\t2.900.000 TL 2.750.000 TL"
    "\t28 Kasım 2026\tAnkara\n"
)


def test_dikey_sayfa_metni():
    r = parse_search_page(DIKEY, _known_brands())
    assert r["marka"] == "Seat" and r["atlanan"] == 0
    assert [(s["seri"], s["model"], s["yil"], s["km"], s["fiyat"], s["ilan_tarihi"], s["il"]) for s in r["satirlar"]] == [
        ("Arona", "1.0 EcoTSI Xperience", 2024, 85000, 1440000, "2026-12-01", "Sakarya"),
        ("Arona", "1.0 EcoTSI Style", 2023, 55000, 1375000, "2026-12-02", "İstanbul"),
    ]
    assert len({s["iz"] for s in r["satirlar"]}) == 2


def test_yatay_kopya_indirimli_fiyat_ve_tireli_marka():
    r = parse_search_page(YATAY, _known_brands())
    (s,) = r["satirlar"]
    assert r["marka"] == "Mercedes-Benz"
    assert (s["seri"], s["model"], s["fiyat"], s["beygir"]) == ("C", "200 d AMG", 2750000, 160)


def test_ayni_liste_iki_kez_ayni_iz():
    a = parse_search_page(DIKEY, _known_brands())["satirlar"]
    b = parse_search_page(DIKEY + "\n", _known_brands())["satirlar"]
    assert [s["iz"] for s in a] == [s["iz"] for s in b]


def test_marka_ayirma():
    markalar = _known_brands()
    assert _split_model("Seat Arona 1.0 EcoTSI Style", markalar) == ("Seat", "Arona", "1.0 EcoTSI Style")
    assert _split_model("Land Rover Range Rover Evoque 1.5", markalar)[:2] == ("Land Rover", "Range")
    assert _split_model("Bilinmez Model X 1.6", []) == ("Bilinmez", "Model", "X 1.6")


def test_sahibinden_listesinde_marka_alani_yok():
    assert "marka" not in parse_search_page("ilgisiz metin\n", _known_brands())
