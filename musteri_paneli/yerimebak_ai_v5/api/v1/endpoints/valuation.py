# -*- coding: utf-8 -*-
"""
Musteri arac degerlemesi: ilan linki veya elle giris + boya/degisen/tramer.
Her analiz 1 kredi; yeterli piyasa verisi yoksa kredi dusulmez.
"""
import asyncio
from uuid import UUID
from datetime import date
from typing import Any, Dict, Optional, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field

from yerimebak_ai_v5.api.v1.endpoints.auth import get_current_user
from yerimebak_ai_v5.services import valuation_service, listing_extract

router = APIRouter()


class InspectionFinding(BaseModel):
    kategori: Literal['motor', 'sanziman', 'kaporta', 'alt_takim', 'elektronik', 'diger']
    metin: str = Field(min_length=1, max_length=400)
    ciddiyet: Literal['ciddi', 'pazarlik', 'bilgi']


class ValuationRequest(BaseModel):
    request_id: Optional[UUID] = None
    listing_url: Optional[str] = None
    brand: Optional[str] = None
    model: Optional[str] = None
    package: Optional[str] = None
    year: Optional[int] = None
    km: Optional[int] = None
    listed_price: Optional[int] = None
    fuel: Optional[str] = None
    transmission: Optional[str] = None
    # parca anahtari -> orijinal | lokal_boyali | boyali | degisen
    parts: Optional[Dict[str, str]] = None
    tramer_amount: Optional[int] = None
    tramer_count: Optional[int] = None
    # Geçiş yılında müşterinin seçtiği kasa: "yeni" | "eski" (bilinmiyorsa boş)
    kasa: Optional[str] = Field(default=None, pattern="^(yeni|eski)$")
    # Motor gücü (hp): kasa değişiminde güç de değişir; farklı güçteki ilanlar emsal sayılmaz
    hp: Optional[int] = Field(default=None, ge=40, le=800)
    kaynak_turu: Optional[Literal['ekspertiz_raporu', 'ilan', 'musteri']] = None
    bulgular: list[InspectionFinding] = Field(default_factory=list, max_length=30)
    ekspertiz_firma_adi: Optional[str] = Field(default=None, max_length=120)
    ekspertiz_rapor_tarihi: Optional[date] = None


def _raise_if_error(result: Dict[str, Any]) -> Dict[str, Any]:
    if "error" in result:
        detail: Any = result["error"]
        if result.get("code"):
            detail = {"message": result["error"], "code": result["code"]}
        raise HTTPException(status_code=int(result.get("http_status") or 400), detail=detail)
    return result


@router.get("/prefill")
async def prefill(url: str = Query(..., min_length=8), user: Dict[str, Any] = Depends(get_current_user)) -> Dict[str, Any]:
    loop = asyncio.get_event_loop()
    await _consume_daily(user)
    return _raise_if_error(await loop.run_in_executor(None, valuation_service.prefill_from_link, url))


class PrefillTextRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=60000)  # tüm sayfa (Ctrl+A) yapıştırılabilir


async def _consume_daily(user):
    allowed = await asyncio.get_event_loop().run_in_executor(None, listing_extract.consume_daily, user["id"])
    if not allowed:
        raise HTTPException(status_code=429, detail="Günlük 20 ilan çıkarımı sınırına ulaştınız.")


@router.post("/prefill-text")
async def prefill_text(payload: PrefillTextRequest, user: Dict[str, Any] = Depends(get_current_user)) -> Dict[str, Any]:
    if not payload.text.strip():
        raise HTTPException(status_code=422, detail="İlan metni boş olamaz.")
    await _consume_daily(user)
    return await asyncio.get_event_loop().run_in_executor(None, listing_extract.from_text, payload.text)


@router.get("/parts")
async def parts() -> Dict[str, Any]:
    """Formda gosterilen kaporta parcalari ve durum secenekleri."""
    from yerimebak_ai_v5.core.ai.inspection_valuation import PART_LABELS

    return {
        "parts": [{"key": k, "label": v} for k, v in PART_LABELS.items()],
        "statuses": [
            {"key": "orijinal", "label": "Orijinal"},
            {"key": "lokal_boyali", "label": "Lokal Boyalı"},
            {"key": "boyali", "label": "Boyalı"},
            {"key": "degisen", "label": "Değişen"},
        ],
        "cost_credits": valuation_service.ANALYSIS_COST,
    }


