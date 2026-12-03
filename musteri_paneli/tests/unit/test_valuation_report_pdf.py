"""Uzun URL, Türkçe metin, tahmin ve çok sayfalı kayıp tablosu."""
import io

import pdfplumber

from yerimebak_ai_v5.services.valuation_report_pdf import build_pdf, DISCLAIMER


def test_turkish_pdf_long_content_and_complete_sections():
    report = {
        'arac': {'marka': 'Örnek', 'model': 'Çığ Şişli', 'yil': 2024, 'km': 30000,
                 'ilanFiyati': 1000000},
        'karar': {'sonuc': 'PAZARLIK YAP', 'aciklama': 'İlan/müşteri beyanı', 'guvenSeviyesi': 'orta'},
        'degerleme': {'temizPiyasaDegeri': 1000000, 'tavsiyeFiyat': 950000,
                      'adilFiyatAraligi': {'min': 900000, 'max': 1000000},
                      'kalemler': [{'baslik': f'Türkçe kalem {n}', 'durum': 'Değişen', 'yuzde': 1.2, 'tutar': 12000} for n in range(55)]},
        'piyasa': {'guvenSkoru': 60, 'kaynaklar': [{'site': 'Örnek', 'url': 'https://example.test/'+'a'*1200,
                                                 'yil': 2024, 'km': 30000, 'fiyat': 950000}]},
        'ozet': {'piyasaKonumu': {'metin': 'Piyasa üstü'}, 'adilFiyat': {'min': 900000, 'max': 1000000},
                 'riskler': ['Şüpheli beyan'], 'pazarlikGerekceleri': ['Sağ ön çamurluk'],
                 'simdiNeYapmali': 'Uzman incelemesi isteyin.'},
        'bilgiKaynaklari': [{'alan': 'Boya', 'kaynak': 'musteri_beyani', 'aciklama': 'Müşteri beyanı'}],
        'getiri': {'aylikEnflasyonYuzde': 2, 'kaynak': 'Varsayım',
                   'altiAy': {'ay': 6, 'tahminiDeger': 1100000, 'getiriTl': 150000, 'getiriYuzde': 15},
                   'birYil': {'ay': 12, 'tahminiDeger': 1200000, 'getiriTl': 250000, 'getiriYuzde': 25},
                   'aciklama': 'Tahmindir, kesin değildir.'},
        'rapor': {'id': 'test', 'report_no': 'YD 2026-000001', 'created_at': '2026-11-01T21:30:00+00:00',
                  'verification_code': 'YD-ABCD-2345'},
    }
    content = build_pdf(report)
    assert content.startswith(b'%PDF')
    with pdfplumber.open(io.BytesIO(content)) as document:
        assert len(document.pages) >= 3
        text = '\n'.join(page.extract_text() for page in document.pages)
        assert 'Örnek Çığ Şişli 2024' in text
        assert '02.11.2026' in text  # İstanbul tarihi
        assert 'Türkçe kalem 54' in text
        # Enflasyon bölümü kartlı (09.11.2026): 1 yıl sonraki değer, kazanç ve 6 aylık/yıllık oran görünür.
        assert '1 yıl sonra tahmini değer:' in text and '1.200.000 TL' in text and '+250.000 TL' in text
        assert '6 aylık araç enflasyonu:' in text and '%12,6' in text and '%26,8' in text
        assert 'https://www.yerimebak.com.tr/dogrula/YD-ABCD-2345' in text
        assert DISCLAIMER in text
        for page in document.pages:
            assert all(0 <= ch['x0'] < ch['x1'] <= page.width+1 for ch in page.chars)


