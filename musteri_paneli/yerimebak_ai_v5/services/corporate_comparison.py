# -*- coding: utf-8 -*-
"""Kurumsal ekspertiz raporundan okunan veriler ile personel bulgularını karşılaştırır.

Değerleme hesabına (değer kaybı / AI fiyatı) dokunmaz; yalnız admin onay
ekranında gösterilmek üzere çelişki listesi üretir.
"""
from typing import Any, Dict, List, Optional

from yerimebak_ai_v5.core.ai.inspection_valuation import PART_LABELS

DURUM_ETIKETLERI = {
    "orijinal": "Orijinal",
    "lokal_boyali": "Lokal Boyalı",
    "boyali": "Boyalı",
    "degisen": "Değişen",
    "sokulup_takilmis": "Sökülüp Takılmış",
    "hasarli": "Hasarlı",
}

MEKANIK_ETIKETLERI = {
    "mukemmel": "Mükemmel",
    "iyi": "İyi",
    "orta": "Orta",
    "sorunlu": "Sorunlu",
    "kotu": "Kötü",
    "agirHasar": "Ağır Hasar",
}

_KATEGORI_MEKANIK = {
    "motor": [("motorDurumu", "Motor")],
    "sanziman": [("sanzimanDurumu", "Şanzıman")],
    "alt_takim": [("frenSistemi", "Fren sistemi"), ("direksiyonSistemi", "Direksiyon / yürüyen")],
    "elektronik": [("elektrikSistemi", "Elektrik / OBD")],
}


def _tl(value: Optional[float]) -> str:
    if value is None:
        return "girilmedi"
    return f"{int(round(value)):,}".replace(",", ".") + " TL"


def _to_float(value: Any) -> Optional[float]:
    if value is None or isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _to_int(value: Any) -> Optional[int]:
    f = _to_float(value)
    return int(round(f)) if f is not None else None


def _personel_parcalari(tam_rapor: Dict[str, Any]) -> Dict[str, str]:
    adim4 = tam_rapor.get("adim4")
    if not isinstance(adim4, dict):
        return {}
    sonuc: Dict[str, str] = {}
    parcalar = adim4.get("parcaDurumlari")
    if isinstance(parcalar, dict):
        for k, v in parcalar.items():
            if isinstance(k, str) and isinstance(v, str) and v.strip():
                sonuc[k] = v.strip()
    liste = adim4.get("kontrolListesi")
    if isinstance(liste, list):
        for item in liste:
            if not isinstance(item, dict):
                continue
            key = item.get("key")
            durum = item.get("durum")
            if isinstance(key, str) and isinstance(durum, str) and durum.strip() and key not in sonuc:
                sonuc[key] = durum.strip()
    return sonuc


