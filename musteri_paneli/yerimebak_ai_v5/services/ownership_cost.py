# -*- coding: utf-8 -*-
"""
Modül 4: "Alırsanız yıllık sabit giderler" (yalnız 2026 MTV + yıllık yakıt gideri).

2026 MTV tarifesi (I sayılı tarife, 01.01.2018 sonrası tescil; I/A 2017 ve öncesi tescil; elektrikli kW):
  Kaynak: 58 Seri No.lu Motorlu Taşıtlar Vergisi Genel Tebliği
          (31.12.2025 tarihli ve 33124 sayılı 5. Mükerrer Resmî Gazete, %18,95 artış)
  URL: https://www.gib.gov.tr/yardim-ve-kaynaklar/yararli-bilgiler/motorlu-tasitlar-vergisi-tutarlari
  Yürürlük: 2026-01-01

Değişmez kurallar:
- Uydurma rakam yok; girdisi/kaynağı olmayan satır gizlenir.
- Tablo 2026 dışında bir yıla aitse MTV satırı gösterilmez.
- OPENROUTER_API_KEY boşken ağ çağrısı yapılmaz ve bölüm gizli kalır.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import threading
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

import httpx

from yerimebak_ai_v5.services import pricing_service
from yerimebak_ai_v5.services.llm_json import oku

logger = logging.getLogger(__name__)

MTV_TARIFF_YEAR = 2026
MTV_EFFECTIVE_DATE = "2026-01-01"
MTV_SOURCE_NAME = "58 Seri No.lu MTV Genel Tebliği (Resmî Gazete 31.12.2025 / 33124-5. Mük.)"
MTV_SOURCE_URL = "https://www.gib.gov.tr/yardim-ve-kaynaklar/yararli-bilgiler/motorlu-tasitlar-vergisi-tutarlari"
ANNUAL_KM = 15_000
CACHE_VERSION = "ownership-cost-v1"
AI_TIMEOUT_SECONDS = 25.0

# 2026 (I) Sayılı Tarife — Otomobil, kaptıkaçtı, arazi taşıtları (TL / yıllık).
# Her yaş dilimi için taşıt değeri (matrah) kademeleri artan sırada (alt -> üst).
# 31.12.2017 öncesi tescillerde (I/A) matrah aranmaz, ilk tutar geçerlidir.
MTV_2026_ICE: Dict[Tuple[int, int], Dict[str, Tuple[int, ...]]] = {
    (0, 1300): {
        "1-3": (5750, 6319, 6902),
        "4-6": (4010, 4409, 4807),
        "7-11": (2238, 2459, 2693),
        "12-15": (1689, 1861, 2032),
        "16+": (593, 655, 706),
    },
    (1301, 1600): {
        "1-3": (10016, 11022, 12028),
        "4-6": (7510, 8264, 9012),
        "7-11": (4354, 4794, 5220),
        "12-15": (3077, 3375, 3685),
        "16+": (1181, 1290, 1408),
    },
    (1601, 1800): {
        "1-3": (17708, 21252),
        "4-6": (15226, 16600),
        "7-11": (8948, 9775),
        "12-15": (5458, 5964),
        "16+": (2113, 2307),
    },
    (1801, 2000): {
        "1-3": (27915, 33498),
        "4-6": (23625, 25784),
        "7-11": (13886, 15147),
        "12-15": (8264, 9012),
        "16+": (3248, 3547),
    },
    (2001, 2500): {
        "1-3": (41878, 50254),
        "4-6": (33413, 36448),
        "7-11": (20874, 22768),
        "12-15": (12465, 13606),
        "16+": (4930, 5378),
    },
}

# 2026 Tam Elektrikli Otomobil MTV Tarifesi (içten yanmalı muadilinin %25'i, kW bazlı, TL / yıllık).
MTV_2026_EV: Dict[Tuple[int, int], Dict[str, Tuple[int, ...]]] = {
    (0, 70): {"1-3": (1438, 1725), "4-6": (1003, 1201), "7-11": (560, 673)},
    (71, 85): {"1-3": (2504, 2755), "4-6": (1877, 2066), "7-11": (1088, 1198)},
    (86, 105): {"1-3": (4426,), "4-6": (3457,), "7-11": (2036,)},
    (106, 120): {"1-3": (6974,), "4-6": (5369,), "7-11": (3156,)},
    (121, 150): {"1-3": (10460,), "4-6": (7593,), "7-11": (4744,)},
    (151, 180): {"1-3": (14586, 17505), "4-6": (12688,), "7-11": (7926,)},
    (181, 210): {"1-3": (22214,), "4-6": (19988,), "7-11": (12039,)},
    (211, 240): {"1-3": (34930,), "4-6": (30161,), "7-11": (17762,)},
    (241, 9999): {"1-3": (57170, 68603), "4-6": (42871,), "7-11": (25388,)},
}

_cache_lock = threading.Lock()
_memory_cache: Dict[str, Dict[str, Any]] = {}


def _age_bracket(age: int) -> str:
    if age <= 3:
        return "1-3"
    if age <= 6:
        return "4-6"
    if age <= 11:
        return "7-11"
    if age <= 15:
        return "12-15"
    return "16+"


def is_electric_only(fuel: Optional[str]) -> bool:
    f = (fuel or "").casefold()
    return "elektrik" in f and "hibrit" not in f and "hybrid" not in f


def extract_engine_cc(package: Optional[str], model: Optional[str] = None) -> Optional[int]:
    """Paket/model metninden motor hacmi (cm³) çıkarır: '1.0 TSI' -> 1000, '1.6 CRDI' -> 1600."""
    text = f"{package or ''} {model or ''}"
    m_cc = re.search(r"\b(\d{3,4})\s*(?:cc|cm3|cm³)\b", text, re.I)
    if m_cc:
        val = int(m_cc.group(1))
        if 600 <= val <= 6000:
            return val
    m_liters = re.search(r"\b([0-5])[.,](\d)\b", text)
    if m_liters:
        liters = float(f"{m_liters.group(1)}.{m_liters.group(2)}")
        if 0.6 <= liters <= 5.5:
            return int(round(liters * 1000))
    return None


def extract_ev_kw(package: Optional[str], model: Optional[str] = None, hp: Optional[int] = None) -> Optional[int]:
    """Elektrikli araç motor gücü (kW) çıkarır; hp verildiyse 0,7355 ile çevirir."""
    text = f"{package or ''} {model or ''}"
    m_kw = re.search(r"\b(\d{2,3})\s*kw\b", text, re.I)
    if m_kw:
        val = int(m_kw.group(1))
        if 20 <= val <= 1000:
            return val
    if isinstance(hp, (int, float)) and 30 <= hp <= 1500:
        return int(round(float(hp) * 0.7355))
    return None


def calculate_mtv_2026(
    *,
    year: int,
    fuel: Optional[str] = None,
    engine_cc: Optional[int] = None,
    ev_kw: Optional[int] = None,
    first_reg_year: Optional[int] = None,
    tariff_year: Optional[int] = None,
) -> Optional[Dict[str, Any]]:
    """Resmî 2026 MTV tarifesine göre yıllık MTV tutarı veya matrah dilimi aralığı.

    Tablo 2026 dışında bir yıla aitse None döner. Girdisi eksikse uydurmaz, None döner.
    """
    current_year = tariff_year if tariff_year is not None else datetime.now().year
    if current_year != MTV_TARIFF_YEAR:
        return None
    assumed_reg = first_reg_year is None
    reg_year = int(first_reg_year or year)
    age = max(1, current_year - reg_year + 1)
    bracket = _age_bracket(age)

    if is_electric_only(fuel):
        if not ev_kw:
            return None
        row = next((tiers for (lo, hi), tiers in MTV_2026_EV.items() if lo <= ev_kw <= hi), None)
        if not row or bracket not in row:
            return None
        amounts = row[bracket]
        note_parts = [f"Elektrikli araç ({ev_kw} kW, {bracket} yaş; içten yanmalı muadilinin %25'i)"]
    else:
        if not engine_cc:
            return None
        row = next((tiers for (lo, hi), tiers in MTV_2026_ICE.items() if lo <= engine_cc <= hi), None)
        if not row or bracket not in row:
            return None
        amounts = (row[bracket][0],) if reg_year < 2018 else row[bracket]
        note_parts = [f"{engine_cc} cm³ ({bracket} yaş)"]

    if assumed_reg:
        note_parts.append("İlk tescil yılı model yılı kabul edildi")
    if len(amounts) > 1:
        note_parts.append("Taşıt değeri (matrah) dilimine göre aralık")

    return {
        "min": int(min(amounts)),
        "max": int(max(amounts)),
        "yasGrubu": bracket,
        "not": " · ".join(note_parts),
        "kaynak": MTV_SOURCE_NAME,
        "kaynakUrl": MTV_SOURCE_URL,
        "gecerlilikTarihi": MTV_EFFECTIVE_DATE,
    }


def _fuel_price_key(fuel: Optional[str]) -> Optional[str]:
    f = (fuel or "").casefold()
    if is_electric_only(f):
        return "elektrik"
    if "dizel" in f or "diesel" in f:
        return "dizel"
    if "lpg" in f:
        return "lpg"
    if "benzin" in f or "hibrit" in f or "hybrid" in f:
        return "benzin"
    return None


def _is_web_url(value: Any) -> bool:
    return isinstance(value, str) and value.strip().startswith(("https://", "http://"))


def _cache_key(brand: str, model: str, year: int, package: Optional[str], fuel: Optional[str]) -> str:
    raw = "|".join([CACHE_VERSION, brand.strip().lower(), model.strip().lower(),
                    str(year), (package or "").strip().lower(), (fuel or "").strip().lower()])
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _fetch_ai_ownership_data(
    *, brand: str, model: str, year: int, km: int, package: Optional[str],
    fuel: Optional[str], piyasa_degeri: float,
) -> Optional[Dict[str, Any]]:
    """OpenRouter üzerinden yalnız modelin ortalama yakıt tüketimini kaynak URL'siyle araştırır.

    OPENROUTER_API_KEY boşsa ağ çağrısı yapmaz, None döner.
    """
    api_key = (os.getenv("OPENROUTER_API_KEY") or "").strip()
    if not api_key:
        return None
    key = _cache_key(brand, model, year, package, fuel)
    with _cache_lock:
        if key in _memory_cache:
            return _memory_cache[key]

    ev = is_electric_only(fuel)
    unit = "kWh/100 km" if ev else "L/100 km"
    vehicle_desc = f"{year} {brand} {model} {package or ''} ({fuel or ''})".strip()
    prompt = (
        f"Şu araç için güvenilir web kaynağına dayalı ortalama karma yakıt/enerji tüketimini bul: {vehicle_desc}.\n"
        "Sadece geçerli JSON döndür:\n"
        f'{{"tuketim": {{"deger": <sayı ({unit})>, "birim": "{unit}", "kaynakUrl": "https://..."}}}}\n'
        "Kaynağı olmayan alanı null bırak."
    )
    model_name = os.getenv("OPENROUTER_RISK_MODEL", "perplexity/sonar")
    try:
        resp = httpx.post(
            "https://openrouter.ai/api/v1/chat/completions",
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json={"model": model_name, "messages": [{"role": "user", "content": prompt}], "temperature": 0.1},
            timeout=AI_TIMEOUT_SECONDS,
        )
        if resp.status_code != 200:
            return None
        content = (((resp.json().get("choices") or [{}])[0]).get("message") or {}).get("content") or ""
        parsed = oku(content)
        if not isinstance(parsed, dict):
            return None
        with _cache_lock:
            _memory_cache[key] = parsed
        return parsed
    except Exception as exc:
        logger.warning("[SAHIP_OLMA_MALIYETI] AI araması başarısız: %s", exc)
        return None


def build_ownership_cost(
    *,
    brand: str,
    model: str,
    year: int,
    km: int,
    package: Optional[str] = None,
    fuel: Optional[str] = None,
    hp: Optional[int] = None,
    piyasa_degeri: Optional[float] = None,
    first_reg_year: Optional[int] = None,
    tariff_year: Optional[int] = None,
    fuel_prices: Optional[Dict[str, Any]] = None,
    ai_data: Optional[Dict[str, Any]] = None,
    allow_network: bool = True,
) -> Optional[Dict[str, Any]]:
    """Modül 4 verisini oluşturur.

    Testte OPENROUTER_API_KEY boşsa ve ai_data enjekte edilmediyse ağ çağrısı yapılmaz ve
    bölüm gizli kalır (None döner).
    """
    # MTV resmî tarifeden hesaplanır, yapay zekâ gerektirmez: ağ/anahtar yoksa ya da yapay zekâ boş dönerse
    # yalnız yakıt satırı gizlenir, MTV yine gösterilir (Claude, 04.12.2026).
    if ai_data is None:
        if allow_network and (os.getenv("OPENROUTER_API_KEY") or "").strip():
            ai_data = _fetch_ai_ownership_data(
                brand=brand, model=model, year=year, km=km, package=package,
                fuel=fuel, piyasa_degeri=float(piyasa_degeri or 0),
            ) or {}
        else:
            ai_data = {}

    cc = extract_engine_cc(package, model)
    ev_kw = extract_ev_kw(package, model, hp) if is_electric_only(fuel) else None
    mtv = calculate_mtv_2026(
        year=year, fuel=fuel, engine_cc=cc, ev_kw=ev_kw,
        first_reg_year=first_reg_year, tariff_year=tariff_year,
    )

    if fuel_prices is None and isinstance((ai_data or {}).get("tuketim"), dict):
        try:
            fuel_prices = pricing_service.get_fuel_prices()
        except Exception:
            fuel_prices = None

    yakit_kalemi = None
    tuketim = ai_data.get("tuketim") if isinstance(ai_data, dict) else None
    f_key = _fuel_price_key(fuel)
    if (
        isinstance(tuketim, dict)
        and isinstance(tuketim.get("deger"), (int, float))
        and 0 < float(tuketim["deger"]) < 50
        and _is_web_url(tuketim.get("kaynakUrl"))
        and isinstance(fuel_prices, dict)
        and f_key
        and isinstance(fuel_prices.get(f_key), (int, float))
        and float(fuel_prices[f_key]) > 0
    ):
        birim_fiyat = float(fuel_prices[f_key])
        tuketim_deger = float(tuketim["deger"])
        yillik_tl = int(round((ANNUAL_KM / 100.0) * tuketim_deger * birim_fiyat, -2))
        birim = "kWh/100 km" if f_key == "elektrik" else "L/100 km"
        fiyat_birim = "TL/kWh" if f_key == "elektrik" else "TL/L"
        yakit_kalemi = {
            "min": yillik_tl,
            "max": yillik_tl,
            "tuketim": round(tuketim_deger, 1),
            "birim": birim,
            "birimFiyat": round(birim_fiyat, 2),
            "fiyatBirim": fiyat_birim,
            "yillikKm": ANNUAL_KM,
            "fiyatTarihi": fuel_prices.get("effective_date"),
            "fiyatNotu": fuel_prices.get("note") or "",
            "kaynakUrl": str(tuketim["kaynakUrl"]).strip(),
        }

    kalemler = [k for k in (mtv, yakit_kalemi) if k is not None]
    if not kalemler:
        return None

    toplam_min = sum(k["min"] for k in kalemler)
    toplam_max = sum(k["max"] for k in kalemler)
    eksik_var = len(kalemler) < 2
    toplam = {
        "min": toplam_min,
        "max": toplam_max,
        "etiket": "Gösterilen kalemler toplamı (yaklaşık)" if eksik_var else "Yaklaşık yıllık toplam",
        "eksikKalemVar": eksik_var,
    }

    return {
        "mtv": mtv,
        "yakit": yakit_kalemi,
        "toplam": toplam,
        "mtvTarih": MTV_EFFECTIVE_DATE if mtv else None,
        "yakitTarih": yakit_kalemi.get("fiyatTarihi") if yakit_kalemi else None,
    }
