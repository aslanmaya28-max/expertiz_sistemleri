# -*- coding: utf-8 -*-
"""Az ilanı olan araçlar (Mercedes G kasa, Tata, Lada ...): ilan adları ve sürüm kodu.

Web aramasının iki turu yeterli ilan bulamazsa üçüncü "nadir araç" turu bu adlarla arar.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

# (marka, müşterinin yazabileceği modeller) -> ilanlarda geçen adlar (ilki sistemde kullanılan ad)
_NAMES = (
    (("mercedes-benz", "mercedes", "mercedes benz"), ("g serisi", "g", "g class", "g-class", "g sinifi", "g kasa"),
     ("G Serisi", "G Class", "G Wagon W463")),
    # Tata'nın "Vesta" adlı modeli yoktur; Türkiye'de satılan hatchback'i "Vista"dır.
    (("tata",), ("vista", "vesta", "indica vista"), ("Vista", "Indica Vista")),
    (("lada",), ("vesta",), ("Vesta", "Vesta SW Cross")),
    (("lada",), ("niva", "niva 4x4", "4x4"), ("Niva", "4x4 Urban")),
)
# Tek kasası 15 yıldan uzun üretilen modeller (kasa listesindeki aralık sınırı bunlarda geniş)
_LONG_RUNNING = {("mercedes-benz", "g serisi"), ("lada", "niva"), ("land rover", "defender")}
# G serisinde sürümler arasında fiyat kat kat farklıdır (G 63 AMG ile G 350 d aynı emsal olamaz).
_G_CODE = re.compile(r"(?<![a-z0-9])g(?:[ \-]serisi|[ \-]class)?[ \-]?(63|65|55|500|550|400|350|320|300|290|270|250)(?!\d)")


def _key(vehicle: Dict[str, Any]) -> tuple:
    from yerimebak_ai_v5.services.web_market_reference import fold

    brand = re.sub(r"\s*-\s*", "-", fold(vehicle.get("brand")).strip())  # "Mercedes - Benz"
    return brand, " ".join(fold(vehicle.get("model")).split())


def names(vehicle: Dict[str, Any]) -> List[str]:
    brand, model = _key(vehicle)
    for brands, models, result in _NAMES:
        if brand in brands and model in models:
            return list(result)
    return [str(vehicle.get("model") or "").strip()]


def canonical_model(vehicle: Dict[str, Any]) -> str:
    return names(vehicle)[0]


def max_span(vehicle: Dict[str, Any], default: int) -> int:
    brand, model = _key(vehicle)
    brand = "mercedes-benz" if brand.startswith("mercedes") else brand
    return 40 if (brand, model) in _LONG_RUNNING else default


def version_code(brand: Any, text: str) -> Optional[str]:
    """Metindeki G serisi sürüm kodu ("63", "350"); Mercedes değilse ya da yazmıyorsa None."""
    from yerimebak_ai_v5.services.web_market_reference import fold

    if not fold(brand).startswith("mercedes"):
        return None
    codes = set(_G_CODE.findall(fold(text)))
    return codes.pop() if len(codes) == 1 else None
