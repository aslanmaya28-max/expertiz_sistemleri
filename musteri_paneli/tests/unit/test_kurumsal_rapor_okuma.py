# -*- coding: utf-8 -*-
"""051: kurumsal rapor çelişki hesaplama, müşteri gizliliği ve HEIC→JPEG dönüşümü birim testleri."""
import io
import zipfile

from PIL import Image
import pillow_heif

from yerimebak_ai_v5.services import expertiz_service, media_service, report_archive
from yerimebak_ai_v5.services.corporate_comparison import compare_corporate_reading

pillow_heif.register_heif_opener()


def _heic_bytes() -> bytes:
    img = Image.new("RGB", (64, 48), color=(0, 135, 111))
    buf = io.BytesIO()
    heif_file = pillow_heif.from_pillow(img)
    heif_file.save(buf, quality=80)
    return buf.getvalue()


def test_celiski_esit_farkli_hafif_tramer_ve_ciddi_bulgu():
    okuma = {
        "firma_adi": "Pilot Garage",
        "rapor_tarihi": "2026-12-04",
        "parts": {
            "kaput": "orijinal",
            "solOnKapi": "degisen",
            "sagOnCamurluk": "boyali",
        },
        "tramer_amount": 45000,
        "tramer_count": 2,
        "bulgular": [
            {"kategori": "motor", "metin": "Motor yağ kaçağı var", "ciddiyet": "ciddi"},
            {"kategori": "kaporta", "metin": "Tamponda çizik", "ciddiyet": "pazarlik"},
        ],
    }
    tam_rapor = {
        "adim1": {"hasarKayitToplamTutar": 15000, "hasarKayitAdet": 1},
        "adim4": {
            "parcaDurumlari": {
                "kaput": "orijinal",
                "solOnKapi": "orijinal",
                "sagOnCamurluk": "lokal_boyali",
            }
        },
        "adim5": {"motorDurumu": "iyi", "sanzimanDurumu": "iyi"},
    }

    sonuc = compare_corporate_reading(okuma, tam_rapor)
    assert sonuc is not None
    assert sonuc["firmaAdi"] == "Pilot Garage"
    assert sonuc["raporTarihi"] == "2026-12-04"

    by_alan = {c["alan"]: c for c in sonuc["celiskiler"]}
    # Eşit parça (kaput) çelişki üretmez
    assert "kaput" not in by_alan
    # Farklı parça -> önemli çelişki, beklenen metin
    assert by_alan["solOnKapi"]["siddet"] == "onemli"
    assert by_alan["solOnKapi"]["mesaj"] == "Sol Ön Kapı: kurumsal rapor Değişen, personel Orijinal"
    # lokal_boyali <-> boyali -> hafif çelişki
    assert by_alan["sagOnCamurluk"]["siddet"] == "hafif"
    # Tramer tutar & adet farkı
    assert by_alan["tramer_amount"]["tip"] == "tramer"
    assert by_alan["tramer_count"]["tip"] == "tramer"
    # Ciddi motor bulgusu + personel 'iyi' -> çelişki
    assert by_alan["motorDurumu"]["tip"] == "mekanik"
    assert "Motor yağ kaçağı var" in by_alan["motorDurumu"]["mesaj"]

    # Motor durumu 'sorunlu' olsaydı mekanik çelişkisi çıkmazdı
    tam_rapor["adim5"]["motorDurumu"] = "sorunlu"
    sonuc2 = compare_corporate_reading(okuma, tam_rapor)
    assert not any(c["alan"] == "motorDurumu" for c in sonuc2["celiskiler"])