def test_pdf_akilli_alici_bolumleri_turkce_ve_uzun_url():
    long_url = 'https://forum.example.test/'+'ç'*10+'b'*900
    report = {
        'arac': {'marka': 'Renault', 'model': 'Clio', 'yil': 2020, 'km': 60000, 'ilanFiyati': 1050000},
        'karar': {'sonuc': 'PAZARLIK YAP', 'aciklama': 'Fiyat yüksek', 'guvenSeviyesi': 'orta'},
        'degerleme': {'temizPiyasaDegeri': 950000, 'tavsiyeFiyat': 920000,
                      'adilFiyatAraligi': {'min': 900000, 'max': 960000}, 'kalemler': []},
        'piyasa': {'guvenSkoru': 80, 'kaynaklar': []},
        'pazarlikPlani': {'acilisTeklifi': 900000, 'hedefFiyat': 930000, 'ustSinir': 955000,
                          'potansiyelKazanc': 120000, 'adimlar': ['Açılış teklifini verin.'],
                          'gerekceler': ['Sağ ön çamurluk boyalı'], 'saticiMesaji': 'Merhaba, 2020 Renault Clio için 900.000 TL öneriyorum.',
                          'ikinciMesaj': 'Anlıyorum; son olarak 930.000 TL diyebilirim.',
                          'kanitIlanlar': [{'site': 'arabam.com', 'url': long_url, 'fiyat': 930000, 'yil': 2020, 'km': 58000},
                                           {'site': 'otoshops', 'url': None, 'fiyat': 940000, 'yil': 2020, 'km': 61000}]},
        'modelRiskleri': {'riskler': [{'baslik': f'Şanzıman titreşimi {n}', 'aciklama': 'Düşük devirde sarsıntı.',
                                       'belirtiler': ['Kalkışta titreme'], 'kontrol': 'Yol testi', 'guven': 'orta',
                                       'kaynaklar': [long_url]} for n in range(25)]
                          + [{'baslik': 'Forum söylentisi', 'kontrol': '-', 'guven': 'dusuk', 'kaynaklar': []},
                             {'baslik': 'Resmi geri çağırma', 'kontrol': 'Şasi sorgusu', 'guven': 'yuksek', 'kaynaklar': []}],
                          'bulunamadi': False},
        'bakim': [{'baslik': 'Fren ve lastik kontrolü', 'aciklama': 'Geçmişi doğrulayın.', 'kontrol': 'Faturalar'}],
        'saticiSorulari': ['Ekspertize izin veriyor musunuz?', 'Motor kaputu neden boyandı?'],
        'rapor': {'id': 't', 'report_no': 'YD 2026-000002', 'created_at': '2026-11-02T10:00:00+00:00',
                  'verification_code': 'YD-WXYZ-2345'},
    }
    content = build_pdf(report)
    with pdfplumber.open(io.BytesIO(content)) as document:
        assert len(document.pages) >= 3  # 25 risk sayfa taşırır
        text = '\n'.join(page.extract_text() for page in document.pages)
        # Kartta etiket ve büyük rakam ayrı satırlarda: içerik korunur.
        for part in ('Pazarlık planı', 'Araç alırken kazanılır.', 'Açılış teklifi', 'Son teklif fiyatı', '900.000 TL',
                     'Beklenen kazanç: 120.000 – 150.000 TL', 'Modelin bilinen sorunları', 'Şanzıman titreşimi 24',
                     'Resmî kayıt', 'kaynakta belirtilmemiş', 'Bu kilometrede doğrulanacak bakımlar',
                     'Satıcıya sorulacak sorular', '2. Motor kaputu neden boyandı?',
                     'Bu aracı YerimeBak ile yerinde inceletin', 'https://www.yerimebak.com.tr/ekspertiz-talebi',
                     '[Kaynak 1]', '[İlanı gör]', 'Satıcı olumsuz cevap verirse', '2. mesajınız',
                     'Anlıyorum; son olarak 930.000 TL diyebilirim.'):
            assert part in text, part
        assert 'Üst sınır' not in text and '955.000 TL' not in text
        assert 'Potansiyel kazanç' not in text and 'Hedef fiyat' not in text
        assert 'Benzer ilanlar tablosuna bakın.' not in text
        assert 'Forum söylentisi' not in text and 'doğrulanmamış' not in text and 'Güven:' not in text
        assert 'Maliyet' not in text.split('Bu kilometrede doğrulanacak bakımlar')[1].split('Satıcıya sorulacak')[0]
        for page in document.pages:
            assert all(0 <= ch['x0'] < ch['x1'] <= page.width+1 for ch in page.chars)


