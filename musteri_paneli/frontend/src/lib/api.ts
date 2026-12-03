import { getToken, removeToken } from "@/lib/yetki";

// API ayri sunucudaysa (Vercel + api.yerimebak.com.tr) tarayici dogrudan oraya gider;
// boylece PayTR ve hiz siniri gercek istemci IP'sini gorur. Tanimsizsa ayni alan adi.
export const API_BASE = (process.env.NEXT_PUBLIC_API_BASE_URL || "/api/v1").replace(/\/$/, "");

export class ApiError extends Error {
  constructor(message: string, public status: number, public code?: string) {
    super(message);
  }
}

export function deleteAccount(password: string): Promise<{ success: boolean; message: string }> {
  return fetchAPI('/auth/delete-account', { method: 'POST', body: JSON.stringify({ password }) });
}

async function fetchAPI<T>(endpoint: string, options?: RequestInit, responseType: "json" | "blob" = "json", authenticated = true): Promise<T> {
  const token = authenticated ? getToken() : null;
  const res = await fetch(`${API_BASE}${endpoint}`, {
    headers: {
      ...((typeof FormData !== "undefined" && options?.body instanceof FormData) ? {} : { "Content-Type": "application/json" }),
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...options?.headers,
    },
    ...options,
  });

  // Oturum suresi dolmus / gecersiz: token silinir, kullanici girise yonlendirilir
  if (res.status === 401 && token && typeof window !== "undefined") {
    removeToken();
    window.dispatchEvent(new Event("yerimebak:auth"));
    if (!window.location.pathname.startsWith("/giris")) {
      window.location.href = `/giris?oturum=bitti&donus=${encodeURIComponent(window.location.pathname)}`;
    }
  }

  if (!res.ok) {
    const error = await res.json().catch(() => ({ detail: res.statusText }));
    const detail = error.detail;
    const message = typeof detail === "string" ? detail : detail?.message || `HTTP ${res.status}`;
    throw new ApiError(message, res.status, typeof detail === "object" ? detail?.code : undefined);
  }

  return responseType === "blob" ? res.blob() as Promise<T> : res.json();
}

export interface ExpertizPackage {
  id: string;
  name: string;
  price: number;
  features: string[];
}

export interface ExpertizFirm {
  id: string;
  name: string;
  packages: ExpertizPackage[];
}

export interface ExpertizPackagesResponse {
  service_fee_tl: number;
  vat_rate: number;
  firms: ExpertizFirm[];
}

export interface ExpertizCity {
  il: string;
  durum: "acik" | "test" | "kapali";
  talep_acabilir: boolean;
}

export interface ExpertizServiceArea {
  pilot: string;
  tester: boolean;
  cities: ExpertizCity[];
}

export interface ExpertizAppointment {
  tarih_saat?: string;
  adres?: string;
  satici_adi?: string;
  satici_telefon?: string;
}

export interface ExpertizRequestSummary {
  randevu?: ExpertizAppointment | null;
  durum_kodu?: string;
  id: string;
  report_id: string;
  status: string;
  payment_status?: string;
  plate?: string;
  city?: string;
  firm_name?: string;
  package_name?: string;
  total_tl: number;
  created_at?: string;
  updated_at?: string;
  vehicle?: Record<string, unknown>;
  district?: string;
  progress?: RequestProgress;
}

/** Talebin canli durumu: uzman atandi, harekete gecti, arac basinda, kurumsal ekspertizde... */
export interface ProgressStep {
  key: string;
  label: string;
  at?: string | null;
  done: boolean;
}

export interface RequestProgress {
  stage: string;
  label: string;
  next_label?: string | null;
  person_name?: string;
  steps: ProgressStep[];
}

export interface AppNotification {
  id: number;
  kind: string;
  title: string;
  body: string;
  report_id?: string | null;
  created_at: string;
  read: boolean;
}

export interface NotificationsResponse {
  success: boolean;
  unread: number;
  notifications: AppNotification[];
}

