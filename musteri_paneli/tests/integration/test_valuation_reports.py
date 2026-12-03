"""Kayıtlı değerleme: gerçek PostgreSQL, dış servissiz emsal ve HTTP akışı."""
import json
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock

import pytest
import psycopg2

from .test_dispatch_flow import client, customer_token, admin_token, _auth, TEST_DB
from .test_credit_admin_flow import sql
from yerimebak_ai_v5.services import valuation_service

pytestmark = pytest.mark.skipif(not TEST_DB, reason='TEST_DATABASE_URL tanımlı değil')


def test_snapshot_fonksiyonu_public_arama_yoluna_sabitlenir(client):
    rows = sql("SELECT proconfig FROM pg_proc "
               "WHERE oid='public.protect_valuation_snapshot()'::regprocedure", fetch=True)
    assert rows[0]['proconfig'] == ['search_path=public']


@pytest.fixture
def scenario(client, customer_token, monkeypatch):
    uid = client.get('/api/v1/auth/me', headers=_auth(customer_token)).json()['user']['id']
    sql('UPDATE users SET credits=3 WHERE id=%s', (uid,))
    reference = Mock(return_value={
        'found': True, 'count': 8, 'clean_count': 8, 'source': 'web_listings',
        'market_avg_price': 950000, 'market_median_price': 950000,
        'market_min_price': 900000, 'market_max_price': 1000000,
        'samples': [{'site': 'Örnek ilan', 'url': 'https://example.test/ilan/şişli',
                     'price': 950000, 'year': 2024, 'km': 30000}],
    })
    monkeypatch.setattr(valuation_service.web_market_reference, 'get_reference', reference)
    payload = {'brand': 'Seat', 'model': 'Ibiza', 'year': 2024, 'km': 30000,
               'listed_price': 960000, 'request_id': str(uuid.uuid4())}
    return uid, _auth(customer_token), payload, reference


def test_saved_snapshot_retry_ownership_pdf_and_verification(client, admin_token, scenario):
    uid, headers, payload, search = scenario
    first = client.post('/api/v1/valuation/analyze', headers=headers, json=payload)
    assert first.status_code == 200, first.text
    report = first.json()
    identity = report['rapor']
    path = '/api/v1/valuation/reports/' + identity['id']
    stored = sql('SELECT * FROM analysis_history WHERE id=%s', (identity['id'],), True)[0]
    assert stored['report_json'] == report
    assert stored['request_id'] == payload['request_id']
    assert stored['engine_version']
    assert client.get(path, headers=headers).json() == report
    assert client.get(path, headers=_auth(admin_token)).status_code == 404
    assert client.get(path+'/pdf', headers=_auth(admin_token)).status_code == 404
    assert client.get(path).status_code == 401
    sql('UPDATE users SET credits=0 WHERE id=%s', (uid,))
    retry = client.post('/api/v1/valuation/analyze', headers=headers, json=payload)
    assert retry.status_code == 200, retry.text
    assert retry.json() == {**report, 'tekrar': True}
    assert search.call_count == 1
    assert client.get(path, headers=headers).json() == report
    assert sql('SELECT credits FROM users WHERE id=%s', (uid,), True)[0]['credits'] == 0
    pdf = client.get(path+'/pdf', headers=headers)
    assert pdf.status_code == 200, pdf.text
    assert pdf.content.startswith(b'%PDF')
    assert pdf.headers['content-type'] == 'application/pdf'
    import io
    import pdfplumber
    with pdfplumber.open(io.BytesIO(pdf.content)) as document:
        pdf_text = '\n'.join(page.extract_text() for page in document.pages)
    for required in ('Araç değerleme raporu', 'Özet', 'Değer kaybı',
                     'Bilgi kaynakları', identity['verification_code'],
                     'uzman incelemesi değildir.'):
        assert required in pdf_text
    # Enflasyon oranı girilmemişse yönetici notu müşteriye gösterilmez; kaynak kodları görünmez
    assert 'henüz girilmedi' not in pdf_text
    assert 'Kredili' not in pdf_text and 'musteri_beyani' not in pdf_text and 'Ekspertizde' not in pdf_text
    public = client.get('/api/v1/expertiz/verify/'+identity['verification_code']).json()
    assert public['gecerli'] and public['tur'] == 'degerleme'
    assert set(public) == {'gecerli', 'tur', 'marka', 'model', 'yil', 'rapor_no', 'tarih', 'seal_url'}
    assert public['marka'] == 'Seat'
    assert client.get(public['seal_url']).content.startswith(b'\x89PNG')
    assert client.get('/api/v1/expertiz/verify/YD-XXXX-XXXX').json() == {'gecerli': False}
    # Rapor, daha sonra motor/emsal çıktısı değişse de yeniden hesaplanmaz.
    search.side_effect = AssertionError('Arşiv tekrar hesaplanmamalı')
    assert client.get(path, headers=headers).json() == report
    with pytest.raises(psycopg2.Error):
        sql("UPDATE analysis_history SET report_json='{}' WHERE id=%s", (identity['id'],))


