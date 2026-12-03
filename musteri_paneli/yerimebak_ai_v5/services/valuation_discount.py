# -*- coding: utf-8 -*-
"""
Modül 8: Değerleme raporu ücreti indirimi (yerinde ekspertizle birlikte aktif).

Kullanıcı kararı: "Ekspertiz bölümünü aktif ettiğimizde bu indirim de aktif olsun."
- Ayrı özellik bayrağı yok: service_area.degerleme_indirimi_aktif(user) tek kaynaktır.
- Tutar: müşterinin onaylı son kredi paketi satın alımındaki KDV dahil birim kredi bedeli
  (amount_tl / credits); bulunamazsa 1 kredi liste fiyatı (CREDIT_PACKAGES ayarından okunur).
- Koşullar: rapor aynı hesaba ait, rapor başına bir kez, iptal/iade edilirse yeniden açılır.
"""
from __future__ import annotations

from typing import Any, Dict, Optional

from yerimebak_ai_v5.core.database_config import DatabaseConfig
from yerimebak_ai_v5.services import service_area


def degerleme_indirimi_aktif(user: Optional[Dict[str, Any]] = None) -> bool:
    """Web service_area en az bir ilde talep açabiliyorsa indirim de aktiftir."""
    return service_area.degerleme_indirimi_aktif(user)


def varsayilan_birim_kredi_tl() -> float:
    """1 kredi liste fiyatı; sabit yazılmaz, CREDIT_PACKAGES ayarından okunur."""
    from yerimebak_ai_v5.services.payment_service import CREDIT_PACKAGES

    for pkg in CREDIT_PACKAGES.values():
        if int(pkg.get("credits") or 0) == 1 and float(pkg.get("price") or 0) > 0:
            return round(float(pkg["price"]), 2)
    valid = [
        float(p["price"]) / int(p["credits"])
        for p in CREDIT_PACKAGES.values()
        if int(p.get("credits") or 0) > 0 and float(p.get("price") or 0) > 0
    ]
    return round(min(valid), 2) if valid else 0.0


def rapor_indirim_tutari(user_id: Any, cursor: Any = None) -> float:
    """Müşterinin gerçekten ödediği kredi birim bedeli (KDV dahil paket ÷ kredi); yoksa liste fiyatı."""
    if not user_id:
        return varsayilan_birim_kredi_tl()

    def _query(cur: Any) -> Optional[float]:
        cur.execute("SELECT to_regclass('public.payment_orders') IS NOT NULL AS found")
        if not dict(cur.fetchone()).get("found"):
            return None
        cur.execute(
            """
            SELECT amount_tl, credits
            FROM payment_orders
            WHERE user_id::text = %s AND status = 'approved' AND credits > 0 AND amount_tl > 0
            ORDER BY COALESCE(approved_at, created_at) DESC
            LIMIT 1
            """,
            (str(user_id),),
        )
        row = cur.fetchone()
        if not row:
            return None
        row = dict(row)
        return round(float(row["amount_tl"]) / int(row["credits"]), 2)

    if cursor is not None:
        val = _query(cursor)
        return val if val and val > 0 else varsayilan_birim_kredi_tl()

    conn = DatabaseConfig.get_connection()
    try:
        cur = conn.cursor()
        val = _query(cur)
        conn.commit()
        return val if val and val > 0 else varsayilan_birim_kredi_tl()
    except Exception:
        return varsayilan_birim_kredi_tl()
    finally:
        DatabaseConfig.return_connection(conn)


def pdf_indirim_bilgisi(user: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    """PDF / site çalışma anı ROI kutusu bilgisi (rapor JSON'una kalıcı yazılmaz)."""
    if not degerleme_indirimi_aktif(user):
        return None
    tutar = rapor_indirim_tutari(user.get("id") if user else None)
    if tutar <= 0:
        return None
    return {"aktif": True, "tutar_tl": tutar}


def dogrula_ve_hesapla(cursor: Any, user: Dict[str, Any], valuation_report_no: str) -> Dict[str, Any]:
    """Ekspertiz talebinde verilen değerleme rapor numarasını doğrular ve indirim tutarını döner.

    Başarısızsa {"error": ..., "http_status": ..., "code": ...} döner.
    """
    report_no = str(valuation_report_no or "").strip()
    if not report_no:
        return {"error": "Değerleme rapor numarası boş", "http_status": 422, "code": "rapor_bulunamadi"}
    if not degerleme_indirimi_aktif(user):
        return {
            "error": "Yerinde ekspertiz şu an aktif değil; değerleme raporu indirimi uygulanamaz.",
            "http_status": 422,
            "code": "indirim_kapali",
        }
    cursor.execute(
        "SELECT id, user_id, report_no FROM analysis_history WHERE report_no = %s LIMIT 1",
        (report_no,),
    )
    row = cursor.fetchone()
    if not row:
        return {"error": "Değerleme raporu bulunamadı.", "http_status": 404, "code": "rapor_bulunamadi"}
    row = dict(row)
    if str(row.get("user_id")) != str(user.get("id")):
        return {
            "error": "Bu değerleme raporu hesabınıza ait değil.",
            "http_status": 403,
            "code": "rapor_baska_hesap",
        }
    cursor.execute(
        """
        SELECT id FROM expertiz_requests
        WHERE valuation_report_no = %s
          AND payment_status IN ('pending', 'paid', 'paid_simulation')
          AND COALESCE(status, '') NOT IN ('Iptal', 'cancelled')
        LIMIT 1
        """,
        (report_no,),
    )
    if cursor.fetchone():
        return {
            "error": "Bu değerleme raporu indirimi daha önce kullanılmış.",
            "http_status": 409,
            "code": "rapor_kullanilmis",
        }
    tutar = rapor_indirim_tutari(user.get("id"), cursor=cursor)
    return {
        "amount_tl": tutar,
        "report_no": report_no,
        "report_id": str(row["id"]),
    }
