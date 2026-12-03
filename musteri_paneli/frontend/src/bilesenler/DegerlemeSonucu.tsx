"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { getValuationDiscountStatus, type ValuationResult } from "@/lib/api";
import { ekspertizTalepAdresi, guvenliWebAdresi } from "@/lib/ekspertizOnDoldurma";
import RaporBasligi from "./RaporBasligi";
import FiyatOzeti, { FiyatAyrintilari, bineYuvarla, piyasaDegeriHesapla } from "./FiyatOzeti";
import Ikon from "./Ikon";
import { AkilliAliciBolumleri, GecisYiliKutusu, SonrakiAdim } from "./AkilliAliciBolumleri";

/** Türkçe yüzde: %25,1 (eskiden "25.1%" ve "-%14.0" görünüyordu). */
function yuzde(value?: number | null) {
  return "%" + new Intl.NumberFormat("tr-TR", { maximumFractionDigits: 1 }).format(value ?? 0);
}

/** Kayıp sıfırken özetin "kaporta işlemi yok; değer kaybı %0,0" cümlesi kutudaki cümlenin tekrarıdır (PDF ile aynı). */
export function sifirKayipOzeti(ozet?: string | null) {
  return (ozet || "").replace(/^Beyana göre araçta kaporta işlemi yok;[^.]*\.\s*/, "").trim();
}

/** Emsallerin piyasa takibinden gelen kısmı (PDF'teki takip_metni ile aynı). */
export function takipMetni(takip: number, toplam: number) {
  if (!takip) return "";
  if (takip >= toplam) {
    return "Bu emsallerin tamamı YerimeBak piyasa takibinden: ekibimizin ilan sitelerinden derlediği güncel ilanlar (tek tek listelenmez).";
  }
  return `Bu emsallerin ${takip} tanesi YerimeBak piyasa takibinden (ekibimizin ilan sitelerinden derlediği güncel ilanlar), ${toplam - takip} tanesi internetteki ilanlardan.`;
}

function tl(value?: number | null) {
  if (value == null) return "-";
  return new Intl.NumberFormat("tr-TR", { maximumFractionDigits: 0 }).format(value) + " ₺";
}

const KAYNAK_ROZET: Record<string, string> = {
  musteri_beyani: "Beyan",
  kayitli_ilan: "Kayıtlı ilan",
  internet_ilanlari: "İnternet ilanları",
  kayitli_ilanlar: "Kayıtlı ilanlar",
  hesaplama: "Hesaplama",
  tahmin: "Tahmin",
};

