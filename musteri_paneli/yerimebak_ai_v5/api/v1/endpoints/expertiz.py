# -*- coding: utf-8 -*-
"""
Kurumsal ekspertiz talep API'si.
"""
from typing import Any, Dict, Optional
# 'quote' adi asagidaki /quote uc noktasiyla cakismasin
from urllib.parse import quote as url_quote

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, Response, StreamingResponse
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool
from pydantic import BaseModel, Field, StrictInt

from yerimebak_ai_v5.api.v1.endpoints.auth import get_admin_user, get_authenticated_user, get_current_user_optional
from yerimebak_ai_v5.services import (
    checkout_service,
    customer_service,
    dispatch_service,
    finance_service,
    media_service,
    notification_service,
    invoice_export,
    paytr_service,
    personnel_service,
    pricing_service,
    refund_service,
)
from yerimebak_ai_v5.services.expertiz_service import (
    create_unpaid_request,
    get_admin_report,
    get_customer_report,
    get_expertiz_packages,
    list_admin_reports,
    list_customer_reports,
    list_customer_requests,
    publish_admin_report,
    reject_admin_report,
)

router = APIRouter()


class CreateExpertizRequest(BaseModel):
    firm_id: str
    package_id: str
    listing_id: Optional[int] = None
    listing_url: Optional[str] = None
    plate: Optional[str] = None
    city: Optional[str] = None
    district: Optional[str] = None
    note: Optional[str] = None
    # Linkle veya elle girilen arac: brand, model, year, km, price, fuel, transmission
    vehicle: Optional[Dict[str, Any]] = None
    # On Bilgilendirme Formu + Mesafeli Satis Sozlesmesi onayi (zorunlu)
    contract_accepted: bool = False
    # Randevu (müşteri satıcıyla ayarlar) ve araç bulunamama onayı — sözleşme 2026-11-09 bölüm 2
    appointment_at: Optional[str] = None
    address: Optional[str] = None
    seller_name: Optional[str] = None
    seller_phone: Optional[str] = None
    not_found_accepted: bool = False
    valuation_report_no: Optional[str] = None


class PricingSettingsRequest(BaseModel):
    service_fee_tl: Optional[float] = None
    vehicle_inflation_monthly_pct: Optional[float] = None
    inflation_note: Optional[str] = None
    inflation_effective_date: Optional[str] = None
    fuel_prices: Optional[Dict[str, Any]] = None


class FirmRequest(BaseModel):
    name: Optional[str] = None
    active: Optional[bool] = None
    sort_order: Optional[int] = None
    source_url: Optional[str] = None
    verified: Optional[bool] = None


class PackageRequest(BaseModel):
    name: Optional[str] = None
    price: Optional[float] = None
    features: Optional[Any] = None
    active: Optional[bool] = None
    sort_order: Optional[int] = None


class RejectReportRequest(BaseModel):
    reason: str


class PublishReportRequest(BaseModel):
    admin_note: Optional[str] = None


class MarketValueRequest(BaseModel):
    # None: admin duzeltmesini kaldirir, yapay zekanin buldugu degere doner
    value: Optional[int] = None
    note: Optional[str] = None


class AssignRequest(BaseModel):
    personnel_id: str
    note: Optional[str] = None


class UnassignRequest(BaseModel):
    reason: Optional[str] = None


class CustomerStatusRequest(BaseModel):
    active: bool
    reason: Optional[str] = None


class CustomerCreditsRequest(BaseModel):
    amount: StrictInt = Field(ge=-10000, le=10000)
    reason: str = Field(min_length=1, max_length=2000)




class CancelRequestPayload(BaseModel):
    reason: str
    refund: bool = True


class NotFoundNote(BaseModel):
    note: str = ""


class NotFoundRefundPayload(BaseModel):
    reason: str = ""


class DutyRequest(BaseModel):
    on_duty: bool


class NotificationReadRequest(BaseModel):
    # Bos/None: tum okunmamislar okundu yapilir
    ids: Optional[list] = None


class TaskReportPayload(BaseModel):
    tam_rapor: Dict[str, Any]


def _raise_if_error(result: Dict[str, Any]) -> Dict[str, Any]:
    if "error" in result:
        # Kodlu hatalar {"message", "code"} döner: formlar alanın altında gösterir (sözleşme 2026-11-09).
        detail: Any = {"message": result["error"], "code": result["code"]} if result.get("code") else result["error"]
        raise HTTPException(status_code=int(result.get("http_status") or 400), detail=detail)
    return result


