"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { useParams } from "next/navigation";
import {
  getMyExpertizReport,
  downloadExpertizPackage,
  requestExpertizMedia,
  expertizSealUrl,
  type CustomerAiAnalysis,
  type ExpertizReportDetailResponse,
  type InspectionValuation,
  type ReportChecklistItem,
  type ReportMedia,
} from "@/lib/api";
import { useAuth } from "@/kancalar/yetkiKullan";
import Ikon from "@/bilesenler/Ikon";
import Marka from "@/bilesenler/Marka";

function formatPrice(value?: number | null): string {
  if (!value) return "-";
  return new Intl.NumberFormat("tr-TR").format(Math.round(value)) + " TL";
}

function formatKm(value?: unknown): string {
  if (value === undefined || value === null || String(value).trim() === "") return "-";
  const num = Number(value);
  if (!Number.isNaN(num) && Number.isFinite(num)) {
    return `${new Intl.NumberFormat("tr-TR").format(Math.round(num))} km`;
  }
  return String(value);
}

function formatPct(value?: number | null, signed = false): string {
  if (typeof value !== "number" || Number.isNaN(value)) return "-";
  const text = Math.abs(value).toLocaleString("tr-TR", {
    maximumFractionDigits: 1,
    minimumFractionDigits: 1,
  });
  const sign = value < 0 ? "−" : signed && value > 0 ? "+" : "";
  return `${sign}%${text}`;
}

function formatDate(value?: string): string {
  if (!value) return "-";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return new Intl.DateTimeFormat("tr-TR", {
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  }).format(date);
}

type LightboxState = {
  photos: ReportMedia[];
  index: number;
};