@router.post('/inspection-photo')
async def inspection_photo(request: Request, user: Dict[str, Any] = Depends(get_current_user)):
    from yerimebak_ai_v5.services import inspection_photo as photo
    from yerimebak_ai_v5.services.inspection_photo_upload import files_from_request
    await _consume_daily(user)
    try:
        files = await files_from_request(request)
        return await asyncio.get_running_loop().run_in_executor(None, photo.read, files)
    except photo.PhotoError as exc:
        raise HTTPException(exc.status, str(exc)) from None


@router.post('/prefill-screenshot')
async def prefill_screenshot(request: Request, user: Dict[str, Any] = Depends(get_current_user)):
    """Telefondaki müşteri: ilan ekran görüntüsünden araç bilgisi (Sahibinden metni kopyalanamıyor)."""
    from yerimebak_ai_v5.services import listing_screenshot
    from yerimebak_ai_v5.services.inspection_photo import PhotoError
    from yerimebak_ai_v5.services.inspection_photo_upload import files_from_request
    await _consume_daily(user)
    try:
        files = await files_from_request(request)
        return await asyncio.get_running_loop().run_in_executor(None, listing_screenshot.read, files)
    except PhotoError as exc:
        raise HTTPException(exc.status, str(exc)) from None


@router.get("/generation")
async def generation(brand: str = Query(..., max_length=60), model: str = Query(..., max_length=60),
                     year: int = Query(..., ge=1980, le=2100),
                     user: Dict[str, Any] = Depends(get_current_user)) -> Dict[str, Any]:
    """Formda kasa sorusu: yıl bir kasa geçiş yılıysa iki seçenek döner (model başına 1 yıl saklanır)."""
    await _consume_daily(user)  # ilk sorgu ücretli (~0,015 $); kötüye kullanıma karşı günlük sınır
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(None, valuation_service.generation_choices, brand, model, year)


@router.post("/analyze")
async def analyze(payload: ValuationRequest, user: Dict[str, Any] = Depends(get_current_user)) -> Dict[str, Any]:
    loop = asyncio.get_event_loop()
    return _raise_if_error(await loop.run_in_executor(None, valuation_service.analyze, user, payload.model_dump(mode='json')))


@router.get("/discount-status")
def discount_status(user: Dict[str, Any] = Depends(get_current_user)) -> Dict[str, Any]:
    """Ekspertizle birlikte aktif olan değerleme raporu indiriminin çalışma anı durumu."""
    from yerimebak_ai_v5.services import valuation_discount
    info = valuation_discount.pdf_indirim_bilgisi(user)
    if not info:
        return {"aktif": False, "tutarTl": 0}
    return {"aktif": True, "tutarTl": info["tutar_tl"]}


@router.get('/reports')
def reports(limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0),
            user: Dict[str, Any] = Depends(get_current_user)):
    from yerimebak_ai_v5.services.valuation_reports import list_reports
    return list_reports(user['id'], limit, offset)


@router.get('/reports/{report_id}')
def report(report_id: str, user: Dict[str, Any] = Depends(get_current_user)):
    from yerimebak_ai_v5.services.valuation_reports import get_report
    return _raise_if_error(get_report(user['id'], report_id))


@router.delete('/reports/{report_id}')
def delete_report(report_id: str, user: Dict[str, Any] = Depends(get_current_user)):
    """Müşteri kendi değerleme raporunu listesinden siler (kayıt ve doğrulama korunur)."""
    from yerimebak_ai_v5.services.valuation_reports import hide_report
    return _raise_if_error(hide_report(user['id'], report_id))


@router.get('/reports/{report_id}/pdf')
def report_pdf(report_id: str, user: Dict[str, Any] = Depends(get_current_user)):
    from fastapi.responses import Response
    from yerimebak_ai_v5.services.valuation_reports import get_report
    from yerimebak_ai_v5.services.valuation_report_pdf import build_pdf
    from yerimebak_ai_v5.services import valuation_discount
    snapshot = _raise_if_error(get_report(user['id'], report_id))
    if snapshot.get('ozet_kayit'):
        raise HTTPException(409, 'Bu özet kaydın tam raporu bulunmuyor')
    indirim = valuation_discount.pdf_indirim_bilgisi(user)
    return Response(build_pdf(snapshot, indirim=indirim), media_type='application/pdf',
                    headers={'Content-Disposition': f'attachment; filename="degerleme-{snapshot["rapor"]["id"]}.pdf"',
                             'Cache-Control': 'private, no-store'})