def test_concurrent_same_uuid_searches_and_charges_once(client, scenario):
    uid, headers, payload, search = scenario
    gate = threading.Barrier(2)

    def submit():
        gate.wait(timeout=10)
        return client.post('/api/v1/valuation/analyze', headers=headers, json=payload)

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda _: submit(), range(2)))
    assert [r.status_code for r in responses] == [200, 200], [r.text for r in responses]
    bodies = [r.json() for r in responses]
    assert bodies[0]['rapor'] == bodies[1]['rapor']
    assert sum(bool(b.get('tekrar')) for b in bodies) == 1
    assert search.call_count == 1
    assert sql('SELECT credits FROM users WHERE id=%s', (uid,), True)[0]['credits'] == 2
    assert len(sql('SELECT id FROM analysis_history WHERE user_id=%s AND request_id=%s',
                   (uid, payload['request_id']), True)) == 1


def test_legacy_pagination_and_uuid_validation(client, scenario):
    uid, headers, payload, search = scenario
    legacy_id = str(uuid.uuid4())
    sql('INSERT INTO analysis_history(id,user_id,vehicle_json,valuation_json) VALUES (%s,%s,%s,%s)',
        (legacy_id, uid, json.dumps({'marka': 'Ford', 'model': 'Focus', 'yil': 2020}), '{}'))
    listing = client.get('/api/v1/valuation/reports?limit=1&offset=0', headers=headers)
    assert listing.status_code == 200, listing.text
    assert listing.json()['total'] >= 1 and len(listing.json()['reports']) == 1
    row = next(r for r in client.get('/api/v1/valuation/reports', headers=headers).json()['reports'] if r['id'] == legacy_id)
    assert row['ozet_kayit'] is True
    detail = client.get('/api/v1/valuation/reports/'+legacy_id, headers=headers)
    assert detail.status_code == 200 and detail.json()['ozet_kayit']
    assert client.get('/api/v1/valuation/reports/'+legacy_id+'/pdf', headers=headers).status_code == 409
    assert client.post('/api/v1/valuation/analyze', headers=headers,
                       json={**payload, 'request_id': 'yanlış'}).status_code == 422
    search.assert_not_called()


def test_insufficient_data_or_credits_leave_no_report_and_retry_can_succeed(client, scenario):
    uid, headers, payload, search = scenario
    reference = search.return_value
    search.return_value = {'found': True, 'count': 0}
    response = client.post('/api/v1/valuation/analyze', headers=headers, json=payload)
    assert response.status_code == 422, response.text
    assert sql('SELECT credits FROM users WHERE id=%s', (uid,), True)[0]['credits'] == 3
    assert not sql('SELECT id FROM analysis_history WHERE request_id=%s', (payload['request_id'],), True)
    search.return_value = reference
    sql('UPDATE users SET credits=0 WHERE id=%s', (uid,))
    search.reset_mock()
    assert client.post('/api/v1/valuation/analyze', headers=headers, json=payload).status_code == 402
    search.assert_not_called()
    sql('UPDATE users SET credits=1 WHERE id=%s', (uid,))
    assert client.post('/api/v1/valuation/analyze', headers=headers, json=payload).status_code == 200


