# -*- coding: utf-8 -*-
"""Rapor rötuşları (04.12.2026, Seat Arona raporu): tekrar eden metinler ve emsal kaynağının doğru yazılması."""
import io

import pdfplumber

from yerimebak_ai_v5.services.valuation_report_pdf import _zero_loss_summary, build_pdf, takip_metni
from yerimebak_ai_v5.services.valuation_service import piyasa_kaynak_metni

GEREKCE = 'Benzer 30 ilanın orta fiyatı (bu araca göre düzeltilmiş) 1.486.698 TL.'
OZET = ('Beyana göre araçta kaporta işlemi yok; bulguların toplam değer kaybı %0,0. Değer kaybı olmadığı için '
        'aracın değeri yaklaşık 1.485.000 TL kabul edildi.')


def test_piyasa_kaynagi_emsallerin_gercek_kaynagini_soyler():
    assert piyasa_kaynak_metni({'count': 30, 'manual_count': 30}).startswith('YerimeBak piyasa takibi')
    assert 'piyasa takibi' in piyasa_kaynak_metni({'count': 8, 'manual_count': 3})
    assert piyasa_kaynak_metni({'count': 8, 'manual_count': 0}) == 'Fiyatı kaynak sayfada doğrulanan benzer ilanlar'


def test_takip_metni():
    assert takip_metni({'emsalSayisi': 30, 'takipIlanSayisi': 30}).startswith('Bu emsallerin tamamı YerimeBak piyasa takibinden')
    assert takip_metni({'emsalSayisi': 8, 'takipIlanSayisi': 3}).startswith('Bu emsallerin 3 tanesi')
    assert '5 tanesi internetteki ilanlardan' in takip_metni({'emsalSayisi': 8, 'takipIlanSayisi': 3})
    assert takip_metni({'emsalSayisi': 8}) == ''


def test_sifir_kayipta_ozet_cumlesi_kutuyu_tekrarlamaz():
    assert _zero_loss_summary(OZET) == 'Değer kaybı olmadığı için aracın değeri yaklaşık 1.485.000 TL kabul edildi.'
    assert _zero_loss_summary('Başka bir özet.') == 'Başka bir özet.'


def test_pdf_tekrarsiz():
    report = {
        'arac': {'marka': 'Seat', 'model': 'Arona', 'yil': 2024, 'km': 22000, 'ilanFiyati': 1590000},
        'karar': {'sonuc': 'AL', 'guvenSeviyesi': 'orta'},
        'degerleme': {'aiDegeri': 1485000, 'temizPiyasaDegeri': 1485000, 'toplamDegerKaybiTutar': 0, 'ozet': OZET,
                      'tavsiyeFiyat': 1440000, 'adilFiyatAraligi': {'min': 1395000, 'max': 1575000}, 'kalemler': []},
        'piyasa': {'emsalSayisi': 30, 'takipIlanSayisi': 30, 'kaynaklar': []},
        'ozet': {'riskler': ['Beyanı doğrulayın.'], 'pazarlikGerekceleri': [GEREKCE], 'simdiNeYapmali': 'Pazarlık edin.'},
        'pazarlikPlani': {'acilisTeklifi': 1395000, 'hedefFiyat': 1440000, 'sonTeklif': 1440000,
                          'adimlar': ['1.395.000 TL ile açın.'], 'gerekceler': [GEREKCE]},
        'rapor': {'id': 'r1', 'report_no': 'YD 2026-000099', 'created_at': '2026-12-04T10:00:00+00:00',
                  'verification_code': 'YD-TEST-0099'},
    }
    with pdfplumber.open(io.BytesIO(build_pdf(report))) as document:
        text = ' '.join((page.extract_text() or '').replace('\n', ' ') for page in document.pages)
    assert 'Pazarlık gerekçeleri' not in text
    assert text.count('1.486.698') == 1
    assert 'kaporta işlemi yok' not in text
    assert 'tamamı YerimeBak piyasa takibinden' in text and 'ilan da kullanıldı' not in text
