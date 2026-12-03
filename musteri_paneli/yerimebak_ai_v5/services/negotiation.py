# -*- coding: utf-8 -*-
"""
Kanita dayali pazarlik plani (Akilli Alici Raporu).

Rakamlar yapay zekadan degil, degerleme motorunun sonucundan kurallarla hesaplanir; satici
mesaji kalip metindir. Boylece her rapor tutarli, tekrar uretilebilir ve ek maliyetsizdir.

Girdi: ilan fiyati, adil fiyat araligi, tavsiye alim fiyati, piyasa referansi, bulgu kalemleri,
guven seviyesi. Cikti: acilis teklifi, hedef, ust sinir, adimlar, gerekceler, satici mesaji.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from yerimebak_ai_v5.core.ai.inspection_valuation import _round_price

# Acilis teklifi adil araligin altina en fazla bu oranda iner (saticiyi kirmamak icin)
OPENING_FLOOR_RATIO = 0.95
# Ilan fiyatina gore acilis indirimi ust siniri
OPENING_MAX_DISCOUNT = 0.10


def _tl(value: Optional[float]) -> str:
    if value is None:
        return "-"
    return f"{int(round(value)):,} TL".replace(",", ".")


def _yaklasik(value: Optional[float]) -> str:
    """Müşteri/satıcı metinlerinde tutar bine yuvarlanır ("yaklaşık 58.000 TL"); tablolarda kesin rakam kalır."""
    if value is None:
        return "-"
    return _tl(round(float(value), -3))


# Kullanıcı kararı (07.11.2026): müşterinin ödeyeceği son fiyat (üst sınır) ilan fiyatının en az bu kadar altında.
# Amaç müşteriye her raporda somut bir kazanç bırakmak; açılış ve hedef de bunun altında kalır.
MIN_KAZANC_TL = 10_000


def _asagi_yuvarla(value: float) -> int:
    """Üst sınır aşağı yuvarlanır: yakına yuvarlama 10.000 TL'lik kazancı eritmesin."""
    step = 5_000 if value >= 1_000_000 else 1_000 if value >= 100_000 else 500
    return int(value // step * step)


# Ilan hesaplanan degerin bu oranda altindaysa uyari sertlesir (gizli kusur / kapora dolandiriciligi).
DUSUK_FIYAT_SERT_YUZDE = 10.0


def dusuk_fiyat_yuzdesi(price: float, deger: Optional[float], alt_sinir: Optional[float]) -> Optional[float]:
    """İlan, hesaplanan değerin (bildirilen hasar düşülmüş) yüzde kaç altında; yalnız adil aralığın altındaysa.

    Kullanıcı kararı (07.11.2026, BYD Seal U denemesi): uyarı ve "piyasanın altında" yargısı raporun kendi
    hesaplanan değerine göre verilir. Eskiden ilanların düz ortalamasına bakılıyor; ilan hesaplanan değerin
    %0,9 üstündeyken "fiyat piyasanın altında, kusur gizleniyor olabilir" deniyordu."""
    try:
        price, deger = float(price or 0), float(deger or 0)
        alt = float(alt_sinir) if alt_sinir else deger
    except (TypeError, ValueError):
        return None
    if price <= 0 or deger <= 0 or price >= alt or price >= deger:
        return None
    return (1 - price / deger) * 100


def dusuk_fiyat_uyarisi(price: float, deger: Optional[float], alt_sinir: Optional[float]) -> Optional[str]:
    """İlan adil aralığın altındaysa: satıcı bir kusuru belirtmemiş olabilir (kullanıcı kararı).

    Hesaplanan değer bildirilen hasarı zaten düşer: düşük fiyatın nedeni beyan edilmişse (Chery Tiggo, 03.11.2026)
    ilan aralığın altına düşmez ve uyarı verilmez."""
    yuzde = dusuk_fiyat_yuzdesi(price, deger, alt_sinir)
    if yuzde is None:
        return None
    oran = f"%{yuzde:.1f}".replace(".", ",")
    giris = f"İlan fiyatı, bildirilen hasar hesaba katıldıktan sonra bile aracın hesaplanan değerinin {oran} altında."
    if yuzde >= DUSUK_FIYAT_SERT_YUZDE:
        return (f"{giris} Bu kadar düşük fiyat; gizlenmiş bir hasara, arızaya, ağır hasar kaydına ya da ilan "
                "dolandırıcılığına işaret edebilir. Satıcıyla konuşup fiyatın neden düşük olduğunu öğrenin, aracı görmeden "
                "kesinlikle kapora göndermeyin ve satın almadan önce aracı yerinde inceletin.")
    return (f"{giris} Bu bir fırsat olabilir, ama satıcı araçtaki bir kusuru (hasar, arıza, yaklaşan bakım) "
            "belirtmemiş olabilir. Satıcıyla konuşup fiyatın neden düşük olduğunu öğrenin ya da satın almadan önce "
            "aracı yerinde inceletin.")


def _evidence(reference: Dict[str, Any], price: float, year: Optional[int], limit: int = 3) -> List[Dict[str, Any]]:
    """Pazarlikta saticiya gosterilecek en ucuz benzer ilanlar (yalnizca kaynak linki olanlar).

    Saticiya ancak ilanindan ucuz ve en az ayni model yilindaki ilan gosterilir: daha eski yilin
    dogal olarak dusuk fiyati 'bakin daha ucuzu var' kaniti olmaz, alicinin elini zayiflatir."""
    samples = [s for s in reference.get("samples") or []
               if s.get("price") and str(s.get("url") or "").startswith(("http://", "https://"))
               and s["price"] < price and not (year and s.get("year") and s["year"] < year)]
    samples.sort(key=lambda s: s["price"])
    return [{"site": s.get("site"), "url": s.get("url"), "fiyat": s.get("price"),
             "km": s.get("km"), "yil": s.get("year")} for s in samples[:limit]]


def _satici_mesaji(vehicle_title: str, year: Optional[int], km: Optional[int], acilis: float,
                   hasarli: bool = False) -> str:
    """Satıcıya gönderilecek mesaj: samimi, ciddi alıcı tonu, tek net rakam (kullanıcı metni, 09.11.2026).

    Gerekçe listesi ve piyasa rakamı yazılmaz; satıcıyı savunmaya iten "şu ilan daha ucuz" dili yerine
    "piyasaya baktım, net rakamım bu" denir. Yıl/km yalnız aracın kendi bilgisidir (emsal ortalaması değil)."""
    ad = re.sub(r"^\s*\d{4}\s+", "", vehicle_title or "").strip() or "araç"
    ozellik = []
    if year:
        ozellik.append(f"{int(year)} model")
    if km:
        ozellik.append(f"{int(km):,} km".replace(",", "."))
    giris = f"Merhaba, {ad} ilanınızı gördüm. Araç hoşuma gitti, açıkçası ciddi olarak düşünüyorum."
    if len(ozellik) == 2:
        giris += f" Özellikle {' ve '.join(ozellik)} olması benim aradığım özellikler."
    elif ozellik:
        giris += f" Özellikle {ozellik[0]} olması benim için önemli."
    # Gerekçe başka ilan değil (satıcıyı kızdırır, 03.12.2026): emsal/yıl/km karşılaştırması + nakit/hızlı ödeme + masraflar.
    bakis = (" İlandaki boya/değişen bilgisini de hesaba kattım." if hasarli else "")
    teklif = (f"Benzer ilanları ve aracın yıl/km durumunu karşılaştırdım; ödemeyi nakit ve hızlı yapabilirim, kredi "
              f"ya da takas beklemeniz gerekmez. Ekspertiz, noter/devir ve ilk bakım masrafları da bana ait olacak; "
              f"bunları hesaba katarak size direkt net bir rakam söylemek istedim.{bakis} {_tl(acilis)} civarında "
              f"anlaşabilirsek gelip aracı görürüm, ekspertizini yaptırırım. Her şey söylendiği gibiyse uzatmadan alım "
              f"tarafında ilerlemek isterim.")
    kapanis = "Sizin açınızdan da uygunsa konuşalım, belki ortak bir noktada buluşuruz."
    return "\n\n".join([giris, teklif, kapanis])


def build_plan(
    *, price: float, fair_min: Optional[float], fair_max: Optional[float], recommended: float,
    reference: Dict[str, Any], kalemler: List[Dict[str, Any]], confidence_level: str,
    vehicle_title: str, vehicle_year: Optional[int] = None, vehicle_km: Optional[int] = None,
    value: Optional[float] = None,
) -> Dict[str, Any]:
    """Pazarlik plani. Fiyat zaten adil araligin altindaysa pazarlik payi kucuk tutulur."""
    price = float(price)
    lo = float(fair_min or recommended)
    hi = float(fair_max or recommended)
    median = reference.get("market_median_price")
    median = float(median) if median and float(median) > 0 else None
    # Kaynak (manuel piyasa, yapay zekâ tahmini) referans yılı olarak emsallerin medyan yılını taşıyabilir;
    # satıcıya eski yıllı ilan "kanıt" diye gösterilmesin diye aracın kendi yılı esas alınır.
    year = vehicle_year or reference.get("reference_median_year") or None
    car_km = vehicle_km or reference.get("reference_median_km") or None
    # Ilan, hesaplanan degerin ya da benzer ilanlarin ortasinin altindaysa pazarlik payi kucuktur:
    # hedef yine de ilan fiyatinin altinda kalir (hedef = ilan fiyati, pazarlik degildir).
    # Benzer ilanların ortası hasarsız araçlardır: bildirilen hasarın etkisi düşülmeden karşılaştırılmaz
    # (Chery: hasarlı ilan "ortanın altında" sanılıp hedef = üst sınır = adil aralık tavanı çıkıyordu).
    # Tek ölçü: raporun hesaplanan değeri (bildirilen hasar düşülmüş). Benzer ilanların ortasıyla ayrıca
    # karşılaştırmak "piyasayla uyumlu" denen ilana "piyasanın altında" dedirtiyordu (BYD, 07.11.2026).
    deger = float(value) if value else float(recommended)
    piyasa_alti = price <= deger

    if price <= lo:
        durum = "fiyat_uygun"
        hedef = _round_price(price * 0.985)
        acilis = _round_price(price * 0.97)
    elif piyasa_alti:
        durum = "kucuk_pay"
        hedef = _round_price(price * 0.975)
        acilis = _round_price(price * 0.95)
    else:
        durum = "pazarlik_payi_var" if price > hi else "kucuk_pay"
        hedef = _round_price(min(recommended, price))
        # Adil aralıktaki ilanda açılış ilanın en fazla %7 altı: satıcıyı kırmadan pazarlık başlar
        # (aralığın üstündeki ilanda %10'a kadar).
        indirim = OPENING_MAX_DISCOUNT if price > hi else 0.05
        acilis = max(lo * OPENING_FLOOR_RATIO, min(recommended * 0.97, price * (1 - indirim)))
        if price <= hi:
            acilis = max(acilis, price * 0.93)
        acilis = _round_price(acilis)
    # Tavsiye alım fiyatı = pazarlık hedefi: hedef tavsiyeyi hiçbir dalda geçmez (BYD: tavsiye 2.015.000,
    # hedef 2.045.000 çıkıyordu).
    hedef = min(hedef, _round_price(recommended))
    ust = min(price, hi, median if median is not None else float("inf"))
    ust = min(ust, _asagi_yuvarla(price - MIN_KAZANC_TL))
    hedef = min(hedef, ust)
    if hedef >= price:
        hedef = min(ust, _round_price(price * 0.975))
    # Üst sınır ilan fiyatının altındaysa (pazarlık payı var) hedef üst sınıra eşit olmaz: az emsalde benzer ilan
    # ortası tavsiye fiyatının altına düşünce hedef = üst sınır = 825.000 çıkıyordu (018 değişmez testi).
    if price > ust and hedef >= ust:
        hedef = _round_price(ust * 0.98)
    acilis = min(acilis, hedef)
    if acilis >= hedef and hedef > 0:
        acilis = min(acilis, _round_price(hedef * 0.975))
    potansiyel = max(0, int(round(price - hedef)))

    gerekceler: List[str] = []
    # Benzer ilanlarin ortasi ilandan yuksekse bu bilgi saticinin isine yarar; saticiya gerekce yapilmaz.
    # Üst sınır müşteriye gösterilmez (03.12.2026); orta fiyat gerekçesi aşağıda ayrıca yazılır.
    if price > hi:
        gerekceler.append(f"İlan fiyatı ({_tl(price)}) adil aralığın üst sınırından ({_tl(hi)}) {_tl(price - hi)} yüksek.")
    if reference.get("count") and median is not None and median < price:
        gerekceler.append(f"Benzer {reference['count']} ilanın orta fiyatı (bu araca göre düzeltilmiş) "
                          f"{_tl(median)}.")
    ayni_yil = [s for s in reference.get("samples") or []
                if s.get("price") and (not year or not s.get("year") or s["year"] >= year)]
    # "N benzer ilan X'ten başlıyor" gerekçesi kaldırıldı (03.12.2026): satıcıyı kızdıran zayıf argüman ve
    # sayfada iki kez tekrarlanıyordu. Ucuz benzer ilanlar kanitIlanlar ile tabloda kalır.
    km_list = [s["km"] for s in ayni_yil if s.get("km")]
    if car_km and len(km_list) >= 2:
        ort_km = sum(km_list) / len(km_list)
        if car_km > ort_km * 1.15:
            gerekceler.append(f"Aracın kilometresi ({int(car_km):,} km) benzer ilanların ortalamasının "
                              f"({int(round(ort_km, -3)):,} km) üzerinde.".replace(",", "."))
    for k in sorted(kalemler, key=lambda k: k.get("tutar") or 0, reverse=True)[:3]:
        if (k.get("tutar") or 0) > 0:
            kalem_durumu = str(k.get('durum') or '')
            kalem = (f"{k.get('baslik')} {kalem_durumu}" if any(c.isdigit() for c in kalem_durumu)
                     else f"{k.get('baslik')} ({kalem_durumu.replace('I', 'ı').replace('İ', 'i').lower()})")
            gerekceler.append(f"{kalem} değeri yaklaşık {_yaklasik(k.get('tutar'))} düşürüyor.")

    kanitlar = _evidence(reference, price, year)

    if durum == "fiyat_uygun":
        adimlar = [
            "Fiyat zaten adil aralığın altında; pazarlık payı sınırlı.",
            f"Küçük bir indirim isteyin: {_tl(acilis)} ile açın.",
            f"Son teklifiniz {_tl(hedef)}: bunun üstüne çıkmayın.",
            "Son fiyatı ekspertiz sonucuna bağlayın: hızlı davranın ama ödeme yapmadan önce aracı yerinde inceletin.",
        ]
    elif piyasa_alti:
        adimlar = [
            "İlan fiyatı aracın hesaplanan değerinin altında; pazarlık payı sınırlı. Fazla zorlamak aracı kaçırmanıza neden olabilir.",
            f"{_tl(acilis)} ile açın.",
            f"Son teklifiniz {_tl(hedef)}: bunun üstüne çıkmayın.",
            "Son fiyatı ekspertiz sonucuna bağlayın: incelemede beyan dışı hasar çıkarsa fiyat yeniden konuşulur.",
        ]
    else:
        adimlar = [
            f"{_tl(acilis)} teklifiyle açın; nakit ve hızlı ödeme yapabileceğinizi söyleyin.",
            "Karşı teklif gelirse bakım ve hasar gerekçelerinizi sakin bir dille paylaşın.",
            f"Son teklifiniz {_tl(hedef)}: masadan kalkma sınırınız budur, bunun üstüne çıkmayın.",
            "Son fiyatı ekspertiz sonucuna bağlayın: incelemede beyan dışı hasar çıkarsa fiyat yeniden konuşulur.",
        ]

    mesaj = _satici_mesaji(vehicle_title, vehicle_year, vehicle_km, acilis,
                           hasarli=any((k.get("tutar") or 0) > 0 for k in kalemler))

    uyari = None
    if confidence_level == "dusuk":
        uyari = "Piyasa verisi sınırlı: rakamları yön gösterici kullanın, kesin fiyat olarak sunmayın."
    ref_median = reference.get("market_median_price")
    if ref_median and price > ref_median * 1.12:
        not_ = ("İlan fiyatı benzer ilanların belirgin şekilde üstünde. Fark yeni kasa, motor gücü, donanım veya "
                "garantiden kaynaklanıyor olabilir; teklif vermeden önce satıcıdan nedenini isteyin.")
        uyari = f"{uyari} {not_}" if uyari else not_
    dusuk = dusuk_fiyat_uyarisi(price, deger, lo)
    if dusuk:
        uyari = f"{dusuk} {uyari}" if uyari else dusuk

    return {
        "durum": durum,
        "acilisTeklifi": acilis,
        "hedefFiyat": hedef,
        "ustSinir": ust,
        "potansiyelKazanc": potansiyel,
        # İki basamaklı pazarlık (03.12.2026): son teklif = hedef; üst sınır JSON'da kalır, gösterilmez.
        "sonTeklif": hedef,
        "beklenenKazanc": {"min": potansiyel, "max": max(0, int(round(price - acilis)))},
        "adimlar": adimlar,
        "gerekceler": gerekceler[:4],
        "kanitIlanlar": kanitlar,
        "saticiMesaji": mesaj,
        "uyari": uyari,
    }