def _saha(result: Dict[str, Any]) -> Dict[str, Any]:
    """Personele giden görev yanıtı: müşteri/satıcı iletişim bilgisi yok (kontrol merkezi, 9 Kasım 2026)."""
    from yerimebak_ai_v5.services import control_center
    return control_center.personel_gorunumu(result)


def get_personnel_user(user: Dict[str, Any] = Depends(get_authenticated_user)) -> Dict[str, Any]:
    if not dispatch_service.is_personnel(user):
        raise HTTPException(status_code=403, detail="Bu işlem sadece saha personeli içindir")
    return user


@router.get("/packages")
async def packages() -> Dict[str, Any]:
    return get_expertiz_packages()


@router.get("/quote")
async def quote(
    firm_id: str,
    package_id: str,
    valuation_report_no: Optional[str] = None,
    user: Optional[Dict[str, Any]] = Depends(get_current_user_optional),
) -> Dict[str, Any]:
    """Hizmet bedeli + paket + KDV (- varsa değerleme raporu indirimi) toplam tutar."""
    return _raise_if_error(checkout_service.quote_expertiz(
        firm_id, package_id, user=user, valuation_report_no=valuation_report_no,
    ))


@router.post("/requests")
async def request_expertiz(
    request: CreateExpertizRequest,
    http_request: Request,
    user: Dict[str, Any] = Depends(get_authenticated_user),
) -> Dict[str, Any]:
    """Odeme akisi icin mevcut talep endpointi."""
    ip = paytr_service.client_ip(
        {k.lower(): v for k, v in http_request.headers.items()},
        http_request.client.host if http_request.client else None,
    )
    return _raise_if_error(checkout_service.start_expertiz_checkout(request.model_dump(), user, ip))


@router.post("/requests/unpaid")
async def request_expertiz_unpaid(
    request: CreateExpertizRequest,
    user: Dict[str, Any] = Depends(get_authenticated_user),
) -> Dict[str, Any]:
    """Tahsilat yapmadan talep olusturur ve atama kuyruguna ekler."""
    return _raise_if_error(create_unpaid_request(request.model_dump(), user))


@router.get("/requests")
async def my_expertiz_requests(
    user: Dict[str, Any] = Depends(get_authenticated_user),
) -> Dict[str, Any]:
    return list_customer_requests(user)


@router.get("/reports")
async def my_published_reports(
    user: Dict[str, Any] = Depends(get_authenticated_user),
) -> Dict[str, Any]:
    return list_customer_reports(user)


@router.get("/admin/reports")
async def admin_reports(
    status: Optional[str] = None,
    limit: int = 100,
    admin: Dict[str, Any] = Depends(get_admin_user),
) -> Dict[str, Any]:
    return list_admin_reports(status=status, limit=limit)


@router.get("/admin/reports/{report_id}")
async def admin_report_detail(
    report_id: str,
    admin: Dict[str, Any] = Depends(get_admin_user),
) -> Dict[str, Any]:
    result = get_admin_report(report_id)
    if "error" in result:
        raise HTTPException(status_code=404, detail=result["error"])
    return result


@router.post("/admin/reports/{report_id}/reanalyze")
async def admin_reanalyze_report(
    report_id: str,
    admin: Dict[str, Any] = Depends(get_admin_user),
) -> Dict[str, Any]:
    """Merkezi AI degerlemesini (piyasa + ekspertiz bulgulari) yeniden calistirir."""
    result = await dispatch_service.reanalyze_report(report_id, admin)
    if "error" in result:
        raise HTTPException(status_code=result.get("http_status", 400), detail=result["error"])
    return result


@router.post("/admin/reports/{report_id}/market-value")
async def admin_set_market_value(
    report_id: str,
    request: MarketValueRequest,
    admin: Dict[str, Any] = Depends(get_admin_user),
) -> Dict[str, Any]:
    """Onaydan once temiz piyasa degerini duzeltir; yapay zeka degeri ile birlikte kaydedilir."""
    result = await dispatch_service.set_market_value_override(report_id, request.value, request.note, admin)
    if "error" in result:
        raise HTTPException(status_code=result.get("http_status", 400), detail=result["error"])
    return result


@router.post("/admin/reports/{report_id}/publish")
async def admin_publish_report(
    report_id: str,
    request: Optional[PublishReportRequest] = None,
    admin: Dict[str, Any] = Depends(get_admin_user),
) -> Dict[str, Any]:
    result = publish_admin_report(report_id, admin, admin_note=(request.admin_note if request else None))
    if "error" in result:
        raise HTTPException(status_code=result.get("http_status", 400), detail=result["error"])
    return result