export default function MusteriRaporDetaySayfasi() {
  const { id } = useParams<{ id: string }>();
  const { user, loading } = useAuth();
  const [data, setData] = useState<ExpertizReportDetailResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [dataLoading, setDataLoading] = useState(true);
  const [action, setAction] = useState<"download" | "request" | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [requested, setRequested] = useState(false);
  const [lightbox, setLightbox] = useState<LightboxState | null>(null);
  const lastTriggerRef = useRef<HTMLElement | null>(null);

  const openLightbox = useCallback((photos: ReportMedia[], index: number, trigger?: HTMLElement | null) => {
    if (!photos.length) return;
    lastTriggerRef.current = trigger ?? (document.activeElement as HTMLElement | null);
    setLightbox({ photos, index: Math.max(0, Math.min(index, photos.length - 1)) });
  }, []);

  const closeLightbox = useCallback(() => {
    setLightbox(null);
    const trigger = lastTriggerRef.current;
    if (trigger && typeof trigger.focus === "function") {
      window.requestAnimationFrame(() => trigger.focus());
    }
  }, []);

  async function handleMediaAction(kind: "download" | "request") {
    if (action) return;
    setAction(kind);
    setActionError(null);
    try {
      if (kind === "request") {
        await requestExpertizMedia(id);
        setRequested(true);
      } else {
        const blob = await downloadExpertizPackage(id);
        const url = URL.createObjectURL(blob);
        const link = document.createElement("a");
        link.href = url;
        link.download = `yerimebak-rapor-${id.replace(/[^a-zA-Z0-9_-]/g, "")}.zip`;
        document.body.appendChild(link);
        link.click();
        link.remove();
        window.setTimeout(() => URL.revokeObjectURL(url), 60_000);
      }
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "İşlem tamamlanamadı. Lütfen tekrar deneyin.");
    } finally {
      setAction(null);
    }
  }

  useEffect(() => {
    if (!loading && !user) {
      window.location.href = "/giris";
    }
  }, [loading, user]);

  useEffect(() => {
    if (!user || !id) return;

    async function loadReport() {
      setDataLoading(true);
      setError(null);
      try {
        setData(await getMyExpertizReport(id));
      } catch (err) {
        setError(err instanceof Error ? err.message : "Rapor yüklenemedi");
      } finally {
        setDataLoading(false);
      }
    }

    loadReport();
  }, [id, user]);

  if (loading || dataLoading) {
    return <div className="yb-exp-page py-12 text-metin-ikincil">Rapor yükleniyor…</div>;
  }

  if (error || !data?.report) {
    return (
      <div className="yb-exp-page py-12">
        <Link href="/panel" className="yb-exp-back">
          <Ikon ad="ok" />
          Panele dön
        </Link>
        <div className="mt-6 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
          {error || "Rapor bulunamadı"}
        </div>
      </div>
    );
  }

  const report = data.report;
  const tamRapor = report.report as TamRapor;
  const adim1 = asRecord(tamRapor?.adim1);
  const kurumsal = asRecord(tamRapor?.adim5) as Record<string, string | undefined> | undefined;

  const marka = String(adim1?.marka ?? report.vehicle?.marka ?? "").trim();
  const model = String(adim1?.model ?? report.vehicle?.model ?? "").trim();
  const yil = adim1?.yil ?? report.vehicle?.yil;
  const km = adim1?.guncelKm ?? report.vehicle?.km;
  const yakit = adim1?.yakitTuru ?? report.vehicle?.yakit;
  const plaka = String(adim1?.plaka ?? report.plate ?? report.vehicle?.plaka ?? "").trim();

  const aracBaslik = [marka, model, yil ? String(yil) : ""].filter(Boolean).join(" ").trim() || plaka || "Ekspertiz Raporu";
  const firmaAdi = kurumsal?.kurumsalFirma || report.firm_name || "YerimeBak";
  const paketAdi = kurumsal?.kurumsalPaket;

  const disItems = checklist(tamRapor?.adim2);
  const icItems = checklist(tamRapor?.adim3);
  const boyaItems = checklist(tamRapor?.adim4);

  const disBulguSayisi = disItems.filter((i) => i.eksiklik).length;
  const icBulguSayisi = icItems.filter((i) => i.eksiklik).length;
  const boyaParcaSayisi = boyaItems.filter((i) => i.eksiklik).length;
  const aktifFotolar = report.archive ? [] : (report.photos ?? []);
  const fotoSayisi = report.archive ? (report.archive.file_count ?? 0) : aktifFotolar.length;

  const bolumler = [
    { baslik: "Dış ekspertiz", bolum: "dis", items: disItems },
    { baslik: "İç ekspertiz", bolum: "ic", items: icItems },
    { baslik: "Boya / kaporta", bolum: "boya_kaporta", items: boyaItems },
  ];

  const kurumsalDosyalar = report.archive ? [] : (report.corporate_reports ?? []);
  const kurumsalGorseller = kurumsalDosyalar
    .filter((m) => m.is_image || m.content_type?.startsWith("image/"))
    .map((m, idx) => ({
      ...m,
      item_label: `Sayfa ${idx + 1}`,
    }));
  const kurumsalPdfler = kurumsalDosyalar.filter((m) => !(m.is_image || m.content_type?.startsWith("image/")));

  return (
    <div className="yb-dashboard yb-exp-page">
      <Link href="/panel" className="yb-exp-back">
        <Ikon ad="ok" />
        Panele dön
      </Link>

      <header className="yb-band yb-exp-hero" aria-label="Ekspertiz raporu kapağı">
        <div className="yb-exp-hero-top">
          <Marka acik />
          <div className="flex flex-wrap items-center gap-2">
            <span className="yb-band-label">
              <Ikon ad="kalkan" />
              Yerinde ekspertiz raporu
            </span>
            <span className="yb-badge yb-badge-on-dark">
              {report.archive ? "Arşivlendi" : "Yayınlandı"}
            </span>
          </div>
        </div>

        <div className="yb-exp-hero-grid">
          <div className="min-w-0">
            <h1>{aracBaslik}</h1>
            <div className="yb-exp-hero-meta">
              {plaka && (
                <span className="yb-exp-meta-chip">
                  Plaka: <strong>{plaka}</strong>
                </span>
              )}
              {report.report_no && (
                <span className="yb-exp-meta-chip">
                  Rapor No: <strong>{report.report_no}</strong>
                </span>
              )}
              {report.published_at && (
                <span className="yb-exp-meta-chip">
                  Yayın tarihi: <strong>{formatDate(report.published_at)}</strong>
                </span>
              )}
              <span className="yb-exp-meta-chip">
                Ekspertiz: <strong>{firmaAdi}{paketAdi ? ` • ${paketAdi}` : ""}</strong>
              </span>
            </div>
          </div>

          {report.verification_code && (
            <div className="yb-exp-seal-box">
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img
                src={expertizSealUrl(report.verification_code)}
                width={88}
                height={88}
                alt="YerimeBak doğrulanmış rapor mührü"
              />
              <div className="yb-exp-seal-info">
                <span>Doğrulama kodu</span>
                <strong>{report.verification_code}</strong>
                <Link
                  href={`/dogrula/${encodeURIComponent(report.verification_code)}`}
                  className="yb-exp-seal-link"
                >
                  Raporu doğrula
                </Link>
              </div>
            </div>
          )}
        </div>
      </header>

      <dl className="yb-chips yb-exp-chips" aria-label="Araç özeti">
        <div>
          <Ikon ad="takvim" />
          <div>
            <dt>Model yılı</dt>
            <dd>{yil ? String(yil) : "-"}</dd>
          </div>
        </div>
        <div>
          <Ikon ad="yol" />
          <div>
            <dt>Kilometre</dt>
            <dd>{formatKm(km)}</dd>
          </div>
        </div>
        <div>
          <Ikon ad="yakit" />
          <div>
            <dt>Yakıt</dt>
            <dd>{yakit ? String(yakit) : "-"}</dd>
          </div>
        </div>
        <div>
          <Ikon ad="arac" />
          <div>
            <dt>Plaka</dt>
            <dd>{plaka || "-"}</dd>
          </div>
        </div>
      </dl>

      <OzetKarti
        ai={report.ai}
        summary={report.summary}
        disBulguSayisi={disBulguSayisi}
        icBulguSayisi={icBulguSayisi}
        boyaParcaSayisi={boyaParcaSayisi}
        fotoSayisi={fotoSayisi}
      />

      <div className="yb-exp-download-bar" role="region" aria-label="Rapor arşivi ve indirme">
        {report.archive ? (
          <>
            <div className="yb-exp-download-text">
              <strong>Fotoğraflar ve PDF dosyaları arşivlendi</strong>
              Rapor metni ve yapay zekâ değerlemeniz bu sayfada kalır. Arşivdeki fotoğraf ve kurumsal rapor dosyalarını talep edebilirsiniz.
              {requested && (
                <p role="status" className="mt-1 text-sm font-semibold text-birincil-koyu">
                  Arşiv talebiniz ekibimize ulaştı. Günde bir kez talep gönderebilirsiniz.
                </p>
              )}
              {actionError && <p role="alert" className="mt-1 text-sm text-red-700">{actionError}</p>}
            </div>
            <button
              type="button"
              disabled={!!action || requested}
              onClick={() => handleMediaAction("request")}
              className="yb-btn yb-btn-green"
            >
              {requested ? "Talebiniz iletildi" : action === "request" ? "İletiliyor…" : "Fotoğrafları talep et"}
            </button>
          </>
        ) : (
          <>
            <div className="yb-exp-download-text">
              <strong>Rapor paketi indirilebilir</strong>
              Fotoğraf ve PDF dosyaları yayından sonra {report.media_retention?.days ?? 7} gün panelde saklanır. Kendi kopyanızı indirin.
              {report.media_retention &&
                (report.media_retention.remaining_days > 0
                  ? ` Arşivlemeye ${report.media_retention.remaining_days} gün kaldı.`
                  : " Saklama süresi doldu; dosyalar arşivlenene kadar indirilebilir.")}
              {actionError && <p role="alert" className="mt-1 text-sm text-red-700">{actionError}</p>}
            </div>
            <button
              type="button"
              disabled={!!action}
              onClick={() => handleMediaAction("download")}
              className="yb-btn yb-btn-green"
            >
              {action === "download" ? "Paket hazırlanıyor…" : "Tüm raporu indir (ZIP)"}
            </button>
          </>
        )}
      </div>

      {report.admin_note && (
        <section className="yb-card yb-exp-note-card" aria-label="YerimeBak notu">
          <h2>
            <Ikon ad="mesaj" />
            YerimeBak notu
          </h2>
          <p>{report.admin_note}</p>
        </section>
      )}

      {!report.archive && (kurumsalDosyalar.length > 0 || kurumsal?.kurumsalFirma || kurumsal?.kurumsalSonucOzeti) && (
        <section className="yb-card yb-exp-section" aria-label="Kurumsal ekspertiz raporu">
          <h2>
            <Ikon ad="belge" />
            Kurumsal ekspertiz raporu
          </h2>
          {kurumsal && (
            <p className="mt-2 text-sm text-metin-ikincil">
              {[
                kurumsal.kurumsalFirma,
                kurumsal.kurumsalPaket,
                kurumsal.kurumsalRaporNo && `Rapor No: ${kurumsal.kurumsalRaporNo}`,
              ]
                .filter(Boolean)
                .join(" • ")}
            </p>
          )}
          {kurumsal?.kurumsalSonucOzeti && (
            <p className="mt-3 text-sm leading-6 text-metin-birincil">{String(kurumsal.kurumsalSonucOzeti)}</p>
          )}
          {kurumsalGorseller.length > 0 && (
            <div className="yb-exp-corp-pages" aria-label="Kurumsal ekspertiz raporu sayfaları">
              {kurumsalGorseller.map((m, idx) => (
                <button
                  key={m.id}
                  type="button"
                  onClick={(e) => openLightbox(kurumsalGorseller, idx, e.currentTarget)}
                  className="yb-exp-corp-page-btn"
                  aria-label={`Kurumsal ekspertiz raporu Sayfa ${idx + 1} görselini büyüt`}
                >
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  <img
                    src={m.url}
                    alt={`Kurumsal ekspertiz raporu – Sayfa ${idx + 1}`}
                    loading="lazy"
                    className="yb-exp-corp-page-img"
                  />
                  <span className="yb-exp-corp-page-meta">
                    <span>Sayfa {idx + 1}</span>
                    <span className="yb-exp-corp-page-hint">Büyüt ve yakınlaştır</span>
                  </span>
                </button>
              ))}
            </div>
          )}
          {kurumsalPdfler.length > 0 && (
            <ul className="yb-exp-corp-list">
              {kurumsalPdfler.map((m) => (
                <li key={m.id}>
                  <a
                    href={m.url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="yb-exp-corp-link"
                  >
                    <Ikon ad="belge" />
                    <span>PDF – {m.original_name || "Kurumsal rapor"}</span>
                  </a>
                </li>
              ))}
            </ul>
          )}
        </section>
      )}

      {bolumler.map((bolum) => (
        <KontrolBolumu
          key={bolum.bolum}
          {...bolum}
          photos={aktifFotolar}
          onOpenPhoto={openLightbox}
        />
      ))}

      {report.ai && <AiDegerlemeDetay ai={report.ai} />}

      {!report.archive && aktifFotolar.length > 0 && (
        <section className="yb-card yb-exp-section" aria-label="Tüm fotoğraflar">
          <h2>
            <Ikon ad="kamera" />
            Tüm fotoğraflar ({aktifFotolar.length})
          </h2>
          <FotoGaleri photos={aktifFotolar} onOpen={openLightbox} />
        </section>
      )}

      {lightbox && (
        <FotoLightbox
          photos={lightbox.photos}
          index={lightbox.index}
          onChangeIndex={(next) => setLightbox((prev) => (prev ? { ...prev, index: next } : null))}
          onClose={closeLightbox}
        />
      )}
    </div>
  );
}