/** Ekspertiz fotografi veya kurumsal rapor dosyasi (sureli imzali baglanti) */
export interface ReportMedia {
  id: string;
  category: "inspection_photo" | "corporate_report" | string;
  section?: string | null;
  item_key?: string | null;
  item_label?: string | null;
  note?: string;
  content_type?: string;
  is_image?: boolean;
  original_name?: string | null;
  created_at?: string;
  url: string;
}

/** Saha raporundaki kontrol maddesi (Flutter rapor JSON'undaki kontrolListesi) */
export interface ReportChecklistItem {
  key: string;
  label: string;
  grup: string;
  durum?: string | null;
  durumEtiket?: string;
  eksiklik?: boolean;
  not?: string | null;
  mikron?: number | null;
}

export interface ReportVerification {
  tur?: "ekspertiz" | "degerleme";
  gecerli: boolean;
  rapor_no?: string;
  tarih?: string;
  marka?: string;
  model?: string;
  yil?: number | string;
  plaka_maskeli?: string;
  durum?: "yayinlandi" | "arsivlendi";
  seal_url?: string;
}

export function verifyExpertizReport(code: string, signal?: AbortSignal): Promise<ReportVerification> {
  return fetchAPI(`/expertiz/verify/${encodeURIComponent(code)}`, { signal, cache: "no-store" }, "json", false);
}

export function expertizSealUrl(code: string): string {
  return `${API_BASE}/expertiz/verify/${encodeURIComponent(code)}/seal.png`;
}

export function downloadExpertizPackage(id: string): Promise<Blob> {
  return fetchAPI(`/expertiz/reports/${encodeURIComponent(id)}/package`, undefined, "blob");
}

export function requestExpertizMedia(id: string): Promise<{ success: boolean }> {
  return fetchAPI(`/expertiz/reports/${encodeURIComponent(id)}/media-request`, { method: "POST" });
}

export interface ExpertizReportSummary {
  verification_code?: string;
  report_no?: string;
  seal_url?: string;
  archive?: { at: string; by: string; sha256: string; file_count: number; bytes: number } | null;
  media_retention?: { days: number; remaining_days: number; archive_eligible: boolean };
  id: string;
  status: string;
  plate?: string;
  firm_name?: string;
  published_at?: string;
  created_at?: string;
  vehicle?: Record<string, unknown>;
  summary?: {
    ai_analysis_ready?: boolean;
    /** Ekspertiz düzeltmeli AI değeri (piyasa değeri − bulguların değer kaybı) */
    market_value?: number | null;
    clean_market_value?: number | null;
    value_loss_pct?: number | null;
    fair_price_min?: number | null;
    fair_price_max?: number | null;
    overall_score?: number | null;
    recommendation?: string | null;
    ai_comment?: string | null;
    damage_amount?: number | null;
    total_tl?: number | null;
  };
  admin_note?: string | null;
  media?: ReportMedia[];
  photos?: ReportMedia[];
  corporate_reports?: ReportMedia[];
}

/** AI değerlemesinde tek bir değer kaybı kalemi (ör. "Sol Ön Kapı – Değişen") */
export interface ValuationLossItem {
  kategori: "kaporta" | "yapisal" | "dis" | "ic" | "mekanik" | "tramer" | "hasar_kaydi" | string;
  anahtar: string;
  baslik: string;
  durum: string;
  yuzde: number;
  hamYuzde: number;
  tutar: number;
  aciklama?: string;
}

export interface InspectionValuation {
  modelVersiyonu?: string;
  degerlemeYapildi: boolean;
  piyasaDegeri?: number | null;
  temizPiyasaDegeri?: number | null;
  piyasaYontemi?: string;
  piyasaDuzeltmeleri?: { baslik: string; yuzde: number; tutar: number; aciklama?: string }[];
  kalemler: ValuationLossItem[];
  toplamDegerKaybiYuzde: number;
  toplamDegerKaybiTutar?: number;
  aiDegeri?: number | null;
  adilFiyatAraligi?: { min: number; max: number };
  onerilenAlimFiyati?: number;
  ilanFiyati?: number | null;
  fiyatYorumu?: { karar: "AVANTAJLI" | "MAKUL" | "PAZARLIK" | "YUKSEK" | string; aciklama: string; farkYuzde: number; farkTutar: number };
  guvenSkoru?: number;
  eskiPiyasaVerisi?: boolean;
  hasarSeviyesi?: string;
  agirHasar?: boolean;
  boyaliParcaSayisi?: number;
  degisenParcaSayisi?: number;
  yapisalIslemSayisi?: number;
  ozet?: string;
}