@router.post("/admin/reports/{report_id}/reject")
async def admin_reject_report(
    report_id: str,
    request: RejectReportRequest,
    admin: Dict[str, Any] = Depends(get_admin_user),
) -> Dict[str, Any]:
    result = reject_admin_report(report_id, request.reason, admin)
    if "error" in result:
        raise HTTPException(status_code=result.get("http_status", 400), detail=result["error"])
    return result


@router.get("/reports/{report_id}")
async def my_published_report_detail(
    report_id: str,
    user: Dict[str, Any] = Depends(get_authenticated_user),
) -> Dict[str, Any]:
    result = get_customer_report(report_id, user)
    if "error" in result:
        raise HTTPException(status_code=404, detail=result["error"])
    return result


# ---------------------------------------------------------------------------
# Admin: fiyatlandirma (hizmet bedeli, arac enflasyonu, firma / paket katalogu)
# ---------------------------------------------------------------------------

@router.get("/admin/pricing")
async def admin_pricing(admin: Dict[str, Any] = Depends(get_admin_user)) -> Dict[str, Any]:
    settings = pricing_service.get_pricing_settings()
    return {**settings, "firms": pricing_service.list_firms(include_inactive=True)}


@router.put("/admin/pricing/settings")
async def admin_update_pricing(payload: PricingSettingsRequest, admin: Dict[str, Any] = Depends(get_admin_user)) -> Dict[str, Any]:
    return _raise_if_error(pricing_service.update_pricing_settings(payload.model_dump(exclude_none=True), admin))


@router.post("/admin/firms")
async def admin_create_firm(payload: FirmRequest, admin: Dict[str, Any] = Depends(get_admin_user)) -> Dict[str, Any]:
    return _raise_if_error(pricing_service.save_firm(payload.model_dump(exclude_none=True)))


@router.put("/admin/firms/{firm_id}")
async def admin_update_firm(firm_id: str, payload: FirmRequest, admin: Dict[str, Any] = Depends(get_admin_user)) -> Dict[str, Any]:
    return _raise_if_error(pricing_service.save_firm(payload.model_dump(exclude_none=True), firm_id))


@router.delete("/admin/firms/{firm_id}")
async def admin_deactivate_firm(firm_id: str, admin: Dict[str, Any] = Depends(get_admin_user)) -> Dict[str, Any]:
    return _raise_if_error(pricing_service.delete_firm(firm_id))


@router.post("/admin/firms/{firm_id}/packages")
async def admin_create_package(firm_id: str, payload: PackageRequest, admin: Dict[str, Any] = Depends(get_admin_user)) -> Dict[str, Any]:
    return _raise_if_error(pricing_service.save_package(firm_id, payload.model_dump(exclude_none=True)))


@router.put("/admin/firms/{firm_id}/packages/{package_id}")
async def admin_update_package(
    firm_id: str, package_id: str, payload: PackageRequest, admin: Dict[str, Any] = Depends(get_admin_user),
) -> Dict[str, Any]:
    return _raise_if_error(pricing_service.save_package(firm_id, payload.model_dump(exclude_none=True), package_id))


@router.delete("/admin/firms/{firm_id}/packages/{package_id}")
async def admin_deactivate_package(firm_id: str, package_id: str, admin: Dict[str, Any] = Depends(get_admin_user)) -> Dict[str, Any]:
    return _raise_if_error(pricing_service.delete_package(firm_id, package_id))


@router.get("/admin/finance/summary")
async def admin_finance_summary(
    admin: Dict[str, Any] = Depends(get_admin_user),
) -> Dict[str, Any]:
    return _raise_if_error(finance_service.get_admin_finance_summary())


@router.get("/admin/customers")
async def admin_list_customers(
    search: Optional[str] = None,
    limit: int = 200,
    admin: Dict[str, Any] = Depends(get_admin_user),
) -> Dict[str, Any]:
    return _raise_if_error(customer_service.list_customers(search=search, limit=limit))


@router.get("/admin/customers/{customer_id}")
async def admin_customer_detail(
    customer_id: int,
    admin: Dict[str, Any] = Depends(get_admin_user),
) -> Dict[str, Any]:
    return _raise_if_error(customer_service.get_customer(customer_id))


