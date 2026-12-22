/**
 * Tek dokunuşla ilan aktarma: müşteri KENDİ tarayıcısında açtığı ilan sayfasında yer imine dokunur,
 * sayfanın yazısı değerleme formuna taşınır. Sunucu ilan sitesine istek atmaz.
 * Veri adresin # kısmında gider (sunucuya ve erişim günlüklerine yazılmaz).
 */
export const METIN_SINIRI = 60_000;
const ANAHTAR = "yb-ilan-aktarma";

export interface AktarilanIlan { link: string; metin: string }

/** İlan sayfasında çalışacak yer imi kodu. */
export function yerImiKodu(siteKoku: string): string {
  // "#" yer imi adresini bölebilir; kodda \\x23 olarak yazılır.
  const hedef = JSON.stringify(`${siteKoku}/arac-analiz#ilan=`).replace("#", "\\x23");
  return "javascript:(function(){" +
    "if(!/(^|\\.)(sahibinden|arabam)\\.com$/.test(location.hostname)){alert('Önce Sahibinden ya da arabam.com ilan sayfasını açın.');return}" +
    `var d=encodeURIComponent(JSON.stringify({u:location.href,t:document.body.innerText.slice(0,${METIN_SINIRI})}));` +
    `var h=${hedef}+d;if(!window.open(h,'_blank'))location.href=h})()`;
}

/** "#ilan=..." parçasını çözer; yalnız Sahibinden/arabam adresi kabul edilir. */
export function aktarimiCoz(hash: string): AktarilanIlan | null {
  if (!hash.startsWith("#ilan=")) return null;
  try {
    const veri = JSON.parse(decodeURIComponent(hash.slice(6)));
    const adres = new URL(String(veri.u));
    if (!/(^|\.)(sahibinden|arabam)\.com$/.test(adres.hostname)) return null;
    const metin = String(veri.t || "").trim().slice(0, METIN_SINIRI);
    return metin ? { link: adres.origin + adres.pathname, metin } : null;
  } catch {
    return null;
  }
}

/** Giriş yapılmamışsa ilan kaybolmasın: sekme kapanana kadar saklanır. */
export function aktarimiSakla(): void {
  const veri = aktarimiCoz(window.location.hash);
  if (!veri) return;
  window.sessionStorage.setItem(ANAHTAR, JSON.stringify(veri));
  window.history.replaceState(null, "", window.location.pathname + window.location.search);
}

export function aktarimiAl(): AktarilanIlan | null {
  const ham = window.sessionStorage.getItem(ANAHTAR);
  if (!ham) return null;
  window.sessionStorage.removeItem(ANAHTAR);
  return JSON.parse(ham) as AktarilanIlan;
}
