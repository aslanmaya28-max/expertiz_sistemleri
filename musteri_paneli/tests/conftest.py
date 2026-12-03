"""Ortak test ayarı: testler gerçek şikâyet aramasına (ağ) çıkmaz."""
import pytest


@pytest.fixture(autouse=True)
def _eposta_kotasi_test_ortami(monkeypatch):
    # Aynı localhost IP'sinden yüzlerce bağımsız hesap kuran testler birbirini
    # kilitlemesin. Güvenlik senaryoları kendi gerçek sınırlarını ayrıca kurar.
    monkeypatch.setenv('KAYIT_IP_SINIRI', '10000')
    monkeypatch.setenv('EPOSTA_IP_SINIRI', '10000')
    monkeypatch.setenv('EPOSTA_HESAP_SINIRI', '10000')


@pytest.fixture(autouse=True)
def _yakit_fiyati_cekimi_kapali(monkeypatch):
    # Otomatik pompa fiyatı çekimi testlerde ağa çıkmaz; davranış testleri açıkça açar.
    monkeypatch.setenv('FUEL_PRICES_AUTO', '0')


@pytest.fixture(autouse=True)
def _ek_masraf_aramasi_kapali(monkeypatch):
    # Yeni ağ sınırı varsayılan testlerde kapalı; davranış testleri açıkça açar.
    monkeypatch.setenv('RISK_COST_SEARCH_LIMIT', '0')


@pytest.fixture(autouse=True)
def _sikayet_aramasi_kapali(monkeypatch):
    # Risk aramasını taklit eden testler yalnız `_search`'ü değiştirir; ikinci (Türkçe şikâyet)
    # araması varsayılan olarak boş döner. Bu davranışı sınayan testler kendi sahtesini kurar.
    from yerimebak_ai_v5.services import vehicle_risk
    monkeypatch.setattr(vehicle_risk, "_search_complaints",
                        lambda query, client: {"complaints": [], "cited": {}, "cost": 0})


@pytest.fixture(autouse=True)
def _kasa_sorgusu_kapali(monkeypatch):
    # Kasa (nesil) sorgusu testlerde ağa çıkmaz; davranışı sınayan testler kendi sahtesini kurar.
    from yerimebak_ai_v5.services import vehicle_generation
    gercek = getattr(vehicle_generation.get_generation, "gercek", vehicle_generation.get_generation)

    def kapali(vehicle, timeout=25.0):
        return {"bulundu": False}

    kapali.gercek = gercek  # davranışı sınayan testler gerçek fonksiyonu buradan alır
    monkeypatch.setattr(vehicle_generation, "get_generation", kapali)


@pytest.fixture(autouse=True)
def _piyasa_takibi_bos(request, monkeypatch):
    # Birim testleri veritabanına bağlanmaya çalışmasın; piyasa takibini sınayan entegrasyon testi gerçeğini kullanır.
    if "test_piyasa_takibi" in request.node.nodeid:
        return
    from yerimebak_ai_v5.services import manual_market
    monkeypatch.setattr(manual_market, "find", lambda vehicle, **kw: [])