export interface CustomerAiAnalysis {
  analizZamani?: string;
  skorlar?: {
    aracDurumuPuan: number;
    motorMekanikPuan: number;
    hasarPuan: number;
    genelPuan: number;
    puanDegerlendirmesi?: string;
    detayliPuanlar?: Record<string, number>;
  };
  raporOzeti?: {
    genelSonuc?: string;
    anahtarBulgular?: string[];
    ozetAciklama?: string;
    onayRedOnerisi?: string;
    tahminiDeger?: number;
    degerKaybiYuzde?: number;
  };
  oneriler?: { kategori: string; baslik: string; aciklama: string; onerilenEylem?: string | null; oncelik: number }[];
  kritikSorunlar?: string[];
  ekspertizDegerleme?: InspectionValuation;
  piyasaReferansi?: {
    bulundu: boolean;
    emsalSayisi: number;
    hasarsizEmsalSayisi: number;
    medyan: number;
    min: number;
    max: number;
    guncelGun?: number;
    kaynak?: string;
    emsaller: { price?: number; km?: number; year?: number; title?: string; condition?: string; site?: string; url?: string }[];
  };
  likidite?: { liquidity_score?: number; estimated_days_to_sell?: number };
}

export interface ExpertizRequestsResponse {
  success: boolean;
  requests: ExpertizRequestSummary[];
}

export interface ExpertizReportsResponse {
  success: boolean;
  reports: ExpertizReportSummary[];
}

export interface ExpertizReportDetailResponse {
  success: boolean;
  report: ExpertizReportSummary & {
    ai?: CustomerAiAnalysis | null;
    report?: Record<string, unknown> | null;
  };
}

export interface CreditBalanceResponse {
  user_id: number;
  email: string;
  credits: number;
  role: string;
}

export interface AnalysisHistoryItem {
  report_no?: string | null;
  id: string;
  user_id?: number;
  vehicle_json?: Record<string, unknown> | string | null;
  valuation_json?: Record<string, unknown> | string | null;
  created_at?: string;
}

export interface AnalysisHistoryResponse {
  history: AnalysisHistoryItem[];
  total: number;
}

export interface CustomerProfile {
  id: number;
  email: string;
  full_name?: string | null;
  phone?: string | null;
  credits: number;
  role: string;
  company_name?: string | null;
  city?: string | null;
  tax_number?: string | null;
  tax_office?: string | null;
  invoice_address?: string | null;
  email_verified?: boolean;
}

export interface CustomerProfileResponse {
  success: boolean;
  profile: CustomerProfile;
}

export interface VehicleInput {
  brand?: string;
  model?: string;
  package?: string;
  /** Ilanda saticinin beyani; bos = ilanda yazmiyor */
  declared_painted?: number;
  declared_changed?: number;
  declared_tramer?: number;
  year?: number;
  km?: number;
  price?: number;
  fuel?: string;
  transmission?: string;
}

export interface CreateExpertizRequestPayload {
  appointment_at: string;
  address: string;
  seller_name?: string;
  seller_phone: string;
  not_found_accepted: boolean;
  contract_accepted: boolean;
  firm_id: string;
  package_id: string;
  listing_id?: number;
  listing_url?: string;
  plate?: string;
  city?: string;
  district?: string;
  note?: string;
  valuation_report_no?: string;
  vehicle?: VehicleInput;
}

export interface ExpertizTotals {
  service_fee_tl: number;
  package_price_tl: number;
  vat_tl: number;
  valuation_discount_tl?: number;
  total_tl: number;
}

/** Odeme baslatma cevabi: PayTR iframe adresi veya (gelistirmede) simulasyon */
export interface CheckoutStart {
  success: boolean;
  order_id: string;
  kind: "credits" | "expertiz";
  amount_tl: number;
  provider: "paytr" | "simulation";
  iframe_url: string | null;
  request_id?: string;
  credits?: number;
  totals?: ExpertizTotals;
}