def test_pdf_eski_kayit_ust_sinir_gizli_sifir_kayip_ve_vektorel_muhur():
    """Yeni alanlar olmayan eski kayıt hatasız üretilir; üst sınır gizlidir; 0 TL bilgi kutusu ve vektörel mühür okunur."""
    report = {
        'arac': {'marka': 'Skoda', 'model': 'Kamiq', 'paket': '1.0 TSI Premium', 'yil': 2025, 'km': 12000,
                 'yakit': 'Benzin', 'vites': 'Otomatik', 'ilanFiyati': 1795000},
        'karar': {'sonuc': 'PAZARLIK YAP', 'aciklama': 'Piyasayla uyumlu', 'guvenSeviyesi': 'yuksek'},
        'degerleme': {'temizPiyasaDegeri': 1810000, 'toplamDegerKaybiTutar': 0, 'toplamDegerKaybiYuzde': 0,
                      'tavsiyeFiyat': 1750000, 'adilFiyatAraligi': {'min': 1720000, 'max': 1850000}, 'kalemler': []},
        'piyasa': {'emsalSayisi': 5, 'ortalama': 1810000, 'medyan': 1810000, 'kaynaklar': [
            {'site': 'arabam.com', 'url': 'https://www.arabam.com/ilan/1', 'yil': 2025, 'km': 10000, 'fiyat': 1800000},
        ]},
        'ozet': {'piyasaKonumu': {'metin': 'Piyasayla uyumlu (%0,8 altında)'}, 'adilFiyat': {'min': 1720000, 'max': 1850000},
                 'riskler': ['Boya beyanını doğrulayın.'], 'pazarlikGerekceleri': ['Benzer ilanlar mevcut.'],
                 'simdiNeYapmali': 'Ekspertiz yaptırın.'},
        'pazarlikPlani': {'acilisTeklifi': 1705000, 'hedefFiyat': 1750000, 'ustSinir': 1787000,
                          'potansiyelKazanc': 45000, 'adimlar': ['Açılış teklifi iletin.'],
                          'gerekceler': ['Emsaller yakın.'], 'kanitIlanlar': [], 'saticiMesaji': 'Merhaba, teklifim 1.705.000 TL.'},
        'modelRiskleri': {'gorunumSurumu': 2, 'riskler': [
            {'baslik': '3 silindir titreşimi', 'kategori': 'motor', 'guven': 'orta', 'onem': 'yuksek',
             'aciklama': 'Rölantide hafif titreşim hissedilebilir.', 'kontrol': 'Rölantide dinleyin.',
             'uzmanDegerlendirmesi': {'etiket': 'normal', 'metin': '3 silindirli motorların tamamında görülen doğal yapıdır, arıza değildir.'},
             'kaynaklar': ['https://teknik.example/kamiq']},
        ]},
        'bilgiKaynaklari': [{'alan': 'Piyasa', 'kaynak': 'internet_ilanlari', 'aciklama': 'İnternet ilanları'}],
        'rapor': {'id': 'eski-1', 'report_no': 'YD 2026-000003', 'created_at': '2026-11-08T10:00:00+00:00',
                  'verification_code': 'YD-TEST-0003'},
    }
    content = build_pdf(report)
    with pdfplumber.open(io.BytesIO(content)) as document:
        full_text = '\n'.join(page.extract_text() or '' for page in document.pages)
        last_page_text = document.pages[-1].extract_text() or ''
        # Tekrar eden piyasa konumu cümlesi PDF metninde tam 1 kez geçer
        assert full_text.count('Piyasayla uyumlu (%0,8 altında)') == 1
        # Üst sınır hiçbir yerde görünmez
        assert '1.787.000' not in full_text
        assert 'Üst sınır' not in full_text
        # Yedek hesaplar: piyasaDegeri=1.810.000, beklenenKazanc=45.000 – 90.000 TL
        assert '1.810.000 TL' in full_text
        assert 'Beklenen kazanç: 45.000 – 90.000 TL' in full_text
        # Değer kaybı 0 bilgi kutusu
        assert 'Beyana göre araçta boya/değişen bulunmadığı için değer kaybı 0 TL olarak hesaplanmıştır.' in full_text
        # Uzman değerlendirmesi var -> eski EXPERT_LINE görünmez
        assert 'Normal karakteristik — 3 silindirli motorların tamamında görülen doğal yapıdır, arıza değildir.' in full_text
        assert 'YerimeBak uzmanı bunu yerinde kontrol eder.' not in full_text
        # Temiz son sayfa: Bilgi kaynakları + Dijital doğrulama + vektörel mühür gerçek metni
        assert 'Bilgi kaynakları' in last_page_text
        assert 'Dijital doğrulama' in last_page_text
        assert 'Benzer ilanlar' not in last_page_text
        for seal_part in ('YERİMEBAK', 'DEĞERLEME', 'YD 2026-000003', '08.11.2026', 'YD-TEST-0003', 'DİJİTAL DOĞRULAMA'):
            assert seal_part in last_page_text, seal_part
        # CTA En önemli riskler altında, Değer kaybı tablosundan önce
        assert full_text.index('En önemli risk') < full_text.index('Bu aracı YerimeBak ile yerinde inceletin') < full_text.index('Pazarlık planı')