type TamRapor = Record<string, unknown> | null | undefined;

function asRecord(value: unknown): Record<string, unknown> | undefined {
  return value && typeof value === "object" && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : undefined;
}

function checklist(step: unknown): ReportChecklistItem[] {
  const list = asRecord(step)?.kontrolListesi;
  return Array.isArray(list) ? (list as ReportChecklistItem[]) : [];
}

const KARAR_STIL: Record<string, string> = {
  AVANTAJLI: "bg-emerald-100 text-emerald-900",
  MAKUL: "bg-emerald-50 text-emerald-800",
  PAZARLIK: "bg-orange-100 text-orange-900",
  YUKSEK: "bg-red-100 text-red-800",
};

const KARAR_ETIKET: Record<string, string> = {
  AVANTAJLI: "Fiyat avantajlı",
  MAKUL: "Fiyat uygun",
  PAZARLIK: "Pazarlık önerilir",
  YUKSEK: "Fiyat yüksek",
};

function OzetKarti({
  ai,
  summary,
  disBulguSayisi,
  icBulguSayisi,
  boyaParcaSayisi,
  fotoSayisi,
}: {
  ai?: CustomerAiAnalysis | null;
  summary?: ExpertizReportDetailResponse["report"]["summary"];
  disBulguSayisi: number;
  icBulguSayisi: number;
  boyaParcaSayisi: number;
  fotoSayisi: number;
}) {
  const d: InspectionValuation | undefined = ai?.ekspertizDegerleme;
  const yorum = d?.fiyatYorumu;
  const aiDegeri = d?.degerlemeYapildi && d.aiDegeri ? d.aiDegeri : summary?.market_value ?? null;
  const temizPiyasa = d?.temizPiyasaDegeri ?? summary?.clean_market_value ?? null;
  const kayipYuzde = d?.toplamDegerKaybiYuzde ?? summary?.value_loss_pct ?? null;
  const kayipTutar = d?.toplamDegerKaybiTutar ?? null;
  const adilMin = d?.adilFiyatAraligi?.min ?? summary?.fair_price_min ?? null;
  const adilMax = d?.adilFiyatAraligi?.max ?? summary?.fair_price_max ?? null;

  return (
    <section className="yb-card yb-exp-summary-card" aria-label="Rapor özeti">
      <div className="yb-exp-summary-head">
        <div>
          <h2>
            <Ikon ad="terazi" />
            Yapay zekâ değerlemesi ve özet
          </h2>
          <p className="mt-1 text-sm text-metin-ikincil">
            Güncel piyasa fiyatından, ekspertizde tespit edilen her bulgunun değer kaybı düşülerek hesaplandı.
          </p>
        </div>
        {d?.agirHasar && (
          <span className="rounded-full bg-red-100 px-3 py-1 text-xs font-semibold text-red-800">
            Ağır hasar bulgusu
          </span>
        )}
      </div>

      {aiDegeri ? (
        <div className="yb-exp-summary-grid">
          <div className="yb-exp-metric yb-exp-metric-primary">
            <div className="yb-exp-metric-label">Yapay zekâ değeri</div>
            <div className="yb-big-number">{formatPrice(aiDegeri)}</div>
            {adilMin && adilMax ? (
              <div className="yb-exp-metric-sub">
                Adil aralık: {formatPrice(adilMin)} – {formatPrice(adilMax)}
              </div>
            ) : null}
          </div>

          <div className="yb-exp-metric">
            <div className="yb-exp-metric-label">Hasarsız piyasa değeri</div>
            <div className="yb-exp-metric-value">{formatPrice(temizPiyasa)}</div>
            <div className="yb-exp-metric-sub yb-exp-metric-loss">
              Toplam değer kaybı: {formatPct(kayipYuzde)}
              {kayipTutar ? ` (${formatPrice(kayipTutar)})` : ""}
            </div>
          </div>

          <div className="yb-exp-metric">
            <div className="yb-exp-metric-label">
              {d?.onerilenAlimFiyati ? "Önerilen alım fiyatı" : "İlan karşılaştırması"}
            </div>
            <div className="yb-exp-metric-value">
              {d?.onerilenAlimFiyati ? formatPrice(d.onerilenAlimFiyati) : formatPrice(d?.ilanFiyati)}
            </div>
            {yorum ? (
              <div className="mt-2 flex flex-wrap items-center gap-2 text-xs">
                <span
                  className={`rounded-full px-2.5 py-1 font-semibold ${
                    KARAR_STIL[yorum.karar] ?? "bg-slate-100 text-metin-ikincil"
                  }`}
                >
                  {KARAR_ETIKET[yorum.karar] ?? yorum.karar}
                </span>
                {d?.ilanFiyati ? (
                  <span className="text-metin-ikincil">
                    İlan {formatPrice(d.ilanFiyati)} ({formatPct(yorum.farkYuzde, true)})
                  </span>
                ) : null}
              </div>
            ) : (
              <div className="yb-exp-metric-sub">İlan fiyat bilgisi girilmedi.</div>
            )}
          </div>
        </div>
      ) : (
        <div className="mt-4 rounded-xl border border-orange-200 bg-orange-50 px-4 py-3 text-sm text-orange-900">
          Bu araç için yeterli güncel piyasa verisi bulunamadığından TL değeri hesaplanamadı.
          {d && ` Ekspertiz bulgularının toplam değer kaybı etkisi ${formatPct(d.toplamDegerKaybiYuzde)}.`}
        </div>
      )}

      <div className="yb-exp-findings-strip" aria-label="Bulgu sayıları">
        <span className="yb-exp-finding-pill" data-has-findings={disBulguSayisi > 0 ? "true" : "false"}>
          Dış {disBulguSayisi} bulgu
        </span>
        <span className="yb-exp-finding-pill" data-has-findings={icBulguSayisi > 0 ? "true" : "false"}>
          İç {icBulguSayisi} bulgu
        </span>
        <span className="yb-exp-finding-pill" data-has-findings={boyaParcaSayisi > 0 ? "true" : "false"}>
          Boya/Kaporta {boyaParcaSayisi} parça
        </span>
        <span className="yb-exp-finding-pill" data-has-findings="false">
          Fotoğraf {fotoSayisi}
        </span>
      </div>
    </section>
  );
}