export interface CheckoutStatus {
  success: boolean;
  order_id: string;
  kind: "credits" | "expertiz";
  status: "pending" | "paid" | "failed";
  amount_tl: number;
  credits?: number;
  credit_balance?: number | null;
  request_id?: string;
  firm_name?: string;
  package_name?: string;
  failed_reason?: string | null;
}

export interface CreditPackage {
  credits: number;
  price: number;
  name: string;
  popular?: boolean;
}

export type PartStatus = "orijinal" | "lokal_boyali" | "boyali" | "degisen";

export interface ValuationPartsResponse {
  parts: { key: string; label: string }[];
  statuses: { key: PartStatus; label: string }[];
  cost_credits: number;
}

export interface PrefillField {
  deger: string | number;
  kaynak: "ilan_sayfasi" | "ilan_metni" | "link_kelimeleri" | "ekspertiz_raporu";
  dogrulandi: boolean;
}

export interface ValuationPrefill {
  fields?: Record<string, PrefillField>;
  verified_count?: number;
  success: boolean;
  found: boolean;
  listing_id?: number;
  /** Kisa link (shbd.io) cozulduyse asil ilan adresi */
  url?: string;
  source?: "arabam" | "sahibinden" | null;
  vehicle: VehicleInput & { title?: string; image_url?: string; location?: string; package?: string; tramer_amount?: number; painted_count?: number; changed_count?: number; hp?: number };
  parts: Record<string, PartStatus>;
  message: string;
  /** Sahibinden: link okunamaz, musteri ilan metnini yapistirmali */
  paste_text?: boolean;
}

export interface ValuationRequestPayload {
  kaynak_turu?: "ekspertiz_raporu" | "ilan" | "musteri";
  bulgular?: InspectionFinding[];
  ekspertiz_firma_adi?: string;
  ekspertiz_rapor_tarihi?: string;
  request_id?: string;
  listing_url?: string;
  brand?: string;
  model?: string;
  package?: string;
  year?: number;
  km?: number;
  listed_price?: number;
  fuel?: string;
  transmission?: string;
  parts?: Record<string, PartStatus>;
  tramer_amount?: number;
  tramer_count?: number;
  /** Kasa geçiş yılında müşterinin seçimi */
  kasa?: "yeni" | "eski";
  /** Motor gücü (hp) */
  hp?: number;
}

export interface InspectionFinding {
  kategori: "motor" | "sanziman" | "kaporta" | "alt_takim" | "elektronik" | "diger";
  metin: string;
  ciddiyet: "ciddi" | "pazarlik" | "bilgi";
}

export interface InspectionPhotoResult {
  success: boolean;
  found: boolean;
  parts: Record<string, PartStatus>;
  tramer_amount: number | null;
  tramer_count: number | null;
  bulgular: InspectionFinding[];
  firma_adi: string | null;
  rapor_tarihi: string | null;
  okunamayan_alanlar: string[];
  message: string;
  scope?: { model: string; cost_usd: number | null };
}

export function uploadInspectionPhoto(files: File[]): Promise<InspectionPhotoResult> {
  const data = new FormData();
  files.forEach((file) => data.append("files", file));
  return fetchAPI("/valuation/inspection-photo", { method: "POST", body: data });
}

export interface KasaSecenegi { kod: "yeni" | "eski"; kasa?: string | null; baslangic?: number | null; bitis?: number | null }
export interface KasaBilgisi { gecisYili: boolean; kasa?: string | null; secenekler: KasaSecenegi[] }

export interface GecisYiliHavuzu { kasa?: string | null; baslangic?: number | null; bitis?: number | null; ortaFiyat?: number | null; emsal?: number | null }
export interface GecisYili {
  yil?: number | null;
  secilen: "yeni" | "eski";
  neden: "musteri" | "ilan_fiyati" | "tek_havuz" | "bulunamadi";
  yeni: GecisYiliHavuzu;
  eski: GecisYiliHavuzu;
}