def test_database_failure_rolls_back_report_credit_and_usage(client, scenario, monkeypatch):
    uid, headers, payload, search = scenario
    from yerimebak_ai_v5.services import payment_service
    original = payment_service.uuid.uuid4
    report = client.post('/api/v1/valuation/analyze', headers=headers, json=payload).json()
    report_id = report['rapor']['id']
    usages = sql('SELECT COUNT(*) AS n FROM credit_usage_logs WHERE user_id=%s', (uid,), True)[0]['n']
    # Aynı birincil anahtar kaydı başarısız kılar; önceki UPDATE users de geri alınmalı.
    monkeypatch.setattr(payment_service.uuid, 'uuid4', lambda: uuid.UUID(report_id))
    with pytest.raises(psycopg2.IntegrityError):
        valuation_service.analyze({'id': uid}, {**payload, 'request_id': str(original())})
    assert sql('SELECT credits FROM users WHERE id=%s', (uid,), True)[0]['credits'] == 2
    assert len(sql('SELECT id FROM analysis_history WHERE id=%s', (report_id,), True)) == 1
    assert sql('SELECT report_json FROM analysis_history WHERE id=%s', (report_id,), True)[0]['report_json'] == report
    assert sql('SELECT COUNT(*) AS n FROM credit_usage_logs WHERE user_id=%s', (uid,), True)[0]['n'] == usages


def test_same_uuid_is_scoped_to_user_and_new_analyses_are_new_rows(client, admin_token, scenario):
    uid, headers, payload, search = scenario
    one = client.post('/api/v1/valuation/analyze', headers=headers, json=payload)
    other = client.post('/api/v1/valuation/analyze', headers=_auth(admin_token), json=payload)
    assert one.status_code == other.status_code == 200
    assert one.json()['rapor']['id'] != other.json()['rapor']['id']
    assert not other.json().get('tekrar')
    without_uuid = {k: v for k, v in payload.items() if k != 'request_id'}
    new = client.post('/api/v1/valuation/analyze', headers=headers, json=without_uuid)
    assert new.status_code == 200 and new.json()['rapor']['id'] != one.json()['rapor']['id']
    assert search.call_count == 3


def test_waiting_request_locks_do_not_exhaust_business_pool(client, scenario, monkeypatch):
    from psycopg2.extras import DictCursor
    from psycopg2.pool import ThreadedConnectionPool
    from yerimebak_ai_v5.core.infrastructure import database_config as db
    uid, headers, payload, search = scenario
    small_pool = ThreadedConnectionPool(1, 2, dsn=TEST_DB, cursor_factory=DictCursor,
                                       connection_factory=db._PooledConnection)
    monkeypatch.setattr(db, '_pool', small_pool)
    # İlgisiz bir sorgu bir slotu kullanırken iki aynı UUID isteği tek iş
    # bağlantısıyla ilerleyebilmeli; kilitte bekleyenler iş havuzunu tutmamalı.
    occupied = db.DatabaseConfig.get_connection()
    barrier = threading.Barrier(2)

    def run():
        barrier.wait(timeout=10)
        return valuation_service.analyze({'id': uid}, payload)

    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: run(), range(2)))
        assert all(r.get('success') for r in results)
        assert results[0]['rapor'] == results[1]['rapor']
        assert search.call_count == 1
    finally:
        db.DatabaseConfig.return_connection(occupied)
        small_pool.closeall()


def test_sunucu_acilisindaki_sema_kontrolu_suren_degerlemeyi_kilitlemez(client, scenario):
    """Render yeni sürümü yayınlarken eski sunucu rapor hazırlıyor olabilir. Yeni sunucunun açılış şema
    kontrolü, request_guard'ın açık işlemini beklemeye girip arkasındaki rapor sorgularını da kilitliyordu
    (02.11.2026 yerel denemede değerleme 5 dk takıldı). Şema zaten hazırsa kontrol hiç kilit almamalı."""
    import time
    from yerimebak_ai_v5.core.database_config import DatabaseConfig
    from yerimebak_ai_v5.services.valuation_reports import ensure_schema, request_guard

    uid = scenario[0]
    with request_guard(uid, str(uuid.uuid4())):
        conn = DatabaseConfig.get_connection()
        try:
            start = time.monotonic()
            ensure_schema(conn.cursor())
            conn.commit()
            assert time.monotonic() - start < 5
        finally:
            DatabaseConfig.return_connection(conn)