function KontrolBolumu({
  baslik,
  bolum,
  items,
  photos,
  onOpenPhoto,
}: {
  baslik: string;
  bolum: string;
  items: ReportChecklistItem[];
  photos: ReportMedia[];
  onOpenPhoto: (photos: ReportMedia[], index: number, trigger?: HTMLElement | null) => void;
}) {
  const [hepsi, setHepsi] = useState(false);
  if (items.length === 0) return null;
  const eksiklikler = items.filter((i) => i.eksiklik);
  const gorunen = hepsi ? items : eksiklikler;

  return (
    <section className="yb-card yb-exp-section" aria-label={baslik}>
      <div className="yb-exp-section-head">
        <h2>
          <Ikon ad={bolum === "boya_kaporta" ? "arac" : "kontrol"} />
          {baslik}
        </h2>
        <span className={eksiklikler.length ? "yb-badge yb-badge-orange" : "yb-badge"}>
          {eksiklikler.length
            ? bolum === "boya_kaporta"
              ? `${eksiklikler.length} parça`
              : `${eksiklikler.length} bulgu`
            : "Bulgu yok"}
        </span>
      </div>

      {gorunen.length === 0 ? (
        <p className="mt-3 text-sm text-metin-ikincil">
          Kontrol edilen {items.length} maddede eksiklik bulunmadı.
        </p>
      ) : (
        <ul className="yb-exp-checklist">
          {gorunen.map((item) => {
            const itemPhotos = photos.filter((p) => p.section === bolum && p.item_key === item.key);
            return (
              <li
                key={item.key}
                className="yb-exp-check-item"
                data-defect={item.eksiklik ? "true" : "false"}
              >
                <div className="yb-exp-check-row">
                  <span className="yb-exp-check-label">{item.label}</span>
                  <span
                    className="yb-exp-status-badge"
                    data-defect={item.eksiklik ? "true" : "false"}
                  >
                    {item.durumEtiket || item.durum || "-"}
                    {item.mikron ? ` • ${item.mikron} μm` : ""}
                  </span>
                </div>
                {item.not && <p className="yb-exp-check-note">{item.not}</p>}
                {itemPhotos.length > 0 && (
                  <FotoGaleri photos={itemPhotos} onOpen={onOpenPhoto} kucuk />
                )}
              </li>
            );
          })}
        </ul>
      )}

      <button
        type="button"
        onClick={() => setHepsi((v) => !v)}
        className="yb-exp-toggle-btn"
      >
        {hepsi ? "Sadece bulguları göster" : `Tüm ${items.length} maddeyi göster`}
      </button>
    </section>
  );
}