def test_pdf_piyasa_degeri_yedegi_yuvarli_ve_bos_gerekce_basligi_yok():
    """Eski kayıtta piyasa değeri aiDegeri'den gelir; ham hasarsız değer yuvarlanır; boş gerekçe başlığı çizilmez."""
    report = {
        'arac': {'marka': 'Skoda', 'model': 'Kamiq', 'yil': 2025, 'km': 18000, 'ilanFiyati': 1795000},
        'karar': {'sonuc': 'AL', 'guvenSeviyesi': 'dusuk'},
        'degerleme': {'aiDegeri': 1810000, 'temizPiyasaDegeri': 1808796, 'toplamDegerKaybiTutar': 0,
                      'tavsiyeFiyat': 1750000, 'adilFiyatAraligi': {'min': 1645000, 'max': 1970000}, 'kalemler': []},
        'piyasa': {'emsalSayisi': 4, 'kaynaklar': []},
        'ozet': {'riskler': ['Beyanı doğrulayın.'], 'pazarlikGerekceleri': [], 'simdiNeYapmali': 'Ekspertiz yaptırın.'},
        'pazarlikPlani': {'acilisTeklifi': 1705000, 'hedefFiyat': 1750000, 'sonTeklif': 1750000,
                          'adimlar': ['1.705.000 TL ile açın.'], 'gerekceler': []},
        'rapor': {'id': 'eski-2', 'report_no': 'YD 2026-000004', 'created_at': '2026-11-08T10:00:00+00:00',
                  'verification_code': 'YD-TEST-0004'},
    }
    with pdfplumber.open(io.BytesIO(build_pdf(report))) as document:
        text = '\n'.join(page.extract_text() or '' for page in document.pages)
    assert '1.808.796' not in text and '1.809.000' not in text
    assert text.count('1.810.000 TL') >= 2  # piyasa değeri kartı + hasarsız değer
    assert 'Belirtilmedi' not in text and 'Pazarlık gerekçeleri' not in text and 'Gerekçeler' not in text


def test_gercek_raporda_marka_filigrani_gorsel_ve_metne_karismaz():
    """Gerçek raporda her sayfada "YERİMEBAK DEĞERLEME" filigranı görseldir; metin çıkarımı bozulmaz."""
    import json
    from pathlib import Path
    root = Path(__file__).resolve().parents[2]
    report = json.loads((root/'frontend/public/ornek-rapor/degerleme.json').read_text(encoding='utf-8-sig'))
    with pdfplumber.open(io.BytesIO(build_pdf(report))) as document:
        for page in document.pages:
            assert page.images, 'her sayfada filigran görseli olmalı'
        text = '\n'.join(page.extract_text() or '' for page in document.pages)
    assert 'YERİMEBAK DEĞERLEME' not in text  # metin değil görsel
    assert 'Kullanıcıların en sık şikâyet ettiği konular' in text and 'ÖRNEK\nÖ' not in text


def test_pdf_geri_bildirim_terimleri_ve_bos_paket_vites_sutunu():
    """Tek risk tekil başlık; 1 yıl ön izleme; son teklif terimi; piyasa altı alım avantajı; boş Paket/Vites gizli."""
    import json
    from pathlib import Path
    root = Path(__file__).resolve().parents[2]
    report = json.loads((root/'frontend/public/ornek-rapor/degerleme.json').read_text(encoding='utf-8-sig'))
    report['getiri']['aciklama'] = 'Eski kayıt: getiri, tavsiye alım fiyatına göre beklenen değer artışıdır.'
    with pdfplumber.open(io.BytesIO(build_pdf(report, ornek=True))) as document:
        text = '\n'.join(page.extract_text() or '' for page in document.pages)
        first = document.pages[0].extract_text() or ''
    assert 'En önemli risk\n' in text and 'En önemli riskler' not in text
    assert 'Bu aracı son teklif fiyatınızdan alırsanız 1 yıl sonraki tahmini piyasa değeri: 1.940.000 TL' in first
    assert 'Tavsiye alım fiyatı' not in text and 'tavsiye alım fiyatına göre' not in text
    assert 'Son teklif fiyatı' in text.split('Fiyat ayrıntıları')[1]
    assert 'Piyasa altı alım avantajı +60.000 TL' in text and 'Uygun alım' not in text
    assert 'Değer kaybı analizi' in text and 'Değer kaybı tablosu' not in text
    table_header = text.split('Benzer ilanlar')[-1]
    assert 'Paket' not in table_header and 'Vites' not in table_header