@router.post("/admin/customers/{customer_id}/credits")
async def admin_adjust_customer_credits(
    customer_id: int,
    payload: CustomerCreditsRequest,
    admin: Dict[str, Any] = Depends(get_admin_user),
) -> Dict[str, Any]:
    return _raise_if_error(customer_service.adjust_customer_credits(customer_id, payload.amount, payload.reason, admin))




@router.post("/admin/customers/{customer_id}/status")
async def admin_set_customer_status(
    customer_id: int,
    payload: CustomerStatusRequest,
    admin: Dict[str, Any] = Depends(get_admin_user),
) -> Dict[str, Any]:
    return _raise_if_error(
        customer_service.set_customer_active(customer_id, payload.active, payload.reason or "", admin)
    )


class TesterRequest(BaseModel):
    tester: bool


class ServiceAreaRequest(BaseModel):
    cities: list


@router.post("/admin/customers/{customer_id}/tester")
async def admin_set_customer_tester(
    customer_id: int,
    payload: TesterRequest,
    admin: Dict[str, Any] = Depends(get_admin_user),
) -> Dict[str, Any]:
    """Test kullanıcısı: 'test' durumundaki illerde ve genel anahtar kapalıyken talep açabilir."""
    from yerimebak_ai_v5.services import service_area
    return _raise_if_error(await run_in_threadpool(service_area.test_kullanicisi_yap, customer_id, payload.tester))


# ---------------------------------------------------------------------------
# Hizmet bölgesi: il başına acik / test / kapali (sözleşme 2026-11-09 bölüm 1)
# ---------------------------------------------------------------------------

@router.get("/service-area")
async def service_area_public(user: Optional[Dict[str, Any]] = Depends(get_current_user_optional)) -> Dict[str, Any]:
    from yerimebak_ai_v5.services import service_area
    return await run_in_threadpool(service_area.bolge_durumu, user)


@router.get("/admin/service-area")
async def service_area_admin(admin: Dict[str, Any] = Depends(get_admin_user)) -> Dict[str, Any]:
    from yerimebak_ai_v5.services import service_area
    return await run_in_threadpool(service_area.bolge_durumu, admin)


@router.put("/admin/service-area")
async def service_area_update(
    payload: ServiceAreaRequest, admin: Dict[str, Any] = Depends(get_admin_user)
) -> Dict[str, Any]:
    from yerimebak_ai_v5.services import service_area
    return _raise_if_error(await run_in_threadpool(service_area.bolgeleri_guncelle, payload.model_dump(), admin))


# ---------------------------------------------------------------------------
# Admin: talep kuyrugu ve personel atama
# ---------------------------------------------------------------------------

@router.get("/admin/requests")
async def admin_list_requests(
    bucket: Optional[str] = None,
    region_id: Optional[int] = None,
    il_id: Optional[int] = None,
    limit: int = 300,
    admin: Dict[str, Any] = Depends(get_admin_user),
) -> Dict[str, Any]:
    return _raise_if_error(dispatch_service.list_admin_requests(bucket=bucket, region_id=region_id, il_id=il_id, limit=limit))


@router.get("/admin/requests/{report_id}")
async def admin_request_detail(
    report_id: str,
    admin: Dict[str, Any] = Depends(get_admin_user),
) -> Dict[str, Any]:
    return _raise_if_error(dispatch_service.get_admin_request(report_id))


@router.get("/admin/requests/{report_id}/candidates")
async def admin_request_candidates(
    report_id: str,
    admin: Dict[str, Any] = Depends(get_admin_user),
) -> Dict[str, Any]:
    return _raise_if_error(dispatch_service.list_candidates(report_id))


@router.post("/admin/requests/{report_id}/assign")
async def admin_assign_request(
    report_id: str,
    request: AssignRequest,
    admin: Dict[str, Any] = Depends(get_admin_user),
) -> Dict[str, Any]:
    return _raise_if_error(dispatch_service.assign_request(report_id, request.personnel_id, admin, request.note))


@router.post("/admin/requests/{report_id}/cancel")
async def admin_cancel_request(
    report_id: str,
    payload: CancelRequestPayload,
    admin: Dict[str, Any] = Depends(get_admin_user),
) -> Dict[str, Any]:
    """Talebi iptal eder; refund=True ise odeme PayTR uzerinden musteriye iade edilir."""
    return _raise_if_error(refund_service.cancel_expertiz_request(report_id, admin, payload.reason, payload.refund))


