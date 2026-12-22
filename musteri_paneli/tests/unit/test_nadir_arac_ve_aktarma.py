# -*- coding: utf-8 -*-
"""Az ilanlı araçlar (G serisi, Tata, Lada) ve ilan sayfası metninden kesin kuralla okuma."""
from yerimebak_ai_v5.services import listing_extract as extract, rare_vehicles, web_market_reference as wmr

G63 = {"brand": "Mercedes-Benz", "model": "G Serisi", "package": "G 63 AMG", "year": 2016, "km": 80000}


def _ilan(no, fiyat, yil=2016, km=80000, paket="G 63 AMG"):
    url = f"https://www.arabam.com/ilan/{no}"
    return url, {"url": url, "fiyat_tl": fiyat, "yil": yil, "km": km, "paket": paket}


def _sonuc(*ilanlar):
    return {"listings": [i for _u, i in ilanlar], "cost": 0,
            "sources": {u: f"{i['fiyat_tl']:,}".replace(",", ".") + " TL" for u, i in ilanlar}}


def test_model_adlari():
    assert rare_vehicles.canonical_model({"brand": "Mercedes", "model": "G Kasa"}) == "G Serisi"
    assert rare_vehicles.canonical_model({"brand": "Tata", "model": "Vesta"}) == "Vista"
    assert rare_vehicles.canonical_model({"brand": "Lada", "model": "Vesta"}) == "Vesta"
    assert rare_vehicles.canonical_model({"brand": "Renault", "model": "Clio"}) == "Clio"


def test_g_surumleri_karismaz():
    url, ilan = _ilan(1, 12_000_000, paket="G 350 d")
    assert wmr.verify(ilan, {url: "12.000.000 TL"}, G63) == "sürüm farklı"
    url, ilan = _ilan(2, 12_000_000)
    assert wmr.verify(ilan, {url: "12.000.000 TL"}, G63) is None


def test_nadir_arac_ucuncu_turda_bulunur(monkeypatch):
    monkeypatch.setenv("WEB_PRICE_CACHE_HOURS", "0")
    uzak = [_ilan(1, 10_000_000, 2013, 250000), _ilan(2, 13_000_000, 2019, 20000), _ilan(3, 12_000_000, 2016, 290000)]
    sorgular = []

    def search(query):
        sorgular.append(query)
        return _sonuc(*uzak) if "G Class" in query else {"listings": [], "sources": {}, "cost": 0}

    ref = wmr.get_reference(G63, search=search)
    assert ref["found"] and ref["count"] == 3 and ref["scope"]["rare"]
    assert ref["confidence"] <= 45
    assert "nadir_arac" in [f["kod"] for f in ref["kontrol"]]


SAYFA = """Mercedes G 63 AMG sahibinden
12.750.000 TL
İstanbul / Kadıköy / Caferağa Mh.
İlan No\t1234567890
Marka\tMercedes - Benz
Seri\tG Serisi
Model\tG 63 AMG
Yıl\t2016
KM\t80.000
Boyalı veya Değişen Parça
Lokal Boyalı Parçalar
Sol Ön Kapı
Boyalı Parçalar
Sağ Ön Çamurluk
Sol Ön Kapı
Değişen Parçalar
Motor Kaputu
Açıklama
Tavan döşemesi yeni. 0532 111 22 33
Tramer: 45.000 TL
"""


def test_sayfa_metni_anahtarsiz_okunur(monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    out = extract.from_text(SAYFA)
    assert out["parts"] == {"solOnKapi": "lokal_boyali", "sagOnCamurluk": "boyali", "kaput": "degisen"}
    v = out["vehicle"]
    assert (v["brand"], v["model"], v["year"], v["km"]) == ("Mercedes-Benz", "G Serisi", 2016, 80000)
    assert v["price"] == 12_750_000 and v["tramer_amount"] == 45000


def test_baslik_listesi_tek_basina_parca_uretmez():
    assert extract.declared_fields("Orijinal\nLokal Boyalı\nBoyalı\nDeğişen\nAçıklama\nTavan döşemesi yeni") == {}


def test_uzun_sayfa_kisalir_ve_telefon_silinir():
    uzun = "menü satırı\n" * 3000 + SAYFA
    kisa = extract.compact(uzun)
    assert len(kisa) <= extract.MAX_MODEL_TEXT and "Değişen Parçalar" in kisa and "0532" not in kisa


def _parcalar(metin):
    return {k: v["deger"] for k, v in extract.declared_fields(metin).items()}


def test_parca_adi_durumdan_once_yaziyorsa_kaymaz():
    assert _parcalar("Motor Kaputu\nBoyalı\nTavan\nOrijinal\nSol Ön Kapı\nDeğişen\nSağ Ön Kapı\nOrijinal") == {
        "parts.kaput": "boyali", "parts.solOnKapi": "degisen"}
    # Belirsiz düzende yalnız açık "... Parçalar" başlığı sayılır.
    assert _parcalar("Arka Tampon\nOrijinal\nBoyalı\nTavan\nDeğişen Parçalar\nMotor Kaputu") == {"parts.kaput": "degisen"}


def test_uzun_metinde_boya_bolumu_kaybolmaz():
    uzun = "\n".join(["m" * 150] * 130) + "\nBoyalı Parçalar\nTavan\n"
    kisa = extract.compact(uzun)
    assert "Boyalı Parçalar\nTavan" in kisa and len(kisa) <= extract.MAX_MODEL_TEXT


def test_marka_yazimi_ve_g_kodu():
    assert rare_vehicles.names({"brand": "Mercedes - Benz", "model": "G Serisi"})[1] == "G Class"
    assert rare_vehicles.version_code("Mercedes-Benz", "G Serisi 63 AMG") == "63"
    assert rare_vehicles.version_code("Mercedes-Benz", "mercedes-benz-g-serisi-g-350-d") == "350"


def test_nadir_arac_bes_emsalle_de_dusuk_guven():
    from yerimebak_ai_v5.services.valuation_service import confidence_level

    assert confidence_level(80, [{"kod": "nadir_arac"}]) == "dusuk"