def compare_corporate_reading(
    kurumsal_okuma: Optional[Dict[str, Any]],
    tam_rapor: Optional[Dict[str, Any]],
) -> Optional[Dict[str, Any]]:
    """Kurumsal okuma sonucu ile personelin adım verileri arasındaki çelişkileri döner."""
    if not isinstance(kurumsal_okuma, dict) or not kurumsal_okuma:
        return None

    rapor = tam_rapor if isinstance(tam_rapor, dict) else {}
    adim1 = rapor.get("adim1") if isinstance(rapor.get("adim1"), dict) else {}
    adim5 = rapor.get("adim5") if isinstance(rapor.get("adim5"), dict) else {}
    celiskiler: List[Dict[str, Any]] = []

    # 1) Boya / kaporta parça karşılaştırması
    okunan_parcalar = kurumsal_okuma.get("parts") if isinstance(kurumsal_okuma.get("parts"), dict) else {}
    personel_parcalar = _personel_parcalari(rapor)
    for key, kurumsal_durum in okunan_parcalar.items():
        if not isinstance(kurumsal_durum, str) or not kurumsal_durum:
            continue
        personel_durum = personel_parcalar.get(key)
        if not personel_durum or kurumsal_durum == personel_durum:
            continue
        hafif = {kurumsal_durum, personel_durum} == {"lokal_boyali", "boyali"}
        etiket = PART_LABELS.get(key, key)
        k_etiket = DURUM_ETIKETLERI.get(kurumsal_durum, kurumsal_durum)
        p_etiket = DURUM_ETIKETLERI.get(personel_durum, personel_durum)
        celiskiler.append({
            "alan": key,
            "tip": "parca",
            "etiket": etiket,
            "kurumsal": kurumsal_durum,
            "personel": personel_durum,
            "siddet": "hafif" if hafif else "onemli",
            "mesaj": f"{etiket}: kurumsal rapor {k_etiket}, personel {p_etiket}",
        })

    # 2) Tramer tutarı ve adedi
    k_tutar = _to_float(kurumsal_okuma.get("tramer_amount"))
    p_tutar = _to_float(adim1.get("hasarKayitToplamTutar"))
    if k_tutar is not None and (p_tutar is not None or k_tutar > 0):
        if p_tutar is None or int(round(k_tutar)) != int(round(p_tutar)):
            celiskiler.append({
                "alan": "tramer_amount",
                "tip": "tramer",
                "etiket": "Tramer tutarı",
                "kurumsal": int(round(k_tutar)),
                "personel": int(round(p_tutar)) if p_tutar is not None else None,
                "siddet": "onemli",
                "mesaj": f"Tramer tutarı: kurumsal rapor {_tl(k_tutar)}, personel {_tl(p_tutar)}",
            })

    k_adet = _to_int(kurumsal_okuma.get("tramer_count"))
    p_adet = _to_int(adim1.get("hasarKayitAdet"))
    if k_adet is not None and (p_adet is not None or k_adet > 0):
        if p_adet is None or k_adet != p_adet:
            celiskiler.append({
                "alan": "tramer_count",
                "tip": "tramer",
                "etiket": "Tramer adedi",
                "kurumsal": k_adet,
                "personel": p_adet,
                "siddet": "onemli",
                "mesaj": f"Tramer adedi: kurumsal rapor {k_adet}, personel {p_adet if p_adet is not None else 'girilmedi'}",
            })

    # 3) Ciddi bulgu varken 5. adım mekanik alanı 'iyi' / 'mukemmel' ise
    bulgular = kurumsal_okuma.get("bulgular") if isinstance(kurumsal_okuma.get("bulgular"), list) else []
    eklenen_mekanik: set[tuple[str, str]] = set()
    for bulgu in bulgular:
        if not isinstance(bulgu, dict) or bulgu.get("ciddiyet") != "ciddi":
            continue
        metin = str(bulgu.get("metin") or "").strip()
        if not metin:
            continue
        kategori = str(bulgu.get("kategori") or "diger").strip().lower()
        hedefler = _KATEGORI_MEKANIK.get(kategori)
        if not hedefler:
            # Kaporta/diğer (şasi, hava yastığı, ağır hasar): mekanik alanla eşlenmez; admin ayrıca görür.
            if ("ciddi", metin) not in eklenen_mekanik:
                eklenen_mekanik.add(("ciddi", metin))
                celiskiler.append({
                    "alan": "ciddi_bulgu",
                    "tip": "ciddi_bulgu",
                    "etiket": "Ciddi bulgu",
                    "kurumsal": metin,
                    "personel": None,
                    "siddet": "onemli",
                    "mesaj": f"Kurumsal raporda ciddi bulgu: {metin} — personel raporunda karşılığını kontrol edin",
                })
            continue
        for alan, etiket in hedefler:
            durum = str(adim5.get(alan) or "").strip()
            if durum in ("iyi", "mukemmel") and (alan, metin) not in eklenen_mekanik:
                eklenen_mekanik.add((alan, metin))
                p_etiket = MEKANIK_ETIKETLERI.get(durum, durum)
                celiskiler.append({
                    "alan": alan,
                    "tip": "mekanik",
                    "etiket": etiket,
                    "kurumsal": metin,
                    "personel": durum,
                    "siddet": "onemli",
                    "mesaj": f"{etiket}: kurumsal raporda ciddi bulgu ({metin}), personel {p_etiket}",
                })

    return {
        "firmaAdi": kurumsal_okuma.get("firma_adi"),
        "raporTarihi": kurumsal_okuma.get("rapor_tarihi"),
        "celiskiler": celiskiler,
        "bulgular": bulgular,
    }