@router.post("/admin/requests/{report_id}/not-found-refund")
async def admin_not_found_refund(
    report_id: str,
    payload: NotFoundRefundPayload,
    admin: Dict[str, Any] = Depends(get_admin_user),
) -> Dict[str, Any]:
    """Araç adreste bulunamadı: yalnız kurumsal paket ücreti iade edilir (sözleşme 2026-11-09 bölüm 4)."""
    return _raise_if_error(await run_in_threadpool(refund_service.not_found_refund, report_id, admin, payload.reason))


@router.get("/admin/dashboard")
async def admin_dashboard(admin: Dict[str, Any] = Depends(get_admin_user)) -> Dict[str, Any]:
    """Flutter admin ana ekrani: sayaclar, durum dagilimi, son islemler, trendler."""
    from yerimebak_ai_v5.services import admin_dashboard_service

    return admin_dashboard_service.get_dashboard()


@router.get("/admin/finance/invoices.csv")
async def admin_invoice_export(
    start: Optional[str] = None,
    end: Optional[str] = None,
    admin: Dict[str, Any] = Depends(get_admin_user),
) -> Response:
    """Muhasebe / e-Arsiv icin tahsilat dokumu (CSV). start/end: YYYY-AA-GG."""
    try:
        rows = invoice_export.collect_rows(start, end)
    except ValueError:
        raise HTTPException(status_code=400, detail="Tarih formatı YYYY-AA-GG olmalı")
    filename = f"yerimebak_tahsilatlar_{start or 'bu-ay'}_{end or 'bugun'}.csv"
    return Response(
        content=invoice_export.to_csv(rows),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/admin/requests/{report_id}/unassign")
async def admin_unassign_request(
    report_id: str,
    request: Optional[UnassignRequest] = None,
    admin: Dict[str, Any] = Depends(get_admin_user),
) -> Dict[str, Any]:
    return _raise_if_error(dispatch_service.unassign_request(report_id, admin, request.reason if request else None))


# ---------------------------------------------------------------------------
# Personel: bana atanan gorevler
# ---------------------------------------------------------------------------

@router.get("/personnel/tasks")
async def personnel_tasks(user: Dict[str, Any] = Depends(get_personnel_user)) -> Dict[str, Any]:
    from yerimebak_ai_v5.services import control_center
    sonuc = control_center.personel_gorunumu(dispatch_service.list_personnel_tasks(user))
    # Personel yalnız kontrol merkezine bağlanır (9 Kasım 2026)
    sonuc["kontrol_merkezi"] = control_center.ayarlar()
    return sonuc


@router.post("/personnel/tasks/{report_id}/accept")
async def personnel_accept_task(report_id: str, user: Dict[str, Any] = Depends(get_personnel_user)) -> Dict[str, Any]:
    return _saha(_raise_if_error(dispatch_service.update_task_progress(report_id, user, "accept")))


@router.post("/personnel/tasks/{report_id}/start")
async def personnel_start_task(report_id: str, user: Dict[str, Any] = Depends(get_personnel_user)) -> Dict[str, Any]:
    return _saha(_raise_if_error(dispatch_service.update_task_progress(report_id, user, "start")))


@router.post("/personnel/tasks/{report_id}/depart")
async def personnel_depart_task(report_id: str, user: Dict[str, Any] = Depends(get_personnel_user)) -> Dict[str, Any]:
    """Harekete gecti: musteri ve admine anlik bildirim."""
    return _saha(_raise_if_error(dispatch_service.update_task_progress(report_id, user, "depart")))


@router.post("/personnel/tasks/{report_id}/arrive")
async def personnel_arrive_task(report_id: str, user: Dict[str, Any] = Depends(get_personnel_user)) -> Dict[str, Any]:
    """Arac basinda."""
    return _saha(_raise_if_error(dispatch_service.update_task_progress(report_id, user, "arrive")))


@router.post("/personnel/tasks/{report_id}/not-found")
async def personnel_vehicle_not_found(
    report_id: str, payload: NotFoundNote, user: Dict[str, Any] = Depends(get_personnel_user)
) -> Dict[str, Any]:
    """Araç randevu adresinde yok: görev kapanır, yönetim paket ücreti iadesine karar verir."""
    return _raise_if_error(await run_in_threadpool(dispatch_service.report_vehicle_not_found, report_id, user, payload.note))


class ControlNote(BaseModel):
    note: str = ""


class ContactLogPayload(BaseModel):
    hedef: str
    sonuc: str
    note: Optional[str] = None


class ControlCenterSettings(BaseModel):
    telefon: str
    calisma_saatleri: Optional[str] = None


@router.post("/personnel/tasks/{report_id}/control-note")
async def personnel_control_note(
    report_id: str, payload: ControlNote, user: Dict[str, Any] = Depends(get_personnel_user)
) -> Dict[str, Any]:
    """Saha personeli kontrol merkezine not bırakır; yöneticilere bildirim gider."""
    from yerimebak_ai_v5.services import control_center
    return _raise_if_error(await run_in_threadpool(control_center.personel_notu, report_id, user, payload.note))


@router.get("/control-center")
async def control_center_info(user: Dict[str, Any] = Depends(get_authenticated_user)) -> Dict[str, Any]:
    """Kontrol merkezi telefonu ve çalışma saatleri (personel ve müşteri panelleri)."""
    from yerimebak_ai_v5.services import control_center
    return await run_in_threadpool(control_center.ayarlar)


@router.put("/admin/control-center")
async def control_center_update(
    payload: ControlCenterSettings, admin: Dict[str, Any] = Depends(get_admin_user)
) -> Dict[str, Any]:
    from yerimebak_ai_v5.services import control_center
    return _raise_if_error(await run_in_threadpool(control_center.ayarlari_guncelle, payload.model_dump(), admin))


@router.get("/admin/control-center/tasks")
async def control_center_tasks(admin: Dict[str, Any] = Depends(get_admin_user)) -> Dict[str, Any]:
    """Kontrol merkezi ekranı: açık görevler randevu saatine göre, numaralar ve son iletişim."""
    from yerimebak_ai_v5.services import control_center
    return await run_in_threadpool(control_center.gunun_gorevleri)


@router.get("/admin/requests/{report_id}/contact-log")
async def control_center_log(report_id: str, admin: Dict[str, Any] = Depends(get_admin_user)) -> Dict[str, Any]:
    from yerimebak_ai_v5.services import control_center
    return await run_in_threadpool(control_center.kayitlar, report_id)


@router.post("/admin/requests/{report_id}/contact-log")
async def control_center_log_add(
    report_id: str, payload: ContactLogPayload, admin: Dict[str, Any] = Depends(get_admin_user)
) -> Dict[str, Any]:
    """Kontrol merkezinin yaptığı arama: hedef musteri/satici/personel, sonuç ulasildi/ulasilamadi/…"""
    from yerimebak_ai_v5.services import control_center
    return _raise_if_error(await run_in_threadpool(control_center.yonetim_kaydi, report_id, admin, payload.model_dump()))


@router.post("/personnel/tasks/{report_id}/corporate")
async def personnel_corporate_task(report_id: str, user: Dict[str, Any] = Depends(get_personnel_user)) -> Dict[str, Any]:
    """Kurumsal ekspertiz noktasinda."""
    return _saha(_raise_if_error(dispatch_service.update_task_progress(report_id, user, "corporate")))


@router.get("/personnel/me")
async def personnel_me(user: Dict[str, Any] = Depends(get_personnel_user)) -> Dict[str, Any]:
    return _raise_if_error(personnel_service.get_me(user))


@router.put("/personnel/me/duty")
async def personnel_set_duty(request: DutyRequest, user: Dict[str, Any] = Depends(get_personnel_user)) -> Dict[str, Any]:
    """Personel gorev icin aktif/pasif olur; pasif personele yeni gorev atanmaz."""
    return _raise_if_error(personnel_service.set_duty(str(user.get("id")), request.on_duty, user))


@router.put("/admin/personnel/{personnel_id}/duty")
async def admin_set_personnel_duty(
    personnel_id: str,
    request: DutyRequest,
    admin: Dict[str, Any] = Depends(get_admin_user),
) -> Dict[str, Any]:
    return _raise_if_error(personnel_service.set_duty(personnel_id, request.on_duty, admin, by_admin=True))


# ---------------------------------------------------------------------------
# Bildirimler (musteri / personel / admin)
# ---------------------------------------------------------------------------

@router.get("/notifications")
async def my_notifications(
    limit: int = 30,
    unread_only: bool = False,
    user: Dict[str, Any] = Depends(get_authenticated_user),
) -> Dict[str, Any]:
    return notification_service.list_notifications(user, limit=limit, unread_only=unread_only)


@router.post("/notifications/read")
async def read_my_notifications(
    request: Optional[NotificationReadRequest] = None,
    user: Dict[str, Any] = Depends(get_authenticated_user),
) -> Dict[str, Any]:
    return notification_service.mark_read(user, request.ids if request else None)


@router.get("/admin/notifications")
async def admin_notifications(
    limit: int = 30,
    unread_only: bool = False,
    admin: Dict[str, Any] = Depends(get_admin_user),
) -> Dict[str, Any]:
    return notification_service.list_notifications(admin, limit=limit, unread_only=unread_only, admin=True)


@router.post("/admin/notifications/read")
async def admin_read_notifications(
    request: Optional[NotificationReadRequest] = None,
    admin: Dict[str, Any] = Depends(get_admin_user),
) -> Dict[str, Any]:
    return notification_service.mark_read(admin, request.ids if request else None, admin=True)



# ---------------------------------------------------------------------------
# Personel: saha raporu, fotograflar, kurumsal rapor, kaydet & gonder
# ---------------------------------------------------------------------------

@router.get("/personnel/tasks/{report_id}/report")
async def personnel_task_report(report_id: str, user: Dict[str, Any] = Depends(get_personnel_user)) -> Dict[str, Any]:
    return _saha(_raise_if_error(dispatch_service.get_task_report(report_id, user)))


@router.put("/personnel/tasks/{report_id}/draft")
async def personnel_save_draft(
    report_id: str,
    payload: TaskReportPayload,
    user: Dict[str, Any] = Depends(get_personnel_user),
) -> Dict[str, Any]:
    return _raise_if_error(dispatch_service.save_task_draft(report_id, user, payload.tam_rapor))


@router.post("/personnel/tasks/{report_id}/media")
async def personnel_upload_media(
    report_id: str,
    file: UploadFile = File(...),
    category: str = Form("inspection_photo"),
    section: Optional[str] = Form(None),
    item_key: Optional[str] = Form(None),
    item_label: Optional[str] = Form(None),
    note: Optional[str] = Form(None),
    user: Dict[str, Any] = Depends(get_personnel_user),
) -> Dict[str, Any]:
    # Sinirin bir byte fazlasini oku: buyuk dosyalar bellege tamamen alinmaz
    content = await file.read(media_service.MAX_UPLOAD_BYTES + 1)
    return _raise_if_error(
        dispatch_service.upload_task_media(
            report_id, user, content, file.filename, category, section, item_key, item_label, note
        )
    )


@router.delete("/personnel/tasks/{report_id}/media/{media_id}")
async def personnel_delete_media(
    report_id: str,
    media_id: str,
    user: Dict[str, Any] = Depends(get_personnel_user),
) -> Dict[str, Any]:
    return _raise_if_error(dispatch_service.delete_task_media(report_id, media_id, user))


class CorporateReportReadRequest(BaseModel):
    media_ids: Optional[list[str]] = None


@router.post("/personnel/tasks/{report_id}/corporate-report/read")
async def personnel_read_corporate_report(
    report_id: str,
    payload: Optional[CorporateReportReadRequest] = None,
    yenile: int = 0,
    user: Dict[str, Any] = Depends(get_personnel_user),
) -> Dict[str, Any]:
    result = await run_in_threadpool(
        dispatch_service.read_corporate_report,
        report_id,
        user,
        payload.media_ids if payload else None,
        bool(yenile),
    )
    return _raise_if_error(result)


@router.post("/personnel/tasks/{report_id}/submit")
async def personnel_submit_report(
    report_id: str,
    payload: TaskReportPayload,
    background_tasks: BackgroundTasks,
    user: Dict[str, Any] = Depends(get_personnel_user),
) -> Dict[str, Any]:
    result = _raise_if_error(dispatch_service.submit_task_report(report_id, user, payload.tam_rapor))
    # Merkezi AI analizi yanit dondukten sonra calisir; rapor bu arada
    # admin panelinde "Onay Bekleyen" sekmesinde gorunur.
    background_tasks.add_task(dispatch_service.run_central_ai, report_id)
    return _saha(result)


# ---------------------------------------------------------------------------
# Medya dosyasi (imzali URL ile)
# ---------------------------------------------------------------------------

@router.get("/media/{media_id}")
async def get_media_file(media_id: str, exp: int = 0, sig: str = "", orijinal: int = 0,
                         authorization: Optional[str] = Header(default=None)) -> Response:
    result = media_service.open_media(media_id, exp, sig)
    if "error" in result:
        raise HTTPException(status_code=int(result.get("http_status") or 404), detail=result["error"])
    if orijinal:
        user = await run_in_threadpool(get_authenticated_user, authorization=authorization)
        await run_in_threadpool(get_admin_user, user=user)
    elif result.get("inspection_photo"):
        from pathlib import Path
        from yerimebak_ai_v5.services import report_archive, stamp_service
        row = await run_in_threadpool(report_archive.report_for_media, result["report_id"])
        source = result.get("content")
        if source is None:
            source = await run_in_threadpool(Path(result["path"]).read_bytes)
        result["content"], result["content_type"] = await run_in_threadpool(
            stamp_service.stamp_photo, source, result["content_type"], *report_archive.seal_fields(row))
        result["original_name"] = Path(result["original_name"]).stem + ".jpg"
    elif result.get("corporate_report") and media_service.is_heic_content_type(result.get("content_type")):
        from pathlib import Path
        source = result.get("content")
        if source is None:
            source = await run_in_threadpool(Path(result["path"]).read_bytes)
        result["content"] = await run_in_threadpool(media_service.heic_to_jpeg, source)
        result["content_type"] = "image/jpeg"
        result["original_name"] = Path(result["original_name"]).stem + ".jpg"
    if "content" in result:
        filename = url_quote(result["original_name"])
        disposition = (
            f"inline; filename*=utf-8''{filename}" if filename != result["original_name"]
            else f'inline; filename="{result["original_name"]}"'
        )
        return Response(
            content=result["content"],
            media_type=result["content_type"],
            headers={"Content-Disposition": disposition, "Cache-Control": "private, max-age=3600"},
        )
    return FileResponse(
        result["path"],
        media_type=result["content_type"],
        filename=result["original_name"],
        content_disposition_type="inline",
        headers={"Cache-Control": "private, max-age=3600"},
    )


class ArchiveConfirmRequest(BaseModel):
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")


def _zip_response(result, report_id):
    result = _raise_if_error(result)
    file = result["file"]
    def chunks():
        try:
            while chunk := file.read(128*1024):
                yield chunk
        finally:
            file.close()
    return StreamingResponse(chunks(), media_type="application/zip", background=BackgroundTask(file.close),
                             headers={"Content-Disposition": f'attachment; filename="rapor-{url_quote(report_id, safe="")}.zip"',
                                      "X-Archive-Sha256": result["sha256"], "Cache-Control": "no-store"})


@router.get("/reports/{report_id}/package")
def customer_report_package(report_id: str, user: Dict[str, Any] = Depends(get_authenticated_user)):
    from yerimebak_ai_v5.services import report_archive
    return _zip_response(report_archive.package_for(report_id, user), report_id)


@router.get("/admin/reports/{report_id}/archive")
def admin_report_archive(report_id: str, user: Dict[str, Any] = Depends(get_admin_user)):
    from yerimebak_ai_v5.services import report_archive
    return _zip_response(report_archive.package_for(report_id, user, admin=True), report_id)


@router.post("/admin/reports/{report_id}/archive/confirm")
def admin_confirm_archive(report_id: str, payload: ArchiveConfirmRequest, user: Dict[str, Any] = Depends(get_admin_user)):
    from yerimebak_ai_v5.services import report_archive
    return _raise_if_error(report_archive.confirm_archive(report_id, user, payload.sha256))


@router.post("/reports/{report_id}/media-request")
def customer_request_archived_media(report_id: str, user: Dict[str, Any] = Depends(get_authenticated_user)):
    from yerimebak_ai_v5.services import report_archive
    return _raise_if_error(report_archive.request_media(report_id, user))


@router.get("/verify/{code}")
def verify_report(code: str, request: Request):
    from yerimebak_ai_v5.services import report_archive
    from yerimebak_ai_v5.core.client_ip import client_ip
    return _raise_if_error(report_archive.verify(code, client_ip(request.headers, request.client.host if request.client else None)))


@router.get("/verify/{code}/seal.png")
def verified_report_seal(code: str, request: Request):
    from yerimebak_ai_v5.services import report_archive, stamp_service
    from yerimebak_ai_v5.core.client_ip import client_ip
    result = _raise_if_error(report_archive.verify(code, client_ip(request.headers, request.client.host if request.client else None)))
    if not result["gecerli"]:
        raise HTTPException(status_code=404, detail="Rapor bulunamadı")
    kod = code.upper().strip()
    # YD-: ilan/beyana dayalı değerleme (uzman incelemesi değil) -> "DEĞERLEME" mührü
    baslik = "YERİMEBAK DEĞERLEME" if kod.startswith("YD-") else "YERİMEBAK EKSPERTİZ"
    return Response(stamp_service.seal_png(kod, result["rapor_no"], result["tarih"], baslik),
                    media_type="image/png", headers={"Cache-Control": "public, max-age=3600"})
