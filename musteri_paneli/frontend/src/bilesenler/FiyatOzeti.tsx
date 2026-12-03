import type { ValuationResult } from "@/lib/api";
import Ikon from "./Ikon";

function tl(value?: number | null) {
  return value == null ? "-" : new Intl.NumberFormat("tr-TR", { maximumFractionDigits: 0 }).format(value) + " ₺";
}

export function piyasaDegeriHesapla(degerleme: ValuationResult["degerleme"]): number | null {
  // Sıra: piyasaDegeri → aiDegeri (piyasa konumu cümlesiyle aynı) → temiz − kayıp (aynı adımla yuvarlı)
  for (const deger of [degerleme.piyasaDegeri, degerleme.aiDegeri]) {
    if (typeof deger === "number" && Number.isFinite(deger) && deger > 0) return deger;
  }
  if (typeof degerleme.temizPiyasaDegeri === "number" && Number.isFinite(degerleme.temizPiyasaDegeri)) {
    const kayip = typeof degerleme.toplamDegerKaybiTutar === "number" && Number.isFinite(degerleme.toplamDegerKaybiTutar)
      ? degerleme.toplamDegerKaybiTutar
      : 0;
    return bineYuvarla(degerleme.temizPiyasaDegeri - kayip);
  }
  return null;
}

/** aiDegeri ile aynı adım (sunucu _round_price): 1 milyon üstü 5.000, 100 bin üstü 1.000, altı 500. */
export function bineYuvarla(deger?: number | null): number | null {
  if (typeof deger !== "number" || !Number.isFinite(deger)) return null;
  const adim = deger >= 1_000_000 ? 5000 : deger >= 100_000 ? 1000 : 500;
  return Math.round(deger / adim) * adim;
}

/** Rapor başı: yalnız iki fiyat kartı yan yana + altında tek seferde piyasa konumu cümlesi. */
export default function FiyatOzeti({ sonuc }: { sonuc: ValuationResult }) {
  const { arac, degerleme, ozet } = sonuc;
  const piyasaDegeri = piyasaDegeriHesapla(degerleme);
  return (
    <div className="yb-top-prices">
      <div className="yb-top-price-cards">
        <section className="yb-report-card yb-listing-price" aria-label="İlan fiyatı">
          <h2><Ikon ad="etiket" />İlan fiyatı</h2>
          <p className="yb-listed-value" data-price="listing">{tl(arac.ilanFiyati)}</p>
        </section>
        <section className="yb-report-card yb-fair-price" aria-label="YerimeBak piyasa değeri">
          <h2><Ikon ad="terazi" />YerimeBak piyasa değeri</h2>
          <p className="yb-price-range" data-price="market">{tl(piyasaDegeri)}</p>
        </section>
      </div>
      {ozet?.piyasaKonumu?.metin && (
        <p className="yb-market-position-note">{ozet.piyasaKonumu.metin}</p>
      )}
      {ozet?.kararOzeti && (
        <p className="yb-decision-summary">{ozet.kararOzeti}</p>
      )}
      {(sonuc.getiri?.birYil?.tahminiDeger ?? 0) > 0 && (
        <p className="yb-one-year-preview">
          Bu aracı son teklif fiyatınızdan alırsanız 1 yıl sonraki tahmini piyasa değeri: <strong>{tl(sonuc.getiri?.birYil?.tahminiDeger)}</strong>{" "}
          <a href="#enflasyon">(ayrıntı: Enflasyona göre kazanç tahmini)</a>
        </p>
      )}
    </div>
  );
}

/** Benzer ilanlar bölümünün hemen önünde yer alan fiyat ayrıntıları. */
export function FiyatAyrintilari({ sonuc }: { sonuc: ValuationResult }) {
  const { arac, degerleme } = sonuc;
  const range = degerleme.adilFiyatAraligi;
  const piyasaDegeri = piyasaDegeriHesapla(degerleme);
  const scale = range && Number.isFinite(range.min) && Number.isFinite(range.max) && range.min < range.max;
  const position = (value: number) => Math.max(0, Math.min(100, (value - range.min) / (range.max - range.min) * 100));
  const aiPosition = scale && piyasaDegeri !== null ? position(piyasaDegeri) : null;
  const listingPosition = scale && Number.isFinite(arac.ilanFiyati) ? position(arac.ilanFiyati) : null;
  return (
    <section className="yb-report-card yb-price-details" aria-label="Fiyat ayrıntıları">
      <h2><Ikon ad="terazi" />Fiyat ayrıntıları</h2>
      <dl className="yb-price-details-grid">
        <div>
          <dt>Adil fiyat aralığı</dt>
          <dd>{tl(range?.min)} – {tl(range?.max)}</dd>
        </div>
        <div>
          <dt>Son teklif fiyatı</dt>
          <dd data-price="target">{tl(sonuc.pazarlikPlani?.sonTeklif ?? sonuc.pazarlikPlani?.hedefFiyat ?? degerleme.tavsiyeFiyat)}</dd>
        </div>
        <div>
          <dt>Hasarsız piyasa değeri</dt>
          <dd>{tl(bineYuvarla(degerleme.temizPiyasaDegeri))}</dd>
        </div>
      </dl>
      {scale && (
        <div
          className="yb-price-scale"
          role="img"
          aria-label={`Adil fiyat ölçeği: ${tl(range.min)} ile ${tl(range.max)}. YerimeBak piyasa değeri ${tl(piyasaDegeri)}. İlan fiyatı ${tl(arac.ilanFiyati)}${arac.ilanFiyati < range.min ? ", aralığın altında" : arac.ilanFiyati > range.max ? ", aralığın üstünde" : ""}.`}
        >
          <div className="yb-price-track">
            {aiPosition !== null && <span className="yb-ai-marker" data-marker="calculated" style={{ left: `${aiPosition}%` }} />}
            {listingPosition !== null && <span className="yb-listing-marker" data-marker="listing" style={{ left: `${listingPosition}%` }} />}
          </div>
          <div className="yb-scale-ends"><span>{tl(range.min)}</span><span>{tl(range.max)}</span></div>
        </div>
      )}
    </section>
  );
}