def test_musteri_raporunu_siler_kayit_ve_dogrulama_korunur(client, admin_token, scenario):
    # Kullanıcı isteği (09.11.2026): "Raporlarım" bölümünde sil düğmesi. Rapor satırı değişmez; yalnız gizlenir.
    uid, headers, payload, _ = scenario
    report = client.post('/api/v1/valuation/analyze', headers=headers, json=payload).json()
    identity = report['rapor']
    path = '/api/v1/valuation/reports/' + identity['id']
    assert client.get('/api/v1/valuation/reports', headers=headers).json()['total'] >= 1
    # Başkası silemez; giriş yapılmadan silinemez.
    assert client.delete(path, headers=_auth(admin_token)).status_code == 404
    assert client.delete(path).status_code == 401
    assert client.delete(path, headers=headers).json() == {'success': True}
    assert client.delete(path, headers=headers).json() == {'success': True}  # tekrar çağrı zararsız
    listed = client.get('/api/v1/valuation/reports', headers=headers).json()
    assert identity['id'] not in [r['id'] for r in listed['reports']]
    assert client.get(path, headers=headers).status_code == 404
    assert client.get(path + '/pdf', headers=headers).status_code == 404
    history = client.get('/api/v1/credits/history', headers=headers)
    if history.status_code == 200:
        assert identity['id'] not in json.dumps(history.json())
    # Arşiv satırı ve doğrulama yerinde (rapor gerçekten düzenlenmişti).
    assert sql('SELECT report_json FROM analysis_history WHERE id=%s', (identity['id'],), True)[0]['report_json'] == report
    assert client.get('/api/v1/expertiz/verify/' + identity['verification_code']).json()['gecerli'] is True


# --- Kapasite (09.11.2026): uzun kilit bağlantısı yok, sıra sistemi, risk havuzu ---

def test_yogunlukta_kredi_dusmeden_503_ve_kayit_birakilmaz(client, scenario, monkeypatch):
    uid, headers, payload, search = scenario
    dolu = threading.BoundedSemaphore(1)
    dolu.acquire()
    monkeypatch.setattr(valuation_service, '_ANALYSIS_SLOTS', dolu)
    monkeypatch.setattr(valuation_service, 'QUEUE_WAIT_SECONDS', 0.2)
    r = client.post('/api/v1/valuation/analyze', headers=headers, json=payload)
    assert r.status_code == 503, r.text
    assert 'krediniz düşülmedi' in r.json()['detail']['message']
    assert search.call_count == 0
    assert sql('SELECT credits FROM users WHERE id=%s', (uid,), True)[0]['credits'] == 3
    # Aynı istek yer açılınca normal işlenir: "işleniyor" kaydı geride kalmadı.
    assert not sql('SELECT 1 FROM valuation_request_claims WHERE user_id=%s', (uid,), True)
    dolu.release()
    assert client.post('/api/v1/valuation/analyze', headers=headers, json=payload).status_code == 200


def test_sahipsiz_islem_kaydi_bayatlayinca_istek_ilerler(client, scenario, monkeypatch):
    from yerimebak_ai_v5.services import valuation_reports
    uid, headers, payload, _ = scenario
    sql("INSERT INTO valuation_request_claims (user_id, request_id, claimed_at) VALUES (%s, %s, NOW() - INTERVAL '1 hour')",
        (uid, payload['request_id']))
    r = client.post('/api/v1/valuation/analyze', headers=headers, json=payload)
    assert r.status_code == 200, r.text
    # Taze kayıt (başka süreç işliyor) varsa ve süre dolarsa 409; kredi düşmez.
    other = dict(payload, request_id=str(uuid.uuid4()))
    sql('INSERT INTO valuation_request_claims (user_id, request_id) VALUES (%s, %s)', (uid, other['request_id']))
    monkeypatch.setattr(valuation_reports, 'GUARD_WAIT_SECONDS', 0.3)
    before = sql('SELECT credits FROM users WHERE id=%s', (uid,), True)[0]['credits']
    busy = client.post('/api/v1/valuation/analyze', headers=headers, json=other)
    assert busy.status_code == 409, busy.text
    assert sql('SELECT credits FROM users WHERE id=%s', (uid,), True)[0]['credits'] == before
    sql('DELETE FROM valuation_request_claims WHERE user_id=%s', (uid,))


