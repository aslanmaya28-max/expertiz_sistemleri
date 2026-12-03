# -*- coding: utf-8 -*-
"""Modül 8: Rapor ücreti indirimi, ROI kutusu, paylaşım özeti ve finans ayrımı."""
import io

import pdfplumber

from yerimebak_ai_v5.services import finance_service, pricing_service, valuation_discount
from yerimebak_ai_v5.services.valuation_report_pdf import build_pdf


def test_expertiz_totals_indirim_kdv_kuralini_bozmadan_duser():
    t0 = pricing_service.expertiz_totals(5000, 9000)
    assert t0["vat_tl"] == 1000.0 and t0["total_tl"] == 15000.0 and t0["valuation_discount_tl"] == 0.0
    t1 = pricing_service.expertiz_totals(5000, 9000, valuation_discount_tl=100)
    assert t1["service_fee_tl"] == 5000.0
    assert t1["vat_tl"] == 1000.0
    assert t1["package_price_tl"] == 9000.0
    assert t1["valuation_discount_tl"] == 100.0
    assert t1["total_tl"] == 14900.0


def test_finance_summary_degerleme_indirimini_ayri_gosterir():
    ozet = finance_service.summarize(
        requests=[{
            "id": "r1", "status": "Islemde", "payment_status": "paid",
            "service_fee_tl": 5000, "vat_tl": 1000, "package_price_tl": 9000,
            "valuation_discount_tl": 100, "total_tl": 14900,
            "firm_id": "otorapor", "firm_name": "Otorapor", "report_status": "draft",
        }],
        payment_orders=[],
    )
    assert ozet["ekspertiz"]["degerleme_indirimi_tl"] == 100.0
    assert ozet["ekspertiz"]["ciro_tl"] == 14900.0


def test_varsayilan_birim_kredi_fiyat_ayarindan_okunur():
    tutar = valuation_discount.varsayilan_birim_kredi_tl()
    assert tutar > 0


def test_pdf_roi_kutusu_yalniz_aktifken_ve_paylasim_ozetinde_kisisel_veri_yok():
    report = {
        "arac": {"marka": "Skoda", "model": "Kamiq", "paket": "1.0 TSI Premium", "yil": 2025, "km": 18000,
                 "yakit": "Benzin", "vites": "Otomatik", "ilanFiyati": 1795000},
        "degerleme": {"temizPiyasaDegeri": 1810000, "aiDegeri": 1810000, "piyasaDegeri": 1810000,
                      "toplamDegerKaybiTutar": 0, "tavsiyeFiyat": 1750000,
                      "adilFiyatAraligi": {"min": 1645000, "max": 1970000}, "kalemler": []},
        "piyasa": {"emsalSayisi": 5, "ortalama": 1810000, "medyan": 1810000, "kaynaklar": []},
        "ozet": {"piyasaKonumu": {"durum": "uyumlu", "metin": "Piyasayla uyumlu"},
                 "riskler": ["Beyanı doğrulayın."], "pazarlikGerekceleri": [], "simdiNeYapmali": "Ekspertiz."},
        "pazarlikPlani": {"acilisTeklifi": 1705000, "hedefFiyat": 1750000, "sonTeklif": 1750000,
                          "beklenenKazanc": {"min": 45000, "max": 90000},
                          "adimlar": ["1", "2", "3", "4"], "gerekceler": [], "kanitIlanlar": [], "saticiMesaji": "Merhaba"},
        "bilgiKaynaklari": [{"alan": "Piyasa", "kaynak": "internet_ilanlari", "aciklama": "Benzer ilanlar"}],
        "rapor": {"id": "c1", "report_no": "YD 2026-000046", "created_at": "2026-12-03T10:00:00+00:00",
                  "verification_code": "YD-GIZLI-9999"},
    }
    # Aktif değil -> ROI kutusu yok, paylaşım özeti var
    with pdfplumber.open(io.BytesIO(build_pdf(report, indirim=None))) as doc:
        t_kapali = " ".join("\n".join(p.extract_text() or "" for p in doc.pages).split())
    assert "Rapor ücreti indirimi" not in t_kapali
    assert "Paylaşım özeti" in t_kapali
    share_part = t_kapali.split("Paylaşım özeti")[1].split("YerimeBak Araç Değerleme Raporu ile analiz edildi")[0]
    assert "2025 Skoda Kamiq 1.0 TSI Premium · 18.000 km" in share_part
    assert "İlan: 1.795.000 TL · YerimeBak piyasa değeri: 1.810.000 TL" in share_part
    assert "Son teklif önerisi: 1.750.000 TL" in share_part
    assert "YerimeBak Araç Değerleme Raporu ile analiz edildi" in t_kapali
    assert "YD-GIZLI-9999" not in share_part and "/dogrula/" not in share_part

    # Aktif -> ROI kutusu var, Bilgi kaynaklarından önce
    with pdfplumber.open(io.BytesIO(build_pdf(report, indirim={"aktif": True, "tutar_tl": 100}))) as doc:
        t_acik = " ".join("\n".join(p.extract_text() or "" for p in doc.pages).split())
    assert "Bu rapor için ödediğiniz 100 TL karşılığında pazarlık planıyla 45.000 – 90.000 TL tasarruf potansiyeli elde ettiniz." in t_acik
    assert "YD 2026-000046" in t_acik.split("Rapor ücreti indirimi")[1].split("Paylaşım özeti")[0]
    assert t_acik.index("Rapor ücreti indirimi") < t_acik.index("Bilgi kaynakları")

    # Örnek modunda aktif verilse bile ROI kutusu çıkmaz
    with pdfplumber.open(io.BytesIO(build_pdf(report, ornek=True, indirim={"aktif": True, "tutar_tl": 100}))) as doc:
        t_ornek = " ".join("\n".join(p.extract_text() or "" for p in doc.pages).split())
    assert "Rapor ücreti indirimi" not in t_ornek


def test_paytr_sepeti_indirimde_pozitif_ve_toplam_esit():
    """İndirim negatif satır olmaz; sepet toplamı ödeme tutarına eşittir."""
    from yerimebak_ai_v5.services import checkout_service, pricing_service
    for indirim in (0, 75, 100):
        totals = pricing_service.expertiz_totals(5000, 2500, valuation_discount_tl=indirim)
        sepet = checkout_service.expertiz_basket(totals, 'Firma - Paket', 'YD 2026-000003')
        assert all(fiyat > 0 for _, fiyat, _ in sepet)
        assert round(sum(fiyat * adet for _, fiyat, adet in sepet), 2) == totals['total_tl']