function FotoGaleri({
  photos,
  onOpen,
  kucuk = false,
}: {
  photos: ReportMedia[];
  onOpen: (photos: ReportMedia[], index: number, trigger?: HTMLElement | null) => void;
  kucuk?: boolean;
}) {
  return (
    <div className="yb-exp-thumb-grid" data-compact={kucuk ? "true" : "false"}>
      {photos.map((p, index) => {
        const label = p.item_label || "Ekspertiz fotoğrafı";
        return (
          <button
            key={p.id}
            type="button"
            onClick={(e) => onOpen(photos, index, e.currentTarget)}
            className="yb-exp-thumb-btn"
            aria-label={`${label} fotoğrafını büyüt`}
          >
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img
              src={p.url}
              alt={label}
              loading="lazy"
              className="yb-exp-thumb-img"
            />
            {(!kucuk || p.note) && (
              <span className="yb-exp-thumb-caption">
                {p.item_label || "-"}
                {p.note ? ` – ${p.note}` : ""}
              </span>
            )}
          </button>
        );
      })}
    </div>
  );
}

function FotoLightbox({
  photos,
  index,
  onChangeIndex,
  onClose,
}: {
  photos: ReportMedia[];
  index: number;
  onChangeIndex: (next: number) => void;
  onClose: () => void;
}) {
  const dialogRef = useRef<HTMLDivElement | null>(null);
  const closeBtnRef = useRef<HTMLButtonElement | null>(null);
  const [zoomed, setZoomed] = useState(false);
  const current = photos[index];
  const hasMultiple = photos.length > 1;

  const goPrev = useCallback(() => {
    if (!hasMultiple) return;
    setZoomed(false);
    onChangeIndex((index - 1 + photos.length) % photos.length);
  }, [hasMultiple, index, onChangeIndex, photos.length]);

  const goNext = useCallback(() => {
    if (!hasMultiple) return;
    setZoomed(false);
    onChangeIndex((index + 1) % photos.length);
  }, [hasMultiple, index, onChangeIndex, photos.length]);

  useEffect(() => {
    closeBtnRef.current?.focus();
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";

    function onKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape") {
        e.preventDefault();
        onClose();
        return;
      }
      if (e.key === "ArrowLeft") {
        e.preventDefault();
        goPrev();
        return;
      }
      if (e.key === "ArrowRight") {
        e.preventDefault();
        goNext();
        return;
      }
      if (e.key === "+" || e.key === "=") {
        e.preventDefault();
        setZoomed(true);
        return;
      }
      if (e.key === "-" || e.key === "0") {
        e.preventDefault();
        setZoomed(false);
        return;
      }
      if (e.key === "Tab" && dialogRef.current) {
        const focusables = dialogRef.current.querySelectorAll<HTMLElement>(
          'button:not([disabled]), [href], [tabindex]:not([tabindex="-1"])'
        );
        if (focusables.length === 0) return;
        const first = focusables[0];
        const last = focusables[focusables.length - 1];
        if (e.shiftKey && document.activeElement === first) {
          e.preventDefault();
          last.focus();
        } else if (!e.shiftKey && document.activeElement === last) {
          e.preventDefault();
          first.focus();
        }
      }
    }

    window.addEventListener("keydown", onKeyDown);
    return () => {
      document.body.style.overflow = prevOverflow;
      window.removeEventListener("keydown", onKeyDown);
    };
  }, [goNext, goPrev, onClose]);

  if (!current) return null;

  return (
    <div
      ref={dialogRef}
      role="dialog"
      aria-modal="true"
      aria-label="Fotoğraf görüntüleyici"
      className="yb-exp-lightbox"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div className="yb-exp-lightbox-bar">
        <span className="yb-exp-lightbox-counter">
          {index + 1} / {photos.length}
        </span>
        <div className="flex flex-wrap items-center justify-end gap-2">
          <button
            type="button"
            onClick={() => setZoomed((z) => !z)}
            className="yb-exp-lightbox-btn"
            aria-pressed={zoomed}
            aria-label={zoomed ? "Fotoğrafı ekrana sığdır" : "Fotoğrafı 2 kat yakınlaştır"}
          >
            {zoomed ? "Sığdır (1×)" : "Yakınlaştır (2×)"}
          </button>
          {hasMultiple && (
            <>
              <button
                type="button"
                onClick={goPrev}
                className="yb-exp-lightbox-btn"
                aria-label="Önceki fotoğraf"
              >
                Önceki
              </button>
              <button
                type="button"
                onClick={goNext}
                className="yb-exp-lightbox-btn"
                aria-label="Sonraki fotoğraf"
              >
                Sonraki
              </button>
            </>
          )}
          <button
            ref={closeBtnRef}
            type="button"
            onClick={onClose}
            className="yb-exp-lightbox-btn"
            aria-label="Fotoğraf görüntüleyiciyi kapat"
          >
            Kapat
          </button>
        </div>
      </div>

      <div
        className="yb-exp-lightbox-stage"
        data-zoomed={zoomed ? "true" : "false"}
        onClick={(e) => {
          if (e.target === e.currentTarget) onClose();
        }}
      >
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img
          src={current.url}
          alt={current.item_label || "Ekspertiz fotoğrafı"}
          className="yb-exp-lightbox-img"
          onClick={() => setZoomed((z) => !z)}
        />
      </div>

      <div className="yb-exp-lightbox-foot">
        <div className="yb-exp-lightbox-title">{current.item_label || "Ekspertiz fotoğrafı"}</div>
        {current.note && <div className="yb-exp-lightbox-note">{current.note}</div>}
      </div>
    </div>
  );
}

