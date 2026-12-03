# -*- coding: utf-8 -*-
"""Güncel pompa fiyatlarını otomatik çeker (04.12.2026, kullanıcı: "sistem otomatik alsın").

Ana kaynak Petrol Ofisi İstanbul (Avrupa) tablosu (benzin, motorin, otogaz). Benzin/motorin
alınamazsa Opet'in herkese açık fiyat servisi (İstanbul ilçelerinin ortancası) yedektir.
Fiyatlar KDV dahil TL/litre. Mantıksız değer (20–300 TL dışı) kullanılmaz; uydurma yok.
"""
import re
import statistics
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional

import httpx

PO_URL = "https://www.petrolofisi.com.tr/akaryakit-fiyatlari/istanbul-akaryakit-fiyatlari"
OPET_URL = "https://api.opet.com.tr/api/fuelprices/prices?ProvinceCode=34&IncludeAllProducts=true"
_UA = {"User-Agent": "Mozilla/5.0 (YerimeBak fiyat okuyucu)", "Accept": "text/html,application/json"}
_ALT, _UST = 20.0, 300.0
TR = timezone(timedelta(hours=3))  # Türkiye yaz saati uygulamıyor


def _makul(value: Optional[float]) -> Optional[float]:
    if value is None:
        return None
    return round(float(value), 2) if _ALT <= float(value) <= _UST else None


def parse_po(html: str) -> Dict[str, float]:
    """PO tablosundan İstanbul (Avrupa) satırının KDV dahil fiyatları; sütunlar başlıktan eşlenir."""
    thead = re.search(r"<thead.*?</thead>", html, re.S | re.I)
    satir = re.search(r'<tr[^>]*data-disctrict-name="ISTANBUL \(AVRUPA\)"[^>]*>(.*?)</tr>', html, re.S | re.I)
    if not thead or not satir:
        return {}
    basliklar = [re.sub(r"<[^>]+>|\s+", " ", b).strip().lower()
                 for b in re.findall(r"<th[^>]*>(.*?)</th>", thead.group(0), re.S | re.I)]
    hucreler = re.findall(r"<td[^>]*>(.*?)</td>", satir.group(1), re.S | re.I)
    if len(hucreler) != len(basliklar):
        return {}
    sonuc: Dict[str, float] = {}
    for baslik, hucre in zip(basliklar, hucreler):
        m = re.search(r'class="with-tax"[^>]*>\s*([\d.,]+)', hucre)
        if not m or "TL/LT" not in hucre.upper():
            continue
        try:
            deger = _makul(float(m.group(1).replace(",", ".")))
        except ValueError:
            continue
        if deger is None:
            continue
        if "95" in baslik and "benzin" not in sonuc:
            sonuc["benzin"] = deger
        elif "diesel" in baslik or "motorin" in baslik:
            sonuc.setdefault("dizel", deger)
        elif "otogaz" in baslik or "lpg" in baslik:
            sonuc.setdefault("lpg", deger)
    return sonuc


def parse_opet(data: object) -> Dict[str, float]:
    """Opet: İstanbul ilçelerinde benzin (A100) ve motorin (EcoForce A128) ortancası."""
    benzin: List[float] = []
    dizel: List[float] = []
    for ilce in data if isinstance(data, list) else []:
        for urun in (ilce or {}).get("prices") or []:
            kod, tutar = urun.get("productCode"), urun.get("amount")
            if not isinstance(tutar, (int, float)):
                continue
            if kod == "A100":
                benzin.append(float(tutar))
            elif kod == "A128":
                dizel.append(float(tutar))
    sonuc: Dict[str, float] = {}
    for anahtar, liste in (("benzin", benzin), ("dizel", dizel)):
        deger = _makul(statistics.median(liste)) if liste else None
        if deger is not None:
            sonuc[anahtar] = deger
    return sonuc


def fetch_current(timeout: float = 8.0) -> Optional[Dict[str, object]]:
    """Güncel fiyatlar; hiçbir kaynak okunamazsa None (çağıran son kayıtlı değeri kullanır)."""
    fiyat: Dict[str, float] = {}
    kaynaklar: List[str] = []
    with httpx.Client(timeout=timeout, headers=_UA, follow_redirects=True) as client:
        try:
            r = client.get(PO_URL)
            if r.status_code == 200:
                fiyat = parse_po(r.text)
                if fiyat:
                    kaynaklar.append("Petrol Ofisi İstanbul (Avrupa)")
        except httpx.HTTPError:
            pass
        if not {"benzin", "dizel"} <= fiyat.keys():
            try:
                r = client.get(OPET_URL)
                if r.status_code == 200:
                    yedek = parse_opet(r.json())
                    eklenen = {k: v for k, v in yedek.items() if k not in fiyat}
                    if eklenen:
                        fiyat.update(eklenen)
                        kaynaklar.append("Opet İstanbul")
            except (httpx.HTTPError, ValueError):
                pass
    if not fiyat:
        return None
    simdi = datetime.now(timezone.utc)
    return {
        **fiyat,
        "effective_date": simdi.astimezone(TR).date().isoformat(),
        "fetched_at": simdi.isoformat(),
        "note": f"{' ve '.join(kaynaklar)} pompa fiyatı (KDV dahil), otomatik güncellenir",
        "otomatik": True,
    }
