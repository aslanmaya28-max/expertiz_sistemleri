"""YerimeBak piyasa takibi: admin'in yapıştırdığı arama listesi (verisi az olan modeller)."""
import pytest

from .test_dispatch_flow import client, customer_token, admin_token, _auth, TEST_DB  # noqa: F401

pytestmark = pytest.mark.skipif(not TEST_DB, reason='TEST_DATABASE_URL tanımlı değil')

# Gerçek ilan metni yerine aynı biçimde uydurma satırlar (depo herkese açık)
SAYFA = (
    '"Arazi, SUV & Pickup MG Fiyatları & Modelleri"\naramanızda\n3 ilan\nbulundu.\n'
    'ORNEK GALERI 2024 MG HS LUXURY #1000000001\tHS\t1.5 T-GDI\t\nORNEK GALERI 2024 MG HS LUXURY\n'
    '2024\t40.000\tSiyah\t\n1.670.000 TL\n02 Kasım\n2026\tİstanbul\nBahçelievler\n'
    'ORNEK 2024 YENI HS 170 HP #1000000002\tHS\t1.5 T-GDI\t\nORNEK 2024 YENI HS 170 HP\n'
    '2024\t30.000\tGri\t\n1.900.000 TL\n01 Kasım\n2026\tAnkara\nÇankaya\n'
    'ORNEK 2023 HS 162HP #1000000003\tHS\t1.5 T-GDI\t\nORNEK 2023 HS 162HP\n'
    '2023\t60.000\tBeyaz\t\n1.600.000 TL\n31 Ekim\n2026\tİzmir\nKarşıyaka\n'
)


def test_yalniz_admin_erisir(client, customer_token):
    h = _auth(customer_token)
    assert client.post('/api/v1/admin/market/manual/preview', headers=h, json={'text': SAYFA}).status_code == 403
    assert client.get('/api/v1/admin/market/gaps', headers=h).status_code == 403


def test_onizleme_kayit_ve_tekrar(client, admin_token):
    h = _auth(admin_token)
    r = client.post('/api/v1/admin/market/manual/preview', headers=h, json={'text': SAYFA})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body['marka'] == 'MG' and len(body['satirlar']) == 3
    satir = body['satirlar'][1]
    assert (satir['seri'], satir['yil'], satir['km'], satir['fiyat'], satir['beygir']) == ('HS', 2024, 30000, 1_900_000, 170)
    assert satir['ilan_tarihi'] == '2026-11-01' and satir['il'] == 'Ankara'
    assert 'ORNEK' not in str(body['satirlar']) and '1000000002' not in str(body['satirlar'])  # başlık / ilan no saklanmaz
    saved = client.post('/api/v1/admin/market/manual/save', headers=h, json={'brand': 'MG', 'satirlar': body['satirlar']})
    assert saved.json() == {'eklenen': 3, 'tekrar': 0, 'kendi_ilani': 0}
    again = client.post('/api/v1/admin/market/manual/save', headers=h, json={'brand': 'MG', 'satirlar': body['satirlar']})
    assert again.json() == {'eklenen': 0, 'tekrar': 3, 'kendi_ilani': 0}
    from yerimebak_ai_v5.services import manual_market
    found = manual_market.find({'brand': 'mg', 'model': 'HS'})
    assert sorted(i['fiyat_tl'] for i in found) == [1_600_000, 1_670_000, 1_900_000]
    assert all(i['url'].startswith('manuel://') and i['_manual'] for i in found)


def test_bos_liste_422(client, admin_token):
    r = client.post('/api/v1/admin/market/manual/preview', headers=_auth(admin_token), json={'text': 'bu bir ilan listesi değil'})
    assert r.status_code == 422


def test_ilk_cagri_find_olsa_da_tablolar_kalici_ve_eksik_kaydi_yazilir(client):  # noqa: F811
    # 04.12.2026: canlıda ilk çağrı find() idi, commit etmiyordu; market_gaps hiç oluşmadı.
    from yerimebak_ai_v5.core.database_config import DatabaseConfig
    from yerimebak_ai_v5.services import manual_market
    conn = DatabaseConfig.get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute('DROP TABLE IF EXISTS market_gaps')
            cur.execute('DROP TABLE IF EXISTS manual_listings')
        conn.commit()
    finally:
        DatabaseConfig.return_connection(conn)
    manual_market._schema_ready = False
    assert manual_market.find({'brand': 'Seat', 'model': 'Arona'}) == []
    manual_market.log_gap('Seat', 'Arona', 2024, 0)
    assert any(g['model'] == 'Arona' and g['year'] == 2024 for g in manual_market.gaps())


def test_kendi_ilani_isaretlenir_ve_kaydedilmez(client, admin_token):
    from yerimebak_ai_v5.core.database_config import DatabaseConfig
    from yerimebak_ai_v5.services import manual_market

    # 25 istek yaz: en fazla son 20 kayıt tutulmalı ve son kayıt (30.000 km, 1.900.000 TL) kalmalı.
    for i in range(24):
        manual_market.log_gap('MG', 'HS', 2024, 2, km=10_000 + i * 100, price=1_800_000 + i * 1000)
    manual_market.log_gap('MG', 'HS', 2024, 2, km=30_000, price=1_900_000)

    conn = DatabaseConfig.get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT son_istekler FROM market_gaps WHERE brand = 'MG' AND model = 'HS' AND year = 2024")
            son_istekler = dict(cur.fetchone())['son_istekler']
    finally:
        DatabaseConfig.return_connection(conn)
    assert len(son_istekler) == 20
    assert son_istekler[-1] == {'km': 30_000, 'fiyat': 1_900_000}

    h = _auth(admin_token)
    r = client.post('/api/v1/admin/market/manual/preview', headers=h, json={'text': SAYFA})
    assert r.status_code == 200, r.text
    satirlar = r.json()['satirlar']
    assert [s['kendi_ilani'] for s in satirlar] == [False, True, False]

    # İstemci kendi_ilani işaretini silse bile sunucu aynı kontrolü yeniden yapıp kaydetmemeli.
    temiz_satirlar = [{k: v for k, v in s.items() if k != 'kendi_ilani'} for s in satirlar]
    saved = client.post('/api/v1/admin/market/manual/save', headers=h, json={'brand': 'MG', 'satirlar': temiz_satirlar})
    assert saved.status_code == 200, saved.text
    assert saved.json() == {'eklenen': 2, 'tekrar': 0, 'kendi_ilani': 1}

    found = manual_market.find({'brand': 'MG', 'model': 'HS'})
    assert sorted(i['fiyat_tl'] for i in found) == [1_600_000, 1_670_000]
