# -*- coding: utf-8 -*-
"""Otomatik pompa fiyatı (04.12.2026): kaynak ayrıştırma ve rapora giden fiyatın seçimi."""
from datetime import datetime, timedelta, timezone

from yerimebak_ai_v5.services import fuel_price_feed as feed
from yerimebak_ai_v5.services import pricing_service as ps

PO_HTML = """
<table><thead><tr><th>Şehir</th><th>V/Max Kurşunsuz 95</th><th>V/Max Diesel</th><th>Gazyağı</th>
<th>Kalorifer Yakıtı</th><th>Fuel Oil</th><th>PO/gaz Otogaz</th></tr></thead><tbody>
<tr class="price-row" data-disctrict-id="03431" data-disctrict-name="ISTANBUL (AVRUPA)"><td>ISTANBUL (AVRUPA)</td>
<td><span class="with-tax">72.70</span><span class="without-tax">60.59</span> TL/LT</td>
<td><span class="with-tax">91.50</span><span class="without-tax">76.25</span> TL/LT</td>
<td><span class="with-tax">79.78</span><span class="without-tax">66.49</span> TL/LT</td>
<td><span class="with-tax">62.25</span><span class="without-tax">51.88</span> TL/KG</td>
<td><span class="with-tax">47.92</span><span class="without-tax">39.94</span> TL/KG</td>
<td><span class="with-tax">46.50</span><span class="without-tax">38.75</span> TL/LT</td></tr>
<tr class="price-row" data-disctrict-name="ISTANBUL (ANADOLU)"><td>ISTANBUL (ANADOLU)</td>
<td><span class="with-tax">72.50</span> TL/LT</td><td><span class="with-tax">91.30</span> TL/LT</td>
<td><span class="with-tax">79.77</span> TL/LT</td><td><span class="with-tax">62.2</span> TL/KG</td>
<td><span class="with-tax">47.9</span> TL/KG</td><td><span class="with-tax">46.3</span> TL/LT</td></tr>
</tbody></table>
"""


def test_po_tablosundan_kdv_dahil_avrupa_fiyatlari():
    assert feed.parse_po(PO_HTML) == {"benzin": 72.7, "dizel": 91.5, "lpg": 46.5}
    # Yapı değişirse uydurma yok.
    assert feed.parse_po("<html>bakım</html>") == {}
    assert feed.parse_po(PO_HTML.replace("72.70", "7270.00")) == {"dizel": 91.5, "lpg": 46.5}


def test_opet_ilce_ortancasi_benzin_ve_motorin():
    data = [{"prices": [{"productCode": "A100", "amount": 72.49}, {"productCode": "A128", "amount": 91.22},
                        {"productCode": "A121", "amount": 95.0}]},
            {"prices": [{"productCode": "A100", "amount": 72.69}, {"productCode": "A128", "amount": 91.42}]},
            {"prices": [{"productCode": "A100", "amount": 72.59}, {"productCode": "A128", "amount": "x"}]}]
    assert feed.parse_opet(data) == {"benzin": 72.59, "dizel": 91.32}
    assert feed.parse_opet({"hata": 1}) == {}


def _iso(hours_ago: float) -> str:
    return (datetime.now(timezone.utc) - timedelta(hours=hours_ago)).isoformat()


def test_rapor_once_otomatik_fiyati_kullanir_eksikte_admin_degeri(monkeypatch):
    manual = {"benzin": 40.0, "dizel": 41.0, "lpg": None, "elektrik": 9.5, "effective_date": "2026-11-01", "note": "elle"}
    monkeypatch.setattr(ps, "get_pricing_settings", lambda: {"fuel_prices": manual})
    auto = {"benzin": 72.7, "dizel": 91.5, "lpg": 46.5, "effective_date": "2026-12-04", "fetched_at": _iso(1),
            "note": "Petrol Ofisi İstanbul (Avrupa) pompa fiyatı (KDV dahil), otomatik güncellenir"}
    monkeypatch.setattr(ps, "refresh_fuel_prices_auto", lambda force=False: auto)
    fp = ps.get_fuel_prices()
    assert (fp["benzin"], fp["dizel"], fp["lpg"], fp["elektrik"]) == (72.7, 91.5, 46.5, 9.5)
    assert fp["effective_date"] == "2026-12-04" and "otomatik" in fp["note"]

    # 7 günden eski otomatik fiyat kullanılmaz; admin değeri döner.
    monkeypatch.setattr(ps, "refresh_fuel_prices_auto", lambda force=False: {**auto, "fetched_at": _iso(24 * 8)})
    assert ps.get_fuel_prices() is manual
    # Otomatik hiç yoksa da admin değeri.
    monkeypatch.setattr(ps, "refresh_fuel_prices_auto", lambda force=False: None)
    assert ps.get_fuel_prices() is manual


def test_yenileme_taze_kayitta_ve_kapaliyken_aga_cikmaz(monkeypatch):
    calls = []
    monkeypatch.setattr(feed, "fetch_current", lambda timeout=8.0: calls.append(1) or None)
    monkeypatch.setattr(ps, "_read_setting", lambda key: {"benzin": 70.0, "fetched_at": _iso(2)})
    assert ps.refresh_fuel_prices_auto()["benzin"] == 70.0 and calls == []
    # Eski kayıt ama otomatik çekim kapalı (testlerin varsayılanı): ağ yok.
    monkeypatch.setattr(ps, "_read_setting", lambda key: {"benzin": 70.0, "fetched_at": _iso(30)})
    assert ps.refresh_fuel_prices_auto()["benzin"] == 70.0 and calls == []
    # Açıkken eski kayıt yenilenmeye çalışılır; kaynak okunamazsa son kayıt korunur.
    monkeypatch.setenv("FUEL_PRICES_AUTO", "1")
    monkeypatch.setattr(ps, "_fuel_last_attempt", None)
    assert ps.refresh_fuel_prices_auto()["benzin"] == 70.0 and calls == [1]
    # Başarısız denemeden hemen sonra kaynak tekrar yorulmaz.
    assert ps.refresh_fuel_prices_auto()["benzin"] == 70.0 and calls == [1]