export interface ValuationHorizon {
  ay: number;
  tahminiDeger: number;
  getiriTl: number;
  getiriYuzde: number | null;
  /** Araç enflasyonuyla değer artışı ve değerinin altında alımdan gelen kısım (09.11.2026; eski raporlarda yok). */
  enflasyonKazanciTl?: number;
  alimKazanciTl?: number;
  enflasyonYuzde?: number;
}

export interface PazarlikPlani {
  durum?: string;
  acilisTeklifi: number;
  hedefFiyat: number;
  sonTeklif?: number;
  ustSinir: number;
  potansiyelKazanc: number;
  beklenenKazanc?: { min: number; max: number };
  adimlar: string[];
  gerekceler: string[];
  kanitIlanlar: { site?: string | null; url?: string | null; fiyat?: number | null; km?: number | null; yil?: number | null; paket?: string | null; vites?: string | null }[];
  saticiMesaji: string;
  uyari?: string | null;
}

export type SorunKategorisi = "motor" | "sanziman" | "kaporta" | "alt_takim" | "elektronik" | "diger" | "mekanik_motor" | "trim_kasa";
export type SorunOnemi = "yuksek" | "orta" | "dusuk";

export interface UzmanDegerlendirmesi {
  etiket: "normal" | "kontrol" | "onemli";
  metin: string;
}

export interface ModelRiski {
  kanitSeviyesi?: string;
  tipikKm?: { min: number; max: number } | null;
  kilometreUyarisi?: string;
  maliyetKaynagi?: { url: string; tarih?: string | null; onarim?: string };
  kmKaynagi?: { url: string; tarih?: string | null };
  baslik: string;
  aciklama?: string;
  etkiledigi?: string;
  belirtiler: string[];
  kontrol: string;
  tahminiMaliyet?: { min: number; max: number } | null;
  kaynaklar: string[];
  guven: "yuksek" | "orta" | "dusuk" | string;
  kategori?: SorunKategorisi;
  onem?: SorunOnemi;
  uzmanDegerlendirmesi?: UzmanDegerlendirmesi | null;
}

export interface KullaniciSikayeti {
  baslik: string;
  aciklama: string;
  kaynakSayisi: number;
  kaynaklar: string[];
  kategori?: SorunKategorisi;
  onem?: SorunOnemi;
  uzmanDegerlendirmesi?: UzmanDegerlendirmesi | null;
}

export interface SahipOlmaMaliyeti {
  mtv?: { min: number; max: number; yasGrubu?: string; not?: string; kaynak?: string; kaynakUrl?: string; gecerlilikTarihi?: string } | null;
  yakit?: { min: number; max: number; tuketim?: number; birim?: string; birimFiyat?: number; fiyatBirim?: string; yillikKm?: number; fiyatTarihi?: string | null; fiyatNotu?: string; kaynakUrl?: string } | null;
  toplam?: { min: number; max: number; etiket?: string; eksikKalemVar?: boolean } | null;
  mtvTarih?: string | null;
  yakitTarih?: string | null;
}