def test_bolum_a_karar_ozeti_ilk_bakis_ve_pazarlik_alt_yazilari():
    from yerimebak_ai_v5.services.valuation_service import decision_summary, first_look_checklist

    ref = {'count': 5, 'market_median_price': 1_800_000, 'source': 'web_listings'}
    deg = {'aiDegeri': 1_810_000, 'adilFiyatAraligi': {'min': 1_720_000, 'max': 1_890_000},
           'fiyatYorumu': {'farkYuzde': -0.8}, 'kalemler': []}
    s1 = decision_summary(price=1_795_000, degerleme=deg, recommended=1_750_000, verdict_key='MAKUL',
                          karar='AL', karar_aciklama='A', confidence=80, flags=[], reference=ref, from_saved_listing=False)
    s2 = decision_summary(price=1_795_000, degerleme=deg, recommended=1_750_000, verdict_key='MAKUL',
                          karar='ALMA', karar_aciklama='YALNIZ ADMIN', confidence=30, flags=[{'kod': 'az_emsal', 'mesaj': 'az'}],
                          reference=ref, from_saved_listing=False)
    assert s1['ozet']['kararOzeti'] == s2['ozet']['kararOzeti']
    assert s1['ozet']['piyasaKonumu']['metin'] not in s1['ozet']['kararOzeti']
    assert 'YALNIZ ADMIN' not in s1['ozet']['kararOzeti']

    benzin_list = first_look_checklist('Benzin')
    elektrik_list = first_look_checklist('Elektrik')
    assert len(benzin_list) == 5 and len(elektrik_list) == 5
    assert any('egzoz' in m.lower() for m in benzin_list)
    assert not any('egzoz' in m.lower() for m in elektrik_list)
    assert any('şarj soketi' in m.lower() and 'batarya' in m.lower() for m in elektrik_list)

    report = {
        'arac': {'marka': 'Skoda', 'model': 'Kamiq', 'yil': 2025, 'km': 18000, 'yakit': 'Benzin', 'vites': 'Otomatik', 'ilanFiyati': 1795000},
        'degerleme': {'temizPiyasaDegeri': 1810000, 'aiDegeri': 1810000, 'piyasaDegeri': 1810000, 'toplamDegerKaybiTutar': 0,
                      'tavsiyeFiyat': 1750000, 'adilFiyatAraligi': {'min': 1645000, 'max': 1970000}, 'kalemler': []},
        'piyasa': {'emsalSayisi': 5, 'ortalama': 1810000, 'medyan': 1810000, 'kaynaklar': []},
        'ozet': s1['ozet'],
        'pazarlikPlani': {'acilisTeklifi': 1705000, 'hedefFiyat': 1750000, 'sonTeklif': 1750000, 'ustSinir': 1785000,
                          'potansiyelKazanc': 45000, 'beklenenKazanc': {'min': 45000, 'max': 90000},
                          'adimlar': ['1', '2', '3', '4'], 'gerekceler': [], 'kanitIlanlar': [], 'saticiMesaji': 'Merhaba'},
        'getiri': {'aylikEnflasyonYuzde': 1.0, 'yillikEnflasyonYuzde': 12.7, 'alisFiyati': 1750000,
                   'altiAy': {'ay': 6, 'tahminiDeger': 1850000, 'getiriTl': 100000, 'getiriYuzde': 5.7},
                   'birYil': {'ay': 12, 'tahminiDeger': 1940000, 'getiriTl': 190000, 'getiriYuzde': 10.9},
                   'aciklama': 'Tahmin.'},
        'ilkBakis': benzin_list,
        'bakim': [{'baslik': 'Periyodik bakım'}],
        'rapor': {'id': 'a1', 'report_no': 'YD 2026-000046', 'created_at': '2026-12-03T10:00:00+00:00',
                  'verification_code': 'YD-BOLUM-A046'},
    }
    with pdfplumber.open(io.BytesIO(build_pdf(report))) as doc:
        text = ' '.join('\n'.join(p.extract_text() or '' for p in doc.pages).split())
    assert s1['ozet']['kararOzeti'] in text
    assert 'Bu aracı son teklif fiyatınızdan alırsanız 1 yıl sonraki tahmini piyasa değeri: 1.940.000 TL' in text
    assert 'Satın almadan önce satıcı beyanlarını aracın başında doğrulatın' in text
    assert 'Pazarlığı başlatacağınız ilk rakam' in text
    assert 'Masadan kalkma sınırınız — bu rakamın üzerine çıkmayın' in text
    assert text.index('5 dakikalık ilk bakış (ekspertiz öncesi)') < text.index('Bu kilometrede doğrulanacak bakımlar')