def test_yirmi_eszamanli_degerleme_bes_baglantilik_havuzla(client, scenario, monkeypatch):
    """Canlı ayar: işlem başına 5 bağlantı. 20 değerleme aynı anda gelir; hepsi tamamlanır, kredi tam 20 düşer,
    havuz dışı (uzun kilit) bağlantı açılmaz. Arama gecikmesi sahte (1 sn)."""
    import time
    from psycopg2.extras import DictCursor
    from psycopg2.pool import ThreadedConnectionPool
    from yerimebak_ai_v5.core.infrastructure import database_config as db
    uid, headers, payload, search = scenario
    sql('UPDATE users SET credits=25 WHERE id=%s', (uid,))
    gercek = search.return_value
    search.side_effect = lambda *_a, **_k: (time.sleep(1.0), gercek)[1]
    monkeypatch.setattr(valuation_service.vehicle_risk if hasattr(valuation_service, 'vehicle_risk') else
                        __import__('yerimebak_ai_v5.services.vehicle_risk', fromlist=['x']),
                        'get_model_risks', lambda v: (time.sleep(1.0), {'riskler': [], 'bulunamadi': True, 'mesaj': None})[1])
    havuz = ThreadedConnectionPool(1, 5, dsn=TEST_DB, cursor_factory=DictCursor, connection_factory=db._PooledConnection)
    monkeypatch.setattr(db, '_pool', havuz)
    monkeypatch.setattr(db.DatabaseConfig, 'get_lock_connection',
                        staticmethod(lambda: (_ for _ in ()).throw(AssertionError('uzun kilit bağlantısı açılmamalı'))))
    basla = threading.Barrier(20)

    def gonder(i):
        basla.wait(timeout=20)
        return client.post('/api/v1/valuation/analyze', headers=headers,
                           json=dict(payload, request_id=str(uuid.uuid4())))
    t0 = time.monotonic()
    try:
        with ThreadPoolExecutor(max_workers=20) as pool:
            cevaplar = list(pool.map(gonder, range(20)))
        sure = time.monotonic() - t0
        assert [r.status_code for r in cevaplar] == [200] * 20, [r.text[:120] for r in cevaplar if r.status_code != 200]
        assert len({r.json()['rapor']['id'] for r in cevaplar}) == 20
        assert sql('SELECT credits FROM users WHERE id=%s', (uid,), True)[0]['credits'] == 5
        # 10'luk yuva → iki dalga; tek tek sıralansaydı ≥ 20 sn sürerdi.
        assert sure < 15, sure
        print(f'[YÜK] 20 eşzamanlı değerleme {sure:.1f} sn')
    finally:
        monkeypatch.undo()
        havuz.closeall()