export interface ValuationResult {
  ekspertizRaporu?: { firmaAdi: string | null; raporTarihi: string | null; aciklama: string; bulgular: InspectionFinding[] };
  tekrar?: boolean;
  rapor?: {
    id: string; report_no: string; verification_code: string; verification_url: string;
    created_at: string; engine_version: string;
  };
  success: boolean;
  arac: {
    marka: string; model: string; paket?: string | null; yil: number; km: number; yakit?: string | null; vites?: string | null;
    ilanFiyati: number; ilanLinki?: string | null;
    /** Musteri beyani (ekspertiz on doldurmasi); eski raporlarda yok */
    beyanEdilenParcalar?: Record<string, string> | null; tramerTutari?: number | null;
  };
  piyasa: {
    ortalama: number; medyan: number; min: number; max: number; emsalSayisi: number;
    hasarsizEmsalSayisi?: number; guvenSkoru: number; guncelGun?: number;
    kaynak: "web_listings" | "listings";
    kaynaklar: { site?: string | null; url?: string | null; fiyat?: number | null; duzeltilmisFiyat?: number | null; km?: number | null; yil?: number | null; paket?: string | null; vites?: string | null }[];
    /** İlan fiyatlarının bu araca (yıl/km) göre düzeltilmesi; eski raporlarda yok */
    /** Admin'in piyasa takibinden kullanılan ilan sayısı */
    takipIlanSayisi?: number;
    /** Kasa geçiş yılı: iki kasanın bu araca göre orta fiyatı; eski raporlarda yok */
    gecisYili?: GecisYili | null;
    duzeltme?: { aracYili?: number; aracKm?: number; yillikOran?: number | null; yilAraligi?: [number, number] | null;
                 kasa?: string | null; ayniYilSayisi?: number | null } | null;
    uyarilar: string[];
  };
  degerleme: {
    temizPiyasaDegeri: number;
    piyasaDegeri?: number;
    toplamDegerKaybiYuzde: number;
    toplamDegerKaybiTutar: number;
    kalemler: ValuationLossItem[];
    aiDegeri: number;
    adilFiyatAraligi: { min: number; max: number };
    tavsiyeFiyat: number;
    hasarSeviyesi?: string;
    agirHasar?: boolean;
    ozet?: string;
  };
  karar: {
    sonuc: "AL" | "PAZARLIK YAP" | "ALMA" | "EK DOĞRULAMA GEREKLİ";
    aciklama: string;
    guvenSeviyesi?: "yuksek" | "orta" | "dusuk";
    /** Dusuk guvende kesin karar verilmez; hesaplanan egilim bilgi olarak gelir */
    hesaplananEgilim?: string | null;
    ilanFarkiYuzde?: number;
    ilanFarkiTutar?: number;
  };
  ozet?: {
    piyasaKonumu: { durum: "altinda" | "uyumlu" | "ustunde"; metin: string };
    kararOzeti?: string;
    adilFiyat: { min?: number; max?: number };
    riskler: string[];
    pazarlikGerekceleri: string[];
    simdiNeYapmali: string;
  };
  bilgiKaynaklari?: { alan: string; kaynak: string; aciklama: string }[];
  /** Akilli alici bolumleri (tek rapor); eski raporlarda yok */
  pazarlikPlani?: PazarlikPlani;
  modelRiskleri?: { riskler: ModelRiski[]; bulunamadi: boolean; mesaj?: string | null; gorunumSurumu?: number };
  kullaniciSikayetleri?: KullaniciSikayeti[];
  bakim?: { baslik: string; aciklama: string; kontrol?: string }[];
  ilkBakis?: string[];
  sahipOlmaMaliyeti?: SahipOlmaMaliyeti | null;
  raporIndirimi?: { aktif: boolean; tutarTl: number } | null;
  saticiSorulari?: string[];
  getiri: null | {
    aylikEnflasyonYuzde: number;
    altiAylikEnflasyonYuzde?: number;
    yillikEnflasyonYuzde: number;
    kaynak?: string;
    gecerlilikTarihi?: string;
    alisFiyati: number;
    altiAy: ValuationHorizon;
    birYil: ValuationHorizon;
    aciklama: string;
  };
  kredi: { dusulen: number; kalan: number };
}

export function getExpertizPackages(options?: RequestInit): Promise<ExpertizPackagesResponse> {
  return fetchAPI<ExpertizPackagesResponse>("/expertiz/packages", options);
}

export function getExpertizQuote(firmId: string, packageId: string, valuationReportNo?: string): Promise<{ success: boolean; totals: ExpertizTotals }> {
  const qs = `firm_id=${encodeURIComponent(firmId)}&package_id=${encodeURIComponent(packageId)}${valuationReportNo ? `&valuation_report_no=${encodeURIComponent(valuationReportNo)}` : ""}`;
  return fetchAPI(`/expertiz/quote?${qs}`);
}

export function getExpertizServiceArea(options?: RequestInit): Promise<ExpertizServiceArea> {
  return fetchAPI("/expertiz/service-area", options);
}

/** PayTR ödeme sürecini başlatır. */
export function createExpertizRequest(payload: CreateExpertizRequestPayload): Promise<CheckoutStart> {
  return fetchAPI("/expertiz/requests", { method: "POST", body: JSON.stringify(payload) });
}