/** Yapay zekâ değerleme ayrıntıları: değer kaybı dökümü, skorlar, öneriler ve emsal karşılaştırması */
function AiDegerlemeDetay({ ai }: { ai: CustomerAiAnalysis }) {
  const d: InspectionValuation | undefined = ai.ekspertizDegerleme;
  const ozet = ai.raporOzeti;
  const skor = ai.skorlar;
  const kritik = ai.kritikSorunlar ?? [];
  const oneriler = (ai.oneriler ?? []).slice(0, 6);
  const ref = ai.piyasaReferansi;

  return (
    <section className="yb-card yb-exp-section" aria-label="Değer kaybı ve piyasa ayrıntıları">
      <h2>
        <Ikon ad="grafik" />
        Değer kaybı dökümü ve değerlendirme
      </h2>

      {d && (
        <div className="yb-exp-table-wrap">
          <table className="yb-exp-table">
            <tbody>
              {d.degerlemeYapildi && (
                <tr>
                  <td className="text-metin-ikincil">
                    Piyasa değeri
                    {d.piyasaYontemi && <span className="block text-xs">{d.piyasaYontemi}</span>}
                  </td>
                  <td className="whitespace-nowrap text-right font-semibold text-metin-birincil">
                    {formatPrice(d.piyasaDegeri)}
                  </td>
                </tr>
              )}
              {d.degerlemeYapildi &&
                (d.piyasaDuzeltmeleri ?? []).map((a) => (
                  <tr key={a.baslik}>
                    <td className="text-metin-ikincil">
                      {a.baslik} ({formatPct(a.yuzde, true)})
                      {a.aciklama && <span className="block text-xs">{a.aciklama}</span>}
                    </td>
                    <td className="whitespace-nowrap text-right text-metin-birincil">
                      {a.tutar >= 0 ? "+" : "−"}
                      {formatPrice(Math.abs(a.tutar))}
                    </td>
                  </tr>
                ))}
              {d.kalemler.length === 0 && (
                <tr>
                  <td className="text-emerald-800" colSpan={2}>
                    Değer kaybettiren bulgu tespit edilmedi.
                  </td>
                </tr>
              )}
              {d.kalemler.map((k) => (
                <tr key={`${k.kategori}-${k.anahtar}`}>
                  <td>
                    <span className="font-semibold text-metin-birincil">{k.baslik}</span>
                    <span className="ml-2 inline-block rounded-full bg-orange-50 px-2 py-0.5 text-xs font-semibold text-orange-800">
                      {k.durum}
                    </span>
                    {k.aciklama && <span className="block text-xs text-metin-ikincil">{k.aciklama}</span>}
                  </td>
                  <td className="whitespace-nowrap text-right text-red-700">
                    {d.degerlemeYapildi ? `−${formatPrice(k.tutar)}` : ""}{" "}
                    <span className="text-xs">({formatPct(-k.yuzde)})</span>
                  </td>
                </tr>
              ))}
              {d.degerlemeYapildi && (
                <tr className="yb-exp-table-total">
                  <td>Yapay zekâ değeri</td>
                  <td className="whitespace-nowrap text-right">{formatPrice(d.aiDegeri)}</td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      )}

      {skor && (
        <div className="yb-exp-scores">
          <Skor label="Genel puan" value={skor.genelPuan} />
          <Skor label="Kaporta / hasar" value={skor.hasarPuan} />
          <Skor label="Motor / mekanik" value={skor.motorMekanikPuan} />
          <Skor label="İç-dış kondisyon" value={skor.aracDurumuPuan} />
        </div>
      )}

      {(ozet?.onayRedOnerisi || ozet?.ozetAciklama) && (
        <div className="mt-5 rounded-2xl border border-kenarlik-acik bg-[var(--yb-mint-surface)] p-4">
          {ozet?.onayRedOnerisi && (
            <div className="text-sm font-bold text-[var(--yb-green-text)]">{ozet.onayRedOnerisi}</div>
          )}
          {ozet?.ozetAciklama && (
            <p className="mt-1.5 text-sm leading-6 text-[var(--yb-ink-strong)]">{ozet.ozetAciklama}</p>
          )}
        </div>
      )}

      {kritik.length > 0 && (
        <div className="mt-4 rounded-2xl border border-red-200 bg-red-50 p-4">
          <div className="text-sm font-bold text-red-900">Dikkat edilmesi gerekenler</div>
          <ul className="mt-2 list-disc space-y-1 pl-5 text-sm text-red-900">
            {kritik.map((k) => (
              <li key={k}>{k}</li>
            ))}
          </ul>
        </div>
      )}

      {oneriler.length > 0 && (
        <div className="mt-5">
          <h3 className="text-base font-bold text-[var(--yb-ink-strong)]">Öneriler</h3>
          <ul className="mt-3 grid gap-2.5">
            {oneriler.map((o) => (
              <li key={o.baslik} className="rounded-xl border border-[var(--yb-card-line)] bg-white p-3.5 text-sm">
                <div className="font-semibold text-[var(--yb-ink-strong)]">{o.baslik}</div>
                {o.aciklama && <div className="mt-0.5 text-metin-ikincil">{o.aciklama}</div>}
                {o.onerilenEylem && (
                  <div className="mt-1 text-xs font-semibold text-[var(--yb-green-text)]">
                    → {o.onerilenEylem}
                  </div>
                )}
              </li>
            ))}
          </ul>
        </div>
      )}

      {ref?.bulundu && ref.emsalSayisi > 0 && (
        <details className="mt-5 rounded-2xl border border-[var(--yb-card-line)] bg-white p-4 text-sm">
          <summary className="cursor-pointer font-bold text-[var(--yb-ink-strong)]">
            Piyasa karşılaştırması ({ref.emsalSayisi} emsal ilan, {ref.hasarsizEmsalSayisi} hasarsız)
          </summary>
          <p className="mt-2 text-metin-ikincil">
            Emsal fiyat aralığı {formatPrice(ref.min)} – {formatPrice(ref.max)}, medyan {formatPrice(ref.medyan)}
            {ref.guncelGun ? ` (son ${ref.guncelGun} gün öncelikli)` : ""}.
            {ref.kaynak === "web_listings" || ref.kaynak === "admin_manual"
              ? " İlanlar internette bulundu, fiyatları kaynak sayfada doğrulandı ve uzmanımız tarafından kontrol edildi."
              : ""}
          </p>
          <ul className="mt-3 divide-y divide-[var(--yb-card-line)]">
            {ref.emsaller.map((e, i) => (
              <li key={i} className="flex flex-wrap justify-between gap-2 py-2">
                <span className="text-metin-ikincil">
                  {e.url ? (
                    <a
                      href={e.url}
                      target="_blank"
                      rel="noopener noreferrer nofollow"
                      className="font-medium text-[var(--yb-green-text)] underline decoration-dotted"
                    >
                      {e.site || e.title || "Emsal ilan"}
                    </a>
                  ) : (
                    e.title || "Emsal ilan"
                  )}{" "}
                  {e.year ? `• ${e.year}` : ""}{" "}
                  {e.km ? `• ${new Intl.NumberFormat("tr-TR").format(e.km)} km` : ""}
                  {e.condition === "clean" ? " • hasarsız" : ""}
                </span>
                <span className="whitespace-nowrap font-semibold text-[var(--yb-ink-strong)]">
                  {formatPrice(e.price)}
                </span>
              </li>
            ))}
          </ul>
        </details>
      )}

      <p className="mt-5 text-xs text-metin-ikincil">
        Bu değerleme emsal ilanlar ve ekspertiz bulgularına dayanan bir tahmindir; kesin satış fiyatı veya teklif değildir.
      </p>
    </section>
  );
}

function Skor({ label, value }: { label: string; value?: number }) {
  const v = typeof value === "number" ? Math.max(0, Math.min(100, value)) : 0;
  const renk = v >= 80 ? "bg-emerald-600" : v >= 60 ? "bg-amber-500" : "bg-red-600";
  return (
    <div>
      <div className="flex justify-between text-xs">
        <span className="font-medium text-metin-ikincil">{label}</span>
        <span className="font-bold text-[var(--yb-ink-strong)]">
          {typeof value === "number" ? v.toFixed(0) : "-"} / 100
        </span>
      </div>
      <div className="yb-exp-score-track">
        <div className={`yb-exp-score-fill ${renk}`} style={{ width: `${v}%` }} />
      </div>
    </div>
  );
}