def test_degerleme_raporu_indirimi_dort_durum_ve_iptal_sonrasi_acilir(client, admin_token, scenario, monkeypatch):
    """Uçtan uca: 1) tek sefer uygulanır, 2) ikinci denemede reddedilir, 3) başka hesap reddedilir,
    4) ekspertiz kapalıyken uygulanmaz; iptal/iade sonrası aynı rapor yeniden kullanılabilir."""
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo
    from yerimebak_ai_v5.services import pricing_service

    uid, headers, payload, _ = scenario
    report = client.post('/api/v1/valuation/analyze', headers=headers, json=payload).json()
    report_no = report['rapor']['report_no']

    # Müşterinin gerçek ödediği kredi birim bedeli (5 kredi = 400 TL -> 80 TL/kredi)
    sql(
        """INSERT INTO payment_orders (id, user_id, user_email, package_key, package_name, credits, amount_tl, status, payment_method, paytr_oid)
           VALUES ('CRTEST80', %s, 'c@test.local', 'paket_5', '5 Kredi', 5, 400, 'approved', 'simulation', 'CRTEST80')""",
        (uid,),
    )
    firms = pricing_service.list_firms()
    firm_id = firms[0]['id']
    pkg = firms[0]['packages'][0]
    pkg_id = pkg['id']
    appt = (datetime.now(ZoneInfo('Europe/Istanbul')) + timedelta(days=2)).replace(hour=14, minute=0, second=0, microsecond=0).isoformat()

    req_body = {
        'firm_id': firm_id, 'package_id': pkg_id, 'city': 'İstanbul', 'district': 'Kadıköy',
        'address': 'Caferağa Mah. Test Sk. No:1', 'appointment_at': appt,
        'seller_name': 'Satıcı Test', 'seller_phone': '05321234567',
        'not_found_accepted': True, 'contract_accepted': True,
        'vehicle': {'brand': 'Seat', 'model': 'Leon', 'year': 2021},
        'valuation_report_no': report_no,
    }

    # 4) Ekspertiz kapalıyken uygulanmaz
    monkeypatch.setenv('APP_EXPERTIZ_ENABLED', 'false')
    closed_q = client.get(f'/api/v1/expertiz/quote?firm_id={firm_id}&package_id={pkg_id}&valuation_report_no={report_no}', headers=headers)
    assert closed_q.status_code == 422 and closed_q.json()['detail']['code'] == 'indirim_kapali'
    assert client.get('/api/v1/valuation/discount-status', headers=headers).json()['aktif'] is False

    # Ekspertiz açık -> 1) indirim bir kez uygulanır (80 TL düşer)
    monkeypatch.setenv('APP_EXPERTIZ_ENABLED', 'true')
    assert client.get('/api/v1/valuation/discount-status', headers=headers).json() == {'aktif': True, 'tutarTl': 80.0}
    q = client.get(f'/api/v1/expertiz/quote?firm_id={firm_id}&package_id={pkg_id}&valuation_report_no={report_no}', headers=headers)
    assert q.status_code == 200, q.text
    assert q.json()['totals']['valuation_discount_tl'] == 80.0
    expected_total = pricing_service.expertiz_totals(pricing_service.get_service_fee_tl(), pkg['price'], 80.0)['total_tl']
    assert q.json()['totals']['total_tl'] == expected_total

    # 3) Başka hesabın raporu reddedilir (admin kendi hesabıyla müşterinin raporunu kullanamaz)
    other_q = client.get(f'/api/v1/expertiz/quote?firm_id={firm_id}&package_id={pkg_id}&valuation_report_no={report_no}', headers=_auth(admin_token))
    assert other_q.status_code == 403 and other_q.json()['detail']['code'] == 'rapor_baska_hesap'

    # Ödeme başlat (simülasyon) -> indirim kaydedilir
    created = client.post('/api/v1/expertiz/requests', headers=headers, json=req_body)
    assert created.status_code == 200, created.text
    assert created.json()['totals']['valuation_discount_tl'] == 80.0
    assert created.json()['amount_tl'] == expected_total
    req_id = created.json()['request_id']

    # 2) İkinci denemede aynı rapor reddedilir
    again = client.post('/api/v1/expertiz/requests', headers=headers, json=req_body)
    assert again.status_code == 409 and again.json()['detail']['code'] == 'rapor_kullanilmis'

    # İptal / iade sonrası aynı rapor yeniden kullanılabilir
    sql("UPDATE expertiz_requests SET status='Iptal', payment_status='refunded' WHERE id=%s", (req_id,))
    reopened = client.get(f'/api/v1/expertiz/quote?firm_id={firm_id}&package_id={pkg_id}&valuation_report_no={report_no}', headers=headers)
    assert reopened.status_code == 200 and reopened.json()['totals']['valuation_discount_tl'] == 80.0