def test_ciddi_kaporta_bulgusu_motora_eslenmez_ayri_uyari_olur():
    okuma = {
        "bulgular": [
            {"kategori": "kaporta", "metin": "Şasi düzeltilmiş", "ciddiyet": "ciddi"},
            {"kategori": "diger", "metin": "Hava yastığı açılmış", "ciddiyet": "ciddi"},
        ],
    }
    tam_rapor = {"adim5": {"motorDurumu": "iyi", "sanzimanDurumu": "mukemmel"}}
    sonuc = compare_corporate_reading(okuma, tam_rapor)
    assert sonuc is not None
    tipler = [c["tip"] for c in sonuc["celiskiler"]]
    assert tipler == ["ciddi_bulgu", "ciddi_bulgu"]
    assert not any(c["alan"] == "motorDurumu" for c in sonuc["celiskiler"])
    assert "Şasi düzeltilmiş" in sonuc["celiskiler"][0]["mesaj"]


def test_customer_ai_kurumsal_karsilastirma_icermiyor():
    ai = {
        "ekspertizDegerleme": {
            "aiDegeri": 1_200_000,
            "kurumsalKarsilastirma": {
                "firmaAdi": "Pilot Garage",
                "celiskiler": [{"alan": "solOnKapi", "mesaj": "Sol Ön Kapı: kurumsal rapor Değişen, personel Orijinal"}],
            },
        },
        "kurumsalKarsilastirma": {"celiskiler": []},
        "skorlar": {"genelPuan": 84},
    }
    public = expertiz_service._customer_ai(ai)
    assert public is not None
    assert "kurumsalKarsilastirma" not in public
    assert "kurumsalKarsilastirma" not in public["ekspertizDegerleme"]
    assert public["ekspertizDegerleme"]["aiDegeri"] == 1_200_000


def test_heic_to_jpeg_ve_zip_paketinde_kurumsal_heic_donusumu(monkeypatch, tmp_path):
    heic = _heic_bytes()
    pdf = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n"
    jpeg = media_service.heic_to_jpeg(heic)
    assert jpeg.startswith(b"\xff\xd8\xff")

    # Depolama taklidi
    store = {
        "corp1.heic": heic,
        "corp2.pdf": pdf,
    }
    monkeypatch.setattr(media_service, "read_stored_media", lambda row: store[row["file_name"]])

    row = {
        "id": "r-zip-1",
        "status": "published",
        "data": {"verification_code": "YB-TEST-1234", "report_no": "RAPOR 2026-000001"},
    }
    media_rows = [
        {
            "id": "m1",
            "report_id": "r-zip-1",
            "category": "corporate_report",
            "section": "kurumsal",
            "item_key": "rapor",
            "file_name": "corp1.heic",
            "original_name": "sayfa1.heic",
            "content_type": "image/heic",
        },
        {
            "id": "m2",
            "report_id": "r-zip-1",
            "category": "corporate_report",
            "section": "kurumsal",
            "item_key": "rapor",
            "file_name": "corp2.pdf",
            "original_name": "rapor.pdf",
            "content_type": "application/pdf",
        },
    ]

    # Müşteri paketi: kurumsal/*.jpg + kurumsal/*.pdf, orijinal/ yok
    cust_file, _ = report_archive.build_package(row, media_rows, admin=False)
    try:
        with zipfile.ZipFile(cust_file) as zf:
            names = set(zf.namelist())
            assert "kurumsal/01-kurumsal-rapor.jpg" in names
            assert "kurumsal/02-kurumsal-rapor.pdf" in names
            assert not any(n.startswith("orijinal/") for n in names)
            assert zf.read("kurumsal/01-kurumsal-rapor.jpg").startswith(b"\xff\xd8\xff")
            assert zf.read("kurumsal/02-kurumsal-rapor.pdf") == pdf
    finally:
        cust_file.close()

    # Admin paketi: ek olarak orijinal/01-kurumsal-rapor.heic
    adm_file, _ = report_archive.build_package(row, media_rows, admin=True)
    try:
        with zipfile.ZipFile(adm_file) as zf:
            names = set(zf.namelist())
            assert "kurumsal/01-kurumsal-rapor.jpg" in names
            assert "orijinal/01-kurumsal-rapor.heic" in names
            assert zf.read("orijinal/01-kurumsal-rapor.heic") == heic
    finally:
        adm_file.close()