export default function DegerlemeSonucu({ sonuc, onYeni, ornek = false }: { sonuc: ValuationResult; onYeni?: () => void; ornek?: boolean }) {
  const { piyasa, degerleme, getiri, ozet, bilgiKaynaklari, pazarlikPlani } = sonuc;
  const eskiEmsalMesaji = `Yalnızca ${piyasa.emsalSayisi} doğrulanmış emsal ilan bulundu (hedef 5)`;
  const eskiEmsalUyarisi = (uyari: string) => (
    [3, 4].includes(piyasa.emsalSayisi)
    && [eskiEmsalMesaji, `${eskiEmsalMesaji}.`].includes(uyari)
  );
  const piyasaUyarilari = (piyasa.uyarilar || []).filter((uyari) => !eskiEmsalUyarisi(uyari));
  const degerKaybiTutar = degerleme.toplamDegerKaybiTutar ?? (degerleme.kalemler || []).reduce((acc, k) => acc + (k.tutar || 0), 0);

  const benzerIlanlar = [...(piyasa.kaynaklar || [])];
  for (const k of pazarlikPlani?.kanitIlanlar || []) {
    if (!benzerIlanlar.some((s) => k.url && s.url === k.url)) {
      benzerIlanlar.push(k);
    }
  }
  const duzeltilmisVar = benzerIlanlar.some((k) => k.duzeltilmisFiyat != null);
  // Paket/Vites hiçbir ilanda yoksa sütun gösterilmez ("sistem bulamamış" izlenimi vermesin).
  const paketVar = benzerIlanlar.some((k) => k.paket);
  const vitesVar = benzerIlanlar.some((k) => k.vites);
  const onemliRiskler = (ozet?.riskler || []).filter((r) => !eskiEmsalUyarisi(r));

  return (
    <div className="yb-valuation mt-8">
      <RaporBasligi sonuc={sonuc} ornek={ornek} />
      <FiyatOzeti sonuc={sonuc} />
      {ozet && (
        <section className="yb-report-card yb-summary-risks" aria-label="Özet">
          <h2><Ikon ad="uyari" />{onemliRiskler.length === 1 ? "En önemli risk" : "En önemli riskler"}</h2>
          <ul className="list-disc space-y-1 pl-5">{onemliRiskler.map((r) => <li key={r}>{r}</li>)}</ul>
        </section>
      )}
      <SonrakiAdim sonuc={sonuc} />

      <div className="yb-plan-overview">
        <AkilliAliciBolumleri sonuc={sonuc} bolum="plan" />
        {ozet && <section className="yb-report-card yb-next-action" aria-label="Şimdi ne yapmalı?">
          <h2><Ikon ad="ampul" />Şimdi ne yapmalı?</h2><p>{ozet.simdiNeYapmali}</p>
          {/* Pazarlık planı aynı gerekçeleri "Gerekçeleriniz" başlığıyla zaten gösteriyor (04.12.2026). */}
          {ozet.pazarlikGerekceleri.length > 0 && !(pazarlikPlani?.gerekceler?.length) && <><h3>Pazarlık gerekçeleri</h3><ul className="list-disc space-y-1 pl-5">{ozet.pazarlikGerekceleri.map((g) => <li key={g}>{g}</li>)}</ul></>}
        </section>}
      </div>
      <AkilliAliciBolumleri sonuc={sonuc} bolum="mesaj" />
      {/* Ayrıntılar ayracı (04.12.2026): yukarısı karar için yeterli, aşağısı hesabın dayanakları. */}
      <div className="yb-details-divider" role="separator" aria-label="Ayrıntılar">
        <p className="yb-details-kicker">Ayrıntılar</p>
        <h2>Hesabın dayanakları ve kontrol listeleri</h2>
        <p>Karar için yukarıdaki bölümler yeterlidir. Aşağıda değer tahmini, yıllık giderler, bilinen sorunlar, kontrol listeleri, benzer ilanlar ve kaynaklar yer alır.</p>
      </div>
      {getiri && <GetiriKarti getiri={getiri} />}
      {sonuc.sahipOlmaMaliyeti && <SahipOlmaMaliyetiKarti maliyet={sonuc.sahipOlmaMaliyeti} />}
      {sonuc.ekspertizRaporu && <section className="rounded-xl border border-kenarlik-acik bg-white p-6" aria-label="Ekspertiz raporundan okunan bulgular">
        <h2 className="text-lg font-semibold">Ekspertiz raporundan okunan bulgular</h2>
        <p className="mt-2 text-sm text-metin-ikincil">{sonuc.ekspertizRaporu.aciklama}</p>
        <ul className="mt-3 space-y-2 text-sm">{sonuc.ekspertizRaporu.bulgular.map((item, index) => <li key={index} className={item.ciddiyet === "ciddi" ? "font-medium text-tehlike" : "text-metin-ikincil"}>
          {item.ciddiyet === "ciddi" ? "Yerinde doğrulatın" : item.ciddiyet === "pazarlik" ? "Kozmetik / küçük onarım" : "Bilgi"}: {item.metin}
        </li>)}</ul>
      </section>}

      <div className="yb-analysis-risks"><AkilliAliciBolumleri sonuc={sonuc} bolum="model" /></div>
      <AkilliAliciBolumleri sonuc={sonuc} bolum="yardimci" />

      <section className="yb-report-card" aria-label="Değer kaybı">
        <h2 className="text-lg font-semibold text-metin-birincil">Değer kaybı ({yuzde(degerleme.toplamDegerKaybiYuzde)} • {tl(degerKaybiTutar)})</h2>
        {degerKaybiTutar === 0 ? (
          <p className="yb-zero-loss-box mt-3">
            Beyana göre araçta boya/değişen bulunmadığı için değer kaybı 0 TL olarak hesaplanmıştır.
          </p>
        ) : (
          <>
            <dl className="yb-value-chain" aria-label="Değer hesabı">
              <div><dt>Hasarsız piyasa değeri</dt><dd>{tl(bineYuvarla(degerleme.temizPiyasaDegeri))}</dd></div>
              <div aria-hidden="true" className="yb-value-op">−</div>
              <div><dt>Değer kaybı</dt><dd>{tl(degerKaybiTutar)}</dd></div>
              <div aria-hidden="true" className="yb-value-op">=</div>
              <div className="yb-value-result"><dt>Hesaplanan değer</dt><dd>{tl(degerleme.aiDegeri)}</dd></div>
            </dl>
            <table className="mt-3 w-full text-sm">
              <tbody>
                {degerleme.kalemler.map((k) => (
                  <tr key={`${k.kategori}-${k.anahtar}`} className="border-t border-kenarlik-acik">
                    <td className="py-2 text-metin-birincil">{k.baslik}</td>
                    <td className="py-2 text-metin-ikincil">{k.durum}</td>
                    <td className="py-2 text-right text-metin-ikincil">-{yuzde(k.yuzde)}</td>
                    <td className="py-2 text-right font-semibold text-metin-birincil">-{tl(k.tutar)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </>
        )}
        {(degerKaybiTutar === 0 ? sifirKayipOzeti(degerleme.ozet) : degerleme.ozet) && (
          <p className="mt-3 text-sm text-metin-ikincil">{degerKaybiTutar === 0 ? sifirKayipOzeti(degerleme.ozet) : degerleme.ozet}</p>
        )}
      </section>

      {piyasa.gecisYili && <GecisYiliKutusu gecis={piyasa.gecisYili} />}

      <FiyatAyrintilari sonuc={sonuc} />

      <section className="yb-report-card" aria-label="Benzer ilanlar">
        <h2 className="text-lg font-semibold text-metin-birincil"><Ikon ad="grafik" />Benzer ilanlar</h2>
        {[3, 4].includes(piyasa.emsalSayisi) && (
          <p className="mt-2 text-sm text-metin-ikincil">{piyasa.emsalSayisi} benzer ilan bulundu; 5&apos;ten az olduğu için fiyatlar yön göstericidir.</p>
        )}
        <p className="mt-2 text-sm text-metin-ikincil">
          {piyasa.emsalSayisi} güncel emsal ilan{(piyasa.hasarsizEmsalSayisi ?? 0) > 0 ? ` (${piyasa.hasarsizEmsalSayisi} tanesi hasarsız)` : ""}. Ortalama{piyasa.duzeltme ? " (bu araca göre)" : ""} {tl(piyasa.ortalama)}, orta fiyat {tl(piyasa.medyan)},
          aralık {tl(piyasa.min)} – {tl(piyasa.max)}.
        </p>
        {(piyasa.takipIlanSayisi ?? 0) > 0 && (
          <p className="mt-2 text-xs text-metin-ikincil">{takipMetni(piyasa.takipIlanSayisi ?? 0, piyasa.emsalSayisi)}</p>
        )}
        {piyasa.duzeltme && (
          <p className="mt-2 text-xs text-metin-ikincil">
            İlan fiyatları yılda %{((piyasa.duzeltme.yillikOran ?? 0) * 100).toLocaleString("tr-TR", { maximumFractionDigits: 1 })} değer kaybı ve km farkıyla bu araca
            ({piyasa.duzeltme.aracYili}, {new Intl.NumberFormat("tr-TR").format(piyasa.duzeltme.aracKm ?? 0)} km) göre düzeltildi.
            {piyasa.duzeltme.kasa && piyasa.duzeltme.yilAraligi && ` Yalnız aynı kasa (${piyasa.duzeltme.kasa}, ${piyasa.duzeltme.yilAraligi[0]}–${piyasa.duzeltme.yilAraligi[1]} model) ilanları kullanıldı.`}
          </p>
        )}
        {piyasaUyarilari.length > 0 && (
          <div className="mt-3 rounded-lg border border-yellow-300 bg-yellow-50 p-4 text-sm text-yellow-900">
            <ul className="list-disc space-y-1 pl-5">
              {piyasaUyarilari.map((uyari) => <li key={uyari}>{uyari}</li>)}
            </ul>
          </div>
        )}
        {benzerIlanlar.length > 0 && (
          <div className="mt-3 overflow-x-auto">
            <table className="yb-comparable-table w-full text-sm">
              <thead>
                <tr className="border-b border-kenarlik-acik text-left text-xs text-metin-ikincil">
                  <th className="py-2 pr-2">Site</th>
                  <th className="py-2 px-2 text-center">Yıl</th>
                  <th className="py-2 px-2 text-right">Km</th>
                  {paketVar && <th className="py-2 px-2">Paket</th>}
                  {vitesVar && <th className="py-2 px-2">Vites</th>}
                  <th className="py-2 px-2 text-right">Fiyat</th>
                  {duzeltilmisVar && <th className="py-2 px-2 text-right">Bu araca göre</th>}
                  <th className="py-2 pl-2 text-center">İlan</th>
                </tr>
              </thead>
              <tbody>
                {benzerIlanlar.map((k, i) => {
                  const url = guvenliWebAdresi(k.url);
                  return (
                    <tr key={`${k.url || k.site}-${i}`} className="border-t border-kenarlik-acik">
                      <td className="py-2 pr-2 text-metin-birincil">{k.site || "Kaynak"}</td>
                      <td className="py-2 px-2 text-center text-metin-ikincil">{k.yil ?? "—"}</td>
                      <td className="py-2 px-2 text-right text-metin-ikincil">{k.km == null ? "—" : new Intl.NumberFormat("tr-TR").format(k.km)}</td>
                      {paketVar && <td className="py-2 px-2 text-metin-ikincil">{k.paket || "—"}</td>}
                      {vitesVar && <td className="py-2 px-2 text-metin-ikincil">{k.vites || "—"}</td>}
                      <td className="py-2 px-2 text-right font-medium text-metin-birincil">{tl(k.fiyat)}</td>
                      {duzeltilmisVar && <td className="py-2 px-2 text-right font-medium text-metin-birincil">{tl(k.duzeltilmisFiyat)}</td>}
                      <td className="py-2 pl-2 text-center">
                        {url ? (
                          <a href={url} target="_blank" rel="noopener noreferrer nofollow" className="text-birincil underline">
                            [İlanı gör]
                          </a>
                        ) : "—"}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <RoiVePaylasim sonuc={sonuc} ornek={ornek} />

      {bilgiKaynaklari && bilgiKaynaklari.length > 0 && (
        <section className="yb-report-card">
          <h2 className="text-lg font-semibold text-metin-birincil">Bu rapordaki bilgiler nereden geliyor?</h2>
          <ul className="mt-3 space-y-2 text-sm">
            {bilgiKaynaklari.map((k) => (
              <li key={k.alan} className="flex flex-wrap items-baseline gap-2">
                <span className="rounded-full bg-arkaplan-acik px-2 py-0.5 text-xs font-semibold text-metin-birincil">{KAYNAK_ROZET[k.kaynak] || k.kaynak}</span>
                <span className="font-medium text-metin-birincil">{k.alan.replace("adil fiyat ve tavsiye fiyat", "adil fiyat ve son teklif")}:</span>
                <span className="text-metin-ikincil">{k.aciklama}</span>
              </li>
            ))}
          </ul>
        </section>
      )}

      {!ornek && <div className="flex flex-wrap items-center justify-between gap-3">
        <span className="text-sm text-metin-ikincil">{sonuc.kredi.dusulen} kredi kullanıldı • Kalan: {sonuc.kredi.kalan}</span>
        <div className="flex gap-2">
          {onYeni && <button type="button" onClick={onYeni} className="rounded-lg bg-birincil px-4 py-2 text-sm font-semibold text-white">Yeni analiz</button>}
        </div>
      </div>}
    </div>
  );
}

type Getiri = NonNullable<ValuationResult["getiri"]>;

/** Araç enflasyonuna göre 6 aylık ve yıllık değer ve kazanç (09.11.2026). Oran girilmemişse hiç gösterilmez. */
function GetiriKarti({ getiri }: { getiri: Getiri }) {
  const aylik = getiri.aylikEnflasyonYuzde;
  const altiAylik = getiri.altiAylikEnflasyonYuzde ?? Math.round(((1 + aylik / 100) ** 6 - 1) * 1000) / 10;
  const isaretli = (n: number) => (n >= 0 ? "+" : "−") + tl(Math.abs(n));
  return (
    <section id="enflasyon" className="yb-report-card yb-inflation" aria-label="Enflasyona göre değer tahmini">
      <h2><Ikon ad="yukselis" />Enflasyona göre değer tahmini</h2>
      <p className="yb-inflation-hint">Aracı son teklif fiyatınızdan ({tl(getiri.alisFiyati)}) alırsanız araç enflasyonuna göre tahmini değeri ve alış fiyatınıza göre değer artışı.</p>
      <dl className="yb-inflation-rates">
        <div><dt>6 aylık araç enflasyonu</dt><dd>{yuzde(altiAylik)}</dd></div>
        <div><dt>Yıllık araç enflasyonu</dt><dd>{yuzde(getiri.yillikEnflasyonYuzde)}</dd></div>
        <div><dt>Aylık</dt><dd>{yuzde(aylik)}</dd></div>
      </dl>
      <div className="yb-inflation-horizons">
        {[getiri.altiAy, getiri.birYil].map((h) => (
          <div key={h.ay} data-horizon={h.ay}>
            <p className="yb-inflation-when">{h.ay === 6 ? "6 ay sonra" : "1 yıl sonra"}</p>
            <dl>
              <div><dt>Tahmini değer</dt><dd className="yb-inflation-value">{tl(h.tahminiDeger)}</dd></div>
              <div><dt>Tahmini değer artışı</dt><dd className={h.getiriTl >= 0 ? "yb-inflation-gain" : "yb-inflation-loss"}>
                {isaretli(h.getiriTl)}{h.getiriYuzde != null && <span> ({yuzde(h.getiriYuzde)})</span>}
              </dd></div>
            </dl>
            {h.alimKazanciTl != null && h.enflasyonKazanciTl != null && (
              <p className="yb-inflation-split">{h.alimKazanciTl >= 0 ? "Piyasa altı alım avantajı" : "Piyasa üstü alım farkı"} {isaretli(h.alimKazanciTl)} · Enflasyon etkisi {isaretli(h.enflasyonKazanciTl)}</p>
            )}
          </div>
        ))}
      </div>
      <p className="yb-inflation-note">
        {[getiri.kaynak, getiri.gecerlilikTarihi?.split("T")[0].split("-").reverse().join(".")].filter(Boolean).join(" · ")}{getiri.kaynak || getiri.gecerlilikTarihi ? ". " : ""}{getiri.aciklama?.replace("tavsiye alım fiyatına göre", "son teklif fiyatına göre")}{" "}
        Tutarlar enflasyon etkisini içeren nominal değerlerdir; enflasyondan arındırılmış gerçek kazanç değildir.
      </p>
    </section>
  );
}

type SahipOlma = NonNullable<ValuationResult["sahipOlmaMaliyeti"]>;

function aralikTl(entry?: { min: number; max: number } | null): string | null {
  if (!entry || !Number.isFinite(entry.min) || !Number.isFinite(entry.max)) return null;
  const fmt = (n: number) => new Intl.NumberFormat("tr-TR", { maximumFractionDigits: 0 }).format(n);
  return entry.min === entry.max ? `${fmt(entry.min)} TL` : `${fmt(entry.min)} – ${fmt(entry.max)} TL`;
}

function SahipOlmaMaliyetiKarti({ maliyet }: { maliyet: SahipOlma }) {
  const mtvTutar = aralikTl(maliyet.mtv);
  const yakitTutar = aralikTl(maliyet.yakit);
  // Tek kalem varken toplam aynı rakamı tekrar eder; yalnız iki kalem gösterilince çizilir.
  const kalemSayisi = [maliyet.mtv, maliyet.yakit].filter((k) => aralikTl(k)).length;
  const toplamTutar = kalemSayisi > 1 ? aralikTl(maliyet.toplam) : null;
  const satirlar: { kalem: string; tutar: string; not?: string }[] = [];
  const kaynaklar: string[] = [];
  if (maliyet.mtv && mtvTutar) {
    satirlar.push({ kalem: "MTV (yıllık motorlu taşıtlar vergisi)", tutar: mtvTutar, not: maliyet.mtv.not });
    const u = guvenliWebAdresi(maliyet.mtv.kaynakUrl);
    if (u) kaynaklar.push(u);
  }
  if (maliyet.yakit && yakitTutar) {
    const km = new Intl.NumberFormat("tr-TR").format(maliyet.yakit.yillikKm ?? 15000);
    const tuk = String(maliyet.yakit.tuketim ?? "").replace(".", ",");
    const fiy = String(maliyet.yakit.birimFiyat ?? "").replace(".", ",");
    const not = `${km} km × ${tuk} ${maliyet.yakit.birim || ""} × ${fiy} ${maliyet.yakit.fiyatBirim || ""}${maliyet.yakit.fiyatTarihi ? ` (${maliyet.yakit.fiyatTarihi})` : ""}`;
    satirlar.push({ kalem: "Yıllık yakıt gideri", tutar: yakitTutar, not });
    const u = guvenliWebAdresi(maliyet.yakit.kaynakUrl);
    if (u) kaynaklar.push(u);
  }
  if (satirlar.length === 0) return null;

  return (
    <section className="yb-report-card" aria-label="Alırsanız yıllık sabit giderler">
      <h2 className="text-lg font-semibold text-metin-birincil"><Ikon ad="grafik" />Alırsanız yıllık sabit giderler</h2>
      <div className="mt-3 overflow-x-auto">
        <table className="w-full text-sm">
          <tbody>
            {satirlar.map((s) => (
              <tr key={s.kalem} className="border-t border-kenarlik-acik">
                <td className="py-2 pr-2 font-medium text-metin-birincil">
                  {s.kalem}
                  {s.not && <span className="block text-xs font-normal text-metin-ikincil">{s.not}</span>}
                </td>
                <td className="whitespace-nowrap py-2 pl-2 text-right font-semibold text-metin-birincil">{s.tutar}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {toplamTutar && (
        <p className="yb-market-position-note mt-3">
          {maliyet.toplam?.etiket || "Yaklaşık yıllık toplam"}: {toplamTutar}
        </p>
      )}
      <p className="mt-2 text-xs text-metin-ikincil">
        {[maliyet.mtv?.kaynak && `MTV: ${maliyet.mtv.kaynak}`, maliyet.yakit?.fiyatNotu && `Yakıt: ${maliyet.yakit.fiyatNotu}`].filter(Boolean).join(" · ")}
      </p>
      {kaynaklar.length > 0 && (
        <div className="mt-1 flex flex-wrap gap-x-2 text-xs">
          {kaynaklar.map((u, i) => (
            <a key={`${u}-${i}`} href={u} target="_blank" rel="noopener noreferrer nofollow" className="text-birincil underline">
              [Kaynak {i + 1}]
            </a>
          ))}
        </div>
      )}
    </section>
  );
}

const KONUM_KISA: Record<string, string> = {
  altinda: "Piyasanın altında",
  uyumlu: "Piyasayla uyumlu",
  ustunde: "Piyasanın üstünde",
};

/** Modül 8: Rapor ücreti indirimi ROI kutusu (yalnız ekspertiz aktifken) ve kişisel verisiz paylaşım özeti. */
function RoiVePaylasim({ sonuc, ornek }: { sonuc: ValuationResult; ornek: boolean }) {
  const { arac, degerleme, ozet, pazarlikPlani: plan, rapor } = sonuc;
  // İndirim durumu analiz cevabında yok; ayrı uç noktadan okunur (04.12.2026: kutu sitede hiç görünmüyordu).
  const [okunanIndirim, setOkunanIndirim] = useState<{ aktif: boolean; tutarTl: number } | null>(null);
  useEffect(() => {
    if (ornek || sonuc.raporIndirimi) return;
    let iptal = false;
    getValuationDiscountStatus().then((d) => { if (!iptal) setOkunanIndirim(d); }).catch(() => {});
    return () => { iptal = true; };
  }, [ornek, sonuc.raporIndirimi]);
  const raporIndirimi = sonuc.raporIndirimi ?? okunanIndirim;
  const piyasaDegeri = piyasaDegeriHesapla(degerleme);
  const sonTeklif = plan?.sonTeklif ?? plan?.hedefFiyat ?? degerleme.tavsiyeFiyat;
  const fmt = (n?: number | null) => n == null ? "-" : new Intl.NumberFormat("tr-TR", { maximumFractionDigits: 0 }).format(n);
  const konumKisa = ozet?.piyasaKonumu?.durum ? KONUM_KISA[ozet.piyasaKonumu.durum] : "";
  const satirlar = [
    `${arac.yil} ${arac.marka} ${arac.model}${arac.paket ? ` ${arac.paket}` : ""} · ${fmt(arac.km)} km`,
    `İlan: ${fmt(arac.ilanFiyati)} TL · YerimeBak piyasa değeri: ${fmt(piyasaDegeri)} TL`,
    ...(konumKisa ? [konumKisa] : []),
    ...(sonTeklif ? [`Son teklif önerisi: ${fmt(sonTeklif)} TL`] : []),
    "YerimeBak Araç Değerleme Raporu ile analiz edildi",
  ];
  const paylasimMetni = satirlar.join("\n");

  const indirimGoster = !ornek && Boolean(raporIndirimi?.aktif && raporIndirimi.tutarTl > 0 && plan);
  let kazancStr = "";
  if (indirimGoster && plan) {
    const low = Math.max(0, plan.beklenenKazanc?.min ?? (arac.ilanFiyati - (plan.sonTeklif ?? plan.hedefFiyat)));
    const high = Math.max(0, plan.beklenenKazanc?.max ?? (arac.ilanFiyati - plan.acilisTeklifi));
    const lo = Math.min(low, high);
    const hi = Math.max(low, high);
    kazancStr = lo === hi ? `${fmt(lo)} TL` : `${fmt(lo)} – ${fmt(hi)} TL`;
  }

  return (
    <>
      {indirimGoster && raporIndirimi && (
        <section className="yb-report-card" aria-label="Rapor ücreti indirimi">
          <h2 className="text-lg font-semibold text-metin-birincil"><Ikon ad="kalkan" />Rapor ücreti indirimi</h2>
          <p className="mt-2 text-sm text-metin-birincil">
            Bu rapor için ödediğiniz <strong>{fmt(raporIndirimi.tutarTl)} TL</strong> karşılığında pazarlık planıyla{" "}
            <strong>{kazancStr}</strong> tasarruf potansiyeli elde ettiniz. Aracı almaya karar verirseniz bu rapor
            numarasıyla (<strong>{rapor?.report_no || ""}</strong>) YerimeBak Yerinde Ekspertiz&apos;de{" "}
            <strong>{fmt(raporIndirimi.tutarTl)} TL</strong> rapor ücretinizi faturanızdan düşüyoruz.
          </p>
          <Link href={ekspertizTalepAdresi(arac, rapor?.report_no)} className="mt-3 inline-block rounded-lg bg-birincil px-4 py-2 text-xs font-semibold text-white">
            Bu raporla yerinde ekspertiz
          </Link>
        </section>
      )}
      <section className="yb-report-card" aria-label="Paylaşım özeti">
        <h2 className="text-lg font-semibold text-metin-birincil"><Ikon ad="mesaj" />Paylaşım özeti</h2>
        <pre className="mt-3 whitespace-pre-wrap rounded-lg bg-arkaplan-acik p-4 font-sans text-sm text-metin-birincil">{paylasimMetni}</pre>
        <div className="mt-3">
          <a
            href={`https://wa.me/?text=${encodeURIComponent(paylasimMetni)}`}
            target="_blank"
            rel="noopener noreferrer"
            className="yb-report-share inline-block rounded-lg px-3 py-1.5 text-xs font-semibold"
          >
            WhatsApp&apos;ta paylaş
          </a>
        </div>
      </section>
    </>
  );
}