/** Yalnız sunucunun izin verdiği test kullanıcıları içindir. */
export function createUnpaidExpertizRequest(payload: CreateExpertizRequestPayload): Promise<{ success: boolean; request_id: string; payment_status: string }> {
  return fetchAPI<{ success: boolean; request_id: string; payment_status: string }>("/expertiz/requests/unpaid", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function getMyExpertizRequests(): Promise<ExpertizRequestsResponse> {
  return fetchAPI<ExpertizRequestsResponse>("/expertiz/requests");
}

export function getMyNotifications(limit = 30): Promise<NotificationsResponse> {
  return fetchAPI<NotificationsResponse>(`/expertiz/notifications?limit=${limit}`);
}

export function markNotificationsRead(ids?: number[]): Promise<{ success: boolean; updated: number }> {
  return fetchAPI("/expertiz/notifications/read", { method: "POST", body: JSON.stringify(ids ? { ids } : {}) });
}

export function getMyExpertizReports(): Promise<ExpertizReportsResponse> {
  return fetchAPI<ExpertizReportsResponse>("/expertiz/reports");
}

export function getMyExpertizReport(id: string): Promise<ExpertizReportDetailResponse> {
  return fetchAPI<ExpertizReportDetailResponse>(`/expertiz/reports/${encodeURIComponent(id)}`);
}

export function getCreditBalance(): Promise<CreditBalanceResponse> {
  return fetchAPI<CreditBalanceResponse>("/credits/balance");
}

export function getAnalysisHistory(): Promise<AnalysisHistoryResponse> {
  return fetchAPI<AnalysisHistoryResponse>("/credits/history");
}

export function getProfile(): Promise<CustomerProfileResponse> {
  return fetchAPI<CustomerProfileResponse>("/auth/profile");
}

export function updateProfile(payload: Partial<CustomerProfile>): Promise<CustomerProfileResponse> {
  return fetchAPI<CustomerProfileResponse>("/auth/profile", {
    method: "PUT",
    body: JSON.stringify(payload),
  });
}

// ---------------------------------------------------------------------------
// Odeme (PayTR) ve kredi paketleri
// ---------------------------------------------------------------------------

/** sales_open=false: PayTR henüz açık değil, site "Yakında" gösterir (mevcut krediler harcanır). */
export function getCreditPackages(): Promise<{ packages: Record<string, CreditPackage>; analysis_cost: number; sales_open?: boolean }> {
  return fetchAPI("/payments/packages");
}

export function startCreditCheckout(packageKey: string, contractAccepted: boolean): Promise<CheckoutStart> {
  return fetchAPI<CheckoutStart>("/payments/checkout/credits", {
    method: "POST",
    body: JSON.stringify({ package_key: packageKey, contract_accepted: contractAccepted }),
  });
}

// --- Hesap: sifre sifirlama, e-posta dogrulama ---------------------------

export function requestPasswordReset(email: string): Promise<{ success: boolean; message: string }> {
  return fetchAPI("/auth/forgot-password", { method: "POST", body: JSON.stringify({ email }) });
}

export function resetPassword(token: string, newPassword: string): Promise<{ success: boolean }> {
  return fetchAPI("/auth/reset-password", { method: "POST", body: JSON.stringify({ token, new_password: newPassword }) });
}

export function verifyEmail(token: string): Promise<{ success: boolean; credits_granted: number }> {
  return fetchAPI("/auth/verify-email", { method: "POST", body: JSON.stringify({ token }) });
}

export function resendVerification(): Promise<{ success: boolean; already_verified?: boolean }> {
  return fetchAPI("/auth/resend-verification", { method: "POST", body: JSON.stringify({}) });
}

export function getCheckoutStatus(orderId: string): Promise<CheckoutStatus> {
  return fetchAPI<CheckoutStatus>(`/payments/checkout/${encodeURIComponent(orderId)}`);
}

/** Sadece sunucuda PAYMENT_SIMULATION=true iken calisir (gelistirme). */
export function simulateCheckout(orderId: string, success: boolean): Promise<CheckoutStatus> {
  return fetchAPI<CheckoutStatus>(`/payments/checkout/${encodeURIComponent(orderId)}/simulate`, {
    method: "POST",
    body: JSON.stringify({ success }),
  });
}

// ---------------------------------------------------------------------------
// Arac degerleme (kredi ile)
// ---------------------------------------------------------------------------

export function getValuationParts(): Promise<ValuationPartsResponse> {
  return fetchAPI<ValuationPartsResponse>("/valuation/parts");
}

export function prefillValuation(url: string): Promise<ValuationPrefill> {
  return fetchAPI<ValuationPrefill>(`/valuation/prefill?url=${encodeURIComponent(url)}`);
}

/** Telefondaki müşteri: ilan ekran görüntüsünden bilgi (Sahibinden metni telefonda kopyalanamıyor). */
export function prefillValuationScreenshot(files: File[]): Promise<ValuationPrefill & { metin?: string }> {
  const data = new FormData();
  files.forEach((file) => data.append("files", file));
  return fetchAPI("/valuation/prefill-screenshot", { method: "POST", body: data });
}

export function prefillValuationText(text: string): Promise<ValuationPrefill> {
  return fetchAPI<ValuationPrefill>("/valuation/prefill-text", { method: "POST", body: JSON.stringify({ text }) });
}

export function getKasaBilgisi(brand: string, model: string, year: number): Promise<KasaBilgisi> {
  const q = new URLSearchParams({ brand, model, year: String(year) });
  return fetchAPI<KasaBilgisi>(`/valuation/generation?${q.toString()}`);
}

export function analyzeValuation(payload: ValuationRequestPayload): Promise<ValuationResult> {
  return fetchAPI<ValuationResult>("/valuation/analyze", { method: "POST", body: JSON.stringify(payload) });
}

/** Rapor ücreti indirimi (yerinde ekspertizle birlikte aktif): sonuç ekranındaki avantaj kutusu için. */
export function getValuationDiscountStatus(): Promise<{ aktif: boolean; tutarTl: number }> {
  return fetchAPI<{ aktif: boolean; tutarTl: number }>("/valuation/discount-status", { cache: "no-store" });
}

export interface ValuationReportSummary {
  id: string;
  created_at: string;
  arac: { marka?: string; model?: string; yil?: number };
  karar?: string;
  kredi: number;
  report_no?: string;
  verification_code?: string;
  ozet_kayit: boolean;
}

export function getValuationReports(limit = 20, offset = 0, signal?: AbortSignal): Promise<{ reports: ValuationReportSummary[]; total: number }> {
  return fetchAPI(`/valuation/reports?limit=${limit}&offset=${offset}`, { signal, cache: "no-store" });
}

export function getValuationReport(id: string, signal?: AbortSignal): Promise<ValuationResult | ValuationReportSummary> {
  return fetchAPI(`/valuation/reports/${encodeURIComponent(id)}`, { signal, cache: "no-store" });
}

/** Müşteri raporunu listesinden siler (kayıt ve doğrulama kodu sunucuda korunur). */
export function deleteValuationReport(id: string): Promise<{ success: boolean }> {
  return fetchAPI(`/valuation/reports/${encodeURIComponent(id)}`, { method: "DELETE", cache: "no-store" });
}

export function downloadValuationPdf(id: string): Promise<Blob> {
  return fetchAPI(`/valuation/reports/${encodeURIComponent(id)}/pdf`, { cache: "no-store" }, "blob");
}


export interface CreditMovement {
  id: number;
  tarih: string | null;
  tur: "yukleme" | "kullanim" | "iade" | "sifirlama" | "duzeltme";
  miktar: number;
  aciklama: string;
  kaynak: "google_play" | "paytr" | "admin" | "analiz" | "hesap_silme";
}

export interface CreditMovementsResponse {
  movements: CreditMovement[];
  total: number;
  balance: number;
}

export function getCreditMovements(limit = 20, offset = 0): Promise<CreditMovementsResponse> {
  return fetchAPI<CreditMovementsResponse>(`/credits/movements?limit=${limit}&offset=${offset}`);
}
