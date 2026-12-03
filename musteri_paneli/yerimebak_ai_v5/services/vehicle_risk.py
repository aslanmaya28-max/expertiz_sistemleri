"""Akıllı Alıcı için kaynaklı model riskleri ve kurallı alıcı kontrol listeleri.

get_model_risks -> {riskler, kullaniciSikayetleri, bulunamadi, scope}. Araç alanları mevcut servislerle
aynıdır: brand, model, year, package, fuel, transmission, km (engine isteğe bağlı).
Önbellek yalnız model bilgisini tutar; bakım/sorular güncel araçla ayrıca üretilir.
Anahtar terim denetimi bir iddianın doğruluk garantisi değildir; sonuçlar servis
kaydı ve şasi numarasıyla doğrulanması gereken kontrol başlıklarıdır.
"""
from __future__ import annotations

import hashlib
import json
import logging
import math
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor, wait
from datetime import datetime
from urllib.parse import unquote, urlsplit

import httpx

from yerimebak_ai_v5.services import web_market_reference as wmr
from yerimebak_ai_v5.services.llm_json import oku
from yerimebak_ai_v5.services.web_market_reference import fold, _displacements
from yerimebak_ai_v5.services import risk_evidence, risk_cost_search, risk_sources, model_aliases


# İlk değer, çıktı ve tekilleştirme anahtarıdır. Eş anlamlılar kaynakta aranır.
logger = logging.getLogger(__name__)

_TOPICS = {
    "triger": ("triger", "timing belt"),
    "zincir": ("zincir", "timing chain"),
    "mekatronik": ("mekatronik", "mechatronic"),
    "sanziman": ("şanzıman", "transmission", "gearbox", "DSG", "DCT", "EDC", "CVT"),
    "debriyaj": ("debriyaj", "clutch"),
    "volan": ("volan", "çift kütle", "dual mass"),
    "dpf": ("dpf", "partikül"),
    "egr": ("egr",),
    "enjektor": ("enjektör", "injector"),
    "turbo": ("turbo",),
    "fren": ("fren", "brake"),
    "aku": ("akü", "battery", "batarya"),
    "lastik": ("lastik", "tyre", "tire"),
    "yag": ("yağ tüketimi", "oil consumption", "yağ kaçağı", "oil leak"),
    "sogutma": ("soğutma", "devirdaim", "coolant", "water pump"),
    "adblue": ("adblue",),
    "yakit_pompasi": ("yakıt pompası", "enjektör pompası", "fuel pump"),
    "yag_pompasi": ("yağ pompası", "oil pump"),
    "motor": ("motor arızası", "motor yağı", "engine failure", "engine oil"),
    "egzoz": ("egzoz", "exhaust"),
    "buji": ("buji", "kızdırma bujisi", "spark plug", "glow plug"),
    "atesleme": ("ateşleme bobini", "ignition coil"),
    "suspansiyon": ("süspansiyon", "amortisör", "suspension"),
    "sensor": ("sensör", "sensor"),
    "adas": ("adas", "şerit takip", "adaptif hız", "lane assist"),
    "elektronik_unite": ("elektronik ünite", "elektronik aksam", "elektrik tesisatı", "ecu", "kontrol ünitesi"),
    "multimedya": ("multimedya", "infotainment"),
    "anahtarsiz": ("anahtarsız", "keyless"),
    "gosterge": ("gösterge", "instrument cluster"),
    "trim": ("trim", "iç trim sesi", "tıkırtı"),
    "far_bugusu": ("far buğusu", "far buğu", "headlight condensation"),
    "kaplama": ("kaplama", "döşeme", "boya soyulması"),
    "kasa": ("kapı hizası", "bagaj hizası", "kapı/bagaj hizası", "şasi", "paslan", "paslı", "pas"),
    "geri_cagirma": ("geri çağırma", "recall", "servis bülteni", "service bulletin"),
    # Kullanıcı şikâyetlerinde sık geçen belirtiler (Sonar araması, 02.11.2026)
    "ariza_lambasi": ("arıza lambası", "arıza ışığı", "check engine"),
    "guc_kaybi": ("güç düşmesi", "güç kaybı", "çekiş kaybı", "nefes kesilmesi", "limp mode"),
    "titreme": ("titreme", "sarsıntı", "vibration"),
    "rot": ("rot başı", "rot kolu", "salıncak"),
    "aks": ("aks", "cv joint"),
    "direksiyon": ("direksiyon", "steering"),
    "kaporta": ("kaput", "kaporta", "çamurluk", "tampon"),
}
_OFFICIAL = {
    "seat": ("seat.com", "seat.com.tr"), "volkswagen": ("volkswagen.com", "volkswagen.com.tr"),
    "vw": ("volkswagen.com", "volkswagen.com.tr"), "skoda": ("skoda-auto.com", "skoda.com.tr"),
    "audi": ("audi.com", "audi.com.tr"), "ford": ("ford.com", "ford.com.tr"),
    "toyota": ("toyota.com", "toyota.com.tr", "toyota-europe.com"),
    "renault": ("renault.com", "renault.com.tr"), "bmw": ("bmw.com", "bmw.com.tr"),
    "mercedes-benz": ("mercedes-benz.com", "mercedes-benz.com.tr"),
    "peugeot": ("peugeot.com", "peugeot.com.tr"), "citroen": ("citroen.com", "citroen.com.tr"),
    "fiat": ("fiat.com", "fiat.com.tr"), "honda": ("honda.com", "honda.com.tr"),
    "hyundai": ("hyundai.com",), "kia": ("kia.com",), "opel": ("opel.com", "opel.com.tr"),
}
_AUTHORITIES = ("nhtsa.gov", "gov.uk", "ec.europa.eu", "kba.de")
_FAMILIES = {"tsi", "tdi", "tfsi", "dci", "tce", "hdi", "puretech", "ecoboost", "tdci"}
_TECHNICAL = ("whatcar.com", "adac.de", "rac.co.uk", "theaa.com", "autocar.co.uk")
_USER_SOURCES = ("sikayetvar.com", "donanimhaber.com", "technopat.net")
_COMPILATIONS = ("araclo.com",)
_BLOCKED = ("kronikmotor.com",)
_PROMPT = """Şu araç için motor/şanzıman sürümüne özgü bilinen sorunları,
geri çağırmaları/servis bültenlerini ve doğrulanacak büyük bakım kalemlerini bul: {vehicle}.
Üretici, resmi geri çağırma ve güvenilir teknik incelemeleri öncele. Forum iddiasını
kesin bilgi sayma. Aracın arızalı olduğunu veya bakımının yapılmadığını varsayma.
Her risk için en az iki bağımsız kaynak (farklı yayıncı) bul ve kaynaklar alanında ver.
Aynı yayıncının farklı sayfaları, kopyaları ve birbirini aktaran yazılar bağımsız değildir.
Verilen yerel ve yurt dışı model adlarını birlikte ara; yıl/kasa, motor ve şanzıman
aynı olmalı. Her kanıtta model, motor/şanzıman ve konu aynı cümlede geçsin.
İkinci kaynak yoksa uydurma; tek kaynaklı riski düşük güvenle döndür.
Yalnız kaynakta açıkça yazan motor, şanzıman, model yılı kapsamını ve TL maliyeti ver.
Belirli km/yaş için kesin değişim aralığı uydurma. Şasi numarasıyla kontrolü öner.
Sadece JSON: {{"riskler":[{{"baslik":"Triger seti", "aciklama":"",
"etkiledigi":"motor/şanzıman/yıl aralığı", "belirtiler":[], "kontrol":"",
"tahminiMaliyet":null, "kaynaklar":["https://..."], "guven":"dusuk", "uzmanDegerlendirmesi":{{"etiket":"kontrol","metin":"Tek cümle uzman yorumu"}}}}],
"kullaniciSikayetleri":[{{"baslik":"Triger sesi", "aciklama":"Kullanıcı beyanlarının kısa özeti",
"uzmanDegerlendirmesi":{{"etiket":"kontrol","metin":"Tek cümle uzman yorumu"}}, "kaynaklar":["https://..."]}}]}}.
tahminiMaliyet yalnız aynı bakım için açıkça TL verilmişse {{"min":0,"max":0}} olabilir.
Aynı aramada forum ve kullanıcı yorumlarında tekrarlanan şikâyetleri ayrıca
kullaniciSikayetleri listesine ekle. Her başlık tek konu olsun; en az iki farklı
alan adındaki kaynakta hem model adı hem konu açıkça geçsin. Kullanıcı beyanını
arıza teşhisi veya doğrulanmış sorun gibi sunma; şikâyetlere maliyet yazma.
Kullanıcı şikâyetlerinde herkese açık, dizine eklenen model sayfalarını tercih et:
araclo.com kronik sorun derlemeleri, sikayetvar.com, forum.donanimhaber.com,
technopat.net/sosyal ve arabalar.com.tr/blog. Yalnız kısa özet ve kaynak linki ver.
Her risk ve kullanıcı şikâyetine kategori ve onem ekle. kategori yalnız
mekanik_motor (motor, şanzıman, yakıt, soğutma, fren, süspansiyon), elektronik
(sensör, ADAS, multimedya, gösterge, anahtarsız giriş) veya trim_kasa
(trim sesi, far buğusu, kaplama, kapı/bagaj hizası, pas) olabilir.
onem yalnız yuksek, orta veya dusuk olabilir; büyük motor/şanzıman/triger,
turbo/pompa/soğutma masrafları yüksek; sensör/ADAS/süspansiyon orta;
trim, far buğusu ve multimedya donması düşük önemlidir. Yakıt türüne aykırı
parça veya sorun ekleme.
Her risk ve şikâyete uzmanDegerlendirmesi ekle: alıcıyı gereksiz korkutmadan bir oto ekspertiz
uzmanının tek cümlelik yorumu. etiket yalnız normal (bu motor/şanzıman tipinin doğal karakteristiği,
arıza değil; ör. 3 silindirli motorda rölanti titreşimi), kontrol (bakım/servis kaydıyla doğrulanmalı)
veya onemli (masraflı, mutlaka ekspertizde baktırılmalı). Emin değilsen kontrol yaz. normal yalnız
mekanik/fiziksel tasarımdan gelen özellikler içindir; yazılım, multimedya, ekran, Bluetooth/Android Auto/CarPlay
bağlantısı ve elektronik aksaklıklar karakteristik değildir, bunlara kontrol yaz.
baslik, aciklama, belirtiler, kontrol ve uzman yorumunu yalnız Türkçe yaz; kaynak İngilizce olsa da
İngilizce terim bırakma (ör. "Rough idle" değil "Rölantide kaba çalışma").
"""


# Kullanıcı şikâyetleri için ayrı Türkçe arama: tek aramanın 10 sonucu çoğunlukla
# İngilizce teknik sayfalardan geliyor, Türkçe forumlar hiç gelmiyordu (Tucson, 02.11.2026).
_COMPLAINT_PROMPT = """Türkiye'deki kullanıcıların şu araç için forumlarda ve şikâyet sitelerinde
en sık dile getirdiği kronik sorunları bul: {vehicle}.
Herkese açık sayfaları kullan: sikayetvar.com, forum.donanimhaber.com, technopat.net/sosyal,
araclo.com kronik sorun sayfaları, arabalar.com.tr ve otomobil kulübü forumları.
kronikmotor.com kullanma. Aynı konu en az iki farklı sitede geçsin; her konuda bu
sitelerin linklerini ver. Yalnız bu model ve motor/yakıt türüyle ilgili şikâyetleri yaz;
yakıt türüne aykırı parça yazma. Kullanıcı beyanını arıza teşhisi gibi sunma, maliyet yazma.
En fazla 6 konu, her başlık tek konu olsun.
Sadece JSON: {{"kullaniciSikayetleri":[{{"baslik":"", "aciklama":"Kullanıcı beyanlarının kısa özeti",
"kategori":"mekanik_motor", "onem":"orta", "uzmanDegerlendirmesi":{{"etiket":"kontrol","metin":"Tek cümle uzman yorumu"}}, "kaynaklar":["https://..."]}}]}}.
kategori yalnız mekanik_motor, elektronik veya trim_kasa; onem yalnız yuksek, orta
veya dusuk (büyük motor/şanzıman/triger/turbo masrafı yüksek; sensör/ADAS/süspansiyon
orta; trim, far buğusu, multimedya düşük).
Her risk ve şikâyete uzmanDegerlendirmesi ekle: alıcıyı gereksiz korkutmadan bir oto ekspertiz
uzmanının tek cümlelik yorumu. etiket yalnız normal (bu motor/şanzıman tipinin doğal karakteristiği,
arıza değil; ör. 3 silindirli motorda rölanti titreşimi), kontrol (bakım/servis kaydıyla doğrulanmalı)
veya onemli (masraflı, mutlaka ekspertizde baktırılmalı). Emin değilsen kontrol yaz. normal yalnız
mekanik/fiziksel tasarımdan gelen özellikler içindir; yazılım, multimedya, ekran, Bluetooth/Android Auto/CarPlay
bağlantısı ve elektronik aksaklıklar karakteristik değildir, bunlara kontrol yaz.
baslik, aciklama, belirtiler, kontrol ve uzman yorumunu yalnız Türkçe yaz; kaynak İngilizce olsa da
İngilizce terim bırakma (ör. "Rough idle" değil "Rölantide kaba çalışma").
"""


def _cache_days():
    try:
        days = float(os.getenv("WEB_RISK_CACHE_DAYS", "30"))
        return days if math.isfinite(days) and days >= 0 else 30
    except ValueError:
        return 30


def _cache_key(vehicle):
    # Beş yıllık kovalar (merkez yıl ±2); kilometre/gerçek yaş modele ait değildir.
    values = [fold(vehicle.get(k)).strip() for k in
              ("brand", "model", "engine", "package", "fuel", "transmission")]
    values.append((wmr._int(vehicle.get("year")) or 0) // 5)
    # Alias uygunluğu kova içinde değişebilir (Cross 2020/2021).
    values.append(model_aliases.aliases(vehicle))
    # v4: ayrı Türkçe şikâyet araması eklendi; v3 kayıtlarında şikâyet adayı yok
    # v6: 029 kaynak güveni (resmî kayıt yüksek, iki bağımsız kapsamlı kaynak orta); eski kayıt devralınmaz
    # v7: belgeli pazar adları ve risk başına bağımsız iki kaynak istemi.
    # v8: uzmanDegerlendirmesi (etiket + tek cümle; 3 Aralık 2026 müşteri geri bildirimi).
    # v10: metinler yalnız Türkçe (Seat Arona raporunda "Rough idle" başlığı, 04.12.2026).
    return "vehicle-risk:v10:" + hashlib.sha256(json.dumps(values).encode()).hexdigest()


_UZMAN_ETIKETLERI = ("normal", "kontrol", "onemli")


_ELEKTRONIK_IPUCU = re.compile(r"yazılım|multimedya|ekran|bluetooth|android auto|carplay|bağlantı|navigasyon|"
                              r"sensör|elektronik|uygulama", re.IGNORECASE)


def _uzman(item, onem=None):
    """Modelin uzman yorumunu doğrular: etiket listede, metin kısa. Yüksek önemli maddeye 'normal' denmez."""
    value = item.get("uzmanDegerlendirmesi") if isinstance(item, dict) else None
    if not isinstance(value, dict):
        return None
    etiket = str(value.get("etiket") or "").strip().lower()
    metin = " ".join(str(value.get("metin") or "").split())
    if etiket not in _UZMAN_ETIKETLERI or not metin:
        return None
    if onem == "yuksek" and etiket == "normal":
        etiket = "kontrol"
    # Yazılım/bağlantı/elektronik aksaklık "aracın karakteristiği" değildir (03.12.2026 geri bildirimi).
    if etiket == "normal" and (item.get("kategori") == "elektronik" or _ELEKTRONIK_IPUCU.search(
            " ".join(str(item.get(k) or "") for k in ("baslik", "aciklama")))):
        etiket = "kontrol"
    return {"etiket": etiket, "metin": metin[:240]}


_LISTS = ("riskler", "kullaniciSikayetleri")


def _lenient_json(content):
    """Eski çağrılar için ortak okuyucuya uyumluluk sarmalayıcısı."""
    return oku(content, listeler=_LISTS)


def _search(query, client):
    """Emsal aramasıyla aynı OpenRouter web eklentisi ve sağlayıcı ayarları."""
    body = {"model": wmr.model_name(), "temperature": 0,
            "plugins": [{"id": "web", "max_results": 10}],
            "messages": [{"role": "user", "content": _PROMPT.format(vehicle=query)}],
            "usage": {"include": True}, **wmr._llm_limits()}
    # Risk ve şikâyet listesi Türkçe ve uzun: emsal aramasının 4000 sınırında yanıt yarıda kesilebiliyordu.
    body["max_tokens"] = max(body.get("max_tokens") or 0, int(os.getenv("WEB_RISK_MAX_TOKENS") or 7000))
    provider = (os.getenv("WEB_PRICE_PROVIDER") or "").strip()
    if provider:
        body["provider"] = {"only": [provider], "allow_fallbacks": False}
    response = client.post(wmr._URL, headers={"Authorization": f"Bearer {os.getenv('OPENROUTER_API_KEY')}"}, json=body)
    response.raise_for_status()
    data = response.json()
    message = (data.get("choices") or [{}])[0].get("message") or {}
    sources = {}
    for annotation in message.get("annotations") or []:
        citation = annotation.get("url_citation") or {}
        if citation.get("url"):
            sources[citation["url"].rstrip("/")] = citation.get("content") or ""
    parsed = _lenient_json(message.get("content"))
    if not isinstance(parsed, dict) or not isinstance(parsed.get("riskler"), list):
        raise ValueError("Arama yanıtında risk listesi yok")
    complaints = parsed.get("kullaniciSikayetleri")
    return {"risks": parsed.get("riskler") or [],
            "complaints": complaints if isinstance(complaints, list) else [], "sources": sources,
            "cost": (data.get("usage") or {}).get("cost") or 0}


def _topics(text):
    text = fold(text)
    # Kısa "pas" sözcüğü Passat/paspas gibi adları kanıt saymamalı;
    # paslanma ve paslı çekimleri kendi açık kökleriyle eşleşir.
    return [key for key, terms in _TOPICS.items() if any(
        re.search(r"\b" + re.escape(fold(term)) + (r"\b" if term in ("pas", "aks") else ""), text)
        for term in terms)]


def _gear(text):
    text = fold(text)
    return {label for label, pattern in {
        "manual": r"\b(manuel|manual)\b", "dsg": r"\b(dsg|s.tronic)\b",
        "cvt": r"\bcvt\b", "edc": r"\bedc\b", "dct": r"\bdct\b",
        "eat": r"\beat[68]\b"}.items() if re.search(pattern, text)}


def _incompatible(text, vehicle):
    if _fuel_incompatible(text, vehicle) or model_aliases.incompatible(text, vehicle):
        return True
    target = " ".join(str(vehicle.get(k) or "") for k in ("engine", "package", "transmission"))
    a, b = _displacements(target), _displacements(text)
    if a and b and not a & b:
        return True
    families = {"tsi", "tdi", "tfsi", "dci", "tce", "hdi", "puretech", "ecoboost", "tdci"}
    target_families = set(re.findall(r"\b[a-z]+\b", fold(target))) & families
    found_families = set(re.findall(r"\b[a-z]+\b", fold(text))) & families
    if target_families and found_families and not target_families & found_families:
        return True
    gears, found = _gear(target), _gear(text)
    if gears and found and not gears & found:
        return True
    if "manual" in found and "otomatik" in fold(target):
        return True
    if "manual" in gears and re.search(r"\b(otomatik|automatic)\b", fold(text)):
        return True
    year = wmr._int(vehicle.get("year"))
    ranges = re.findall(r"\b((?:19|20)\d{2})\s*[-–/]\s*((?:19|20)\d{2})\b", text)
    if year and ranges and not any(int(lo) <= year <= int(hi) for lo, hi in ranges):
        return True
    return False


def _fuel_incompatible(text, vehicle):
    fuel, text = fold(vehicle.get("fuel")), fold(text)
    if fuel in ("elektrik", "elektrikli", "electric", "ev"):
        return bool(re.search(r"\b(motor yagi|engine oil|triger|timing belt|zincir|timing chain|sanziman yagi|transmission oil|egzoz|exhaust)\w*\b", text))
    diesel = "dizel" in fuel or "diesel" in fuel
    # Yalnız karşı yakıtın motorunu anlatan metin (ör. benzinli Egea'ya "Dizel 1.3 Multijet'te EGR" şikâyeti,
    # 08.11.2026). İki yakıt birlikte anılıyorsa genel bilgidir, elenmez.
    dizel_adi, benzin_adi = re.search(wmr.DIZEL_ADLARI, text), re.search(wmr.BENZIN_ADLARI, text)
    # Aracın kendi paketi karşı yakıtın adını taşıyorsa (form çelişkili: "Dizel" + "1.0 TSI") aile kuralı uygulanmaz.
    kendi = fold(f"{vehicle.get('engine') or ''} {vehicle.get('package') or ''}")
    if (diesel and re.search(wmr.BENZIN_ADLARI, kendi)) or (not diesel and re.search(wmr.DIZEL_ADLARI, kendi)):
        dizel_adi = benzin_adi = None
    if diesel:
        if benzin_adi and not dizel_adi:
            return True
        # Kızdırma bujisi dizelde mevcuttur; ateşleme bujisiyle karıştırma.
        without_glow = re.sub(r"\b(kizdirma buj\w*|glow plugs?)\b", "", text)
        return bool(re.search(r"\b(buji\w*|spark plugs?|atesleme bobin\w*|ignition coils?)\b", without_glow))
    if any(term in fuel for term in ("benzin", "petrol", "gasoline", "hibrit", "hybrid", "lpg")):
        if dizel_adi and not benzin_adi:
            return True
        return bool(re.search(r"\b(adblue|dpf|dizel partikul)\b", text)
                    or ("dizel" in text and re.search(r"\b(enjektor|yakit) pompa\w*", text)))
    return False


def _domain(host, domains):
    host = host.lower().rstrip(".")
    return any(host == d or host.endswith("." + d) for d in domains)


def _confidence(url, text, vehicle, topics=None):
    return _confidence_details(url, text, vehicle, topics)[0]


def _confidence_details(url, text, vehicle, topics=None):
    parsed = urlsplit(url)
    host = (parsed.hostname or "").lower()
    if (_domain(host, _USER_SOURCES + _COMPILATIONS)
            or any(word in host + urlsplit(url).path.lower() for word in ("forum", "club", "reddit", "community"))):
        return "dusuk", 'Kullanıcı/derleme kaynağı'
    # Sürüm/model kapsamı belirsiz bir metin yüksek/orta güven kazanamaz.
    target = _displacements(str(vehicle.get("engine") or "") + " " + str(vehicle.get("package") or ""))
    direct_model = model_aliases.matches(text, {**vehicle, 'brand': ''})
    alias_scoped = (model_aliases.matches(text, vehicle, aliases_only=True)
                    and _scoped(text, vehicle, topics if topics is not None else _topics(text)))
    if (not direct_model and not alias_scoped) or (target and not target & _displacements(text)):
        return "dusuk", 'Kaynakta model/motor kapsamı yetersiz'
    official = _OFFICIAL.get(fold(vehicle.get("brand")), ()) + _AUTHORITIES
    if _domain(host, official):
        known_text = re.search(r"geri cagirma|recall|servis bulteni|service bulletin", fold(text))
        # NHTSA'nın mevcut resmî TSB arşivindeki Ford SSM/TSB kaydı,
        # başlığında 'service bulletin' yazmasa da aynı kayıt türüdür.
        archived_message = (_domain(host, ('nhtsa.gov',))
            and re.fullmatch(r'/odi/tsbs/\d{4}/mc-\d{8}-\d{4}\.pdf', parsed.path.lower())
            and re.search(r'\b(?:ssm|tsb)\s*#?\s*(?:\d{2}-\d{4}|\d{4,7})\b', fold(text)))
        if known_text or archived_message:
            return "yuksek", 'Resmî geri çağırma/teknik bülten kaydı'
        return "dusuk", 'Resmî alan adı tanınıyor; kayıt türü doğrulanamadı'
    if _domain(host, _TECHNICAL):
        if not direct_model:
            return "dusuk", 'Takma ad kapsamı doğrulandı; ikinci bağımsız kaynak gerekli'
        return "orta", 'Tanımlı teknik kaynak'
    return "dusuk", 'Kaynak mevcut üretici/teknik güven listesinde değil'


def _cost(value, texts, topics):
    if not isinstance(value, dict):
        return None
    low, high = value.get("min"), value.get("max")
    if any(isinstance(n, bool) or not isinstance(n, (int, float)) or not math.isfinite(n) for n in (low, high)):
        return None
    if not 0 < low <= high or int(low) != low or int(high) != high:
        return None
    # Yalnız anahtar terimle aynı cümlede açık TL aralığı; km/EUR veya başka
    # kalemin maliyetini kabul etmez. Binlik noktaları cümle ayırıcı sayılmaz.
    for text in texts:
        for sentence in re.split(r"[.!?](?!\d)|[\n;]", text):
            if not set(_topics(sentence)) & set(topics):
                continue
            for a, b in re.findall(r"(?<![\d.,])([\d.]+)\s*[-–]\s*([\d.]+)\s*(?:TL\b|₺)", sentence, re.I):
                if a.replace(".", "").isdigit() and b.replace(".", "").isdigit():
                    if (int(a.replace(".", "")), int(b.replace(".", ""))) == (low, high):
                        return {"min": int(low), "max": int(high)}
            if low == high and re.search(rf"(?<![\d.,])(?:{int(low)}|{int(low):,})\s*(?:TL\b|₺)".replace(",", r"\."), sentence, re.I):
                return {"min": int(low), "max": int(high)}
    return None


def _verify(item, sources, vehicle):
    if not isinstance(item, dict) or not isinstance(item.get("baslik"), str):
        return None
    topics = _topics(item["baslik"])
    details = " ".join(str(item.get(k) or "") for k in
                       ("baslik", "aciklama", "etkiledigi", "belirtiler", "kontrol"))
    if not topics or _fuel_incompatible(details, vehicle) or _incompatible(str(item.get("etkiledigi") or ""), vehicle):
        return None
    source_topics = risk_evidence.evidence_topics(topics, item['baslik'])
    valid = {}
    for url in item.get("kaynaklar") or []:
        if not isinstance(url, str) or urlsplit(url).scheme not in ("https", "http"):
            continue
        if _domain(urlsplit(url).hostname or "", _BLOCKED):
            continue
        url = url.rstrip("/")
        text = sources.get(url)
        required = set(source_topics)
        if not isinstance(text, str) or not required & set(_topics(text)) or _incompatible(text, vehicle):
            continue
        # Bir sayfa birden çok motoru anlatabilir. İddiayı taşıyan cümlenin
        # yalnız başka motoru kapsaması, genel sayfadaki hedef motorla gizlenemez.
        relevant = [s for s in re.split(r"(?<!\d)[.!?](?!\d)|[\n;]", text)
                    if required & set(_topics(s))]
        if any(_incompatible(sentence, vehicle) for sentence in relevant):
            continue
        valid[url] = text
    if not valid:
        return None
    # 029 (kullanıcı kararı B): resmî kayıt tek başına yüksek; aynı risk en az iki bağımsız kaynakta aynı cümlede
    # model + motor/şanzıman + konu ile geçiyorsa orta. Forum/şikâyet sayılmaz. Güven için sayılmayan metin
    # fiyat/km kanıtı da olamaz.
    levels = {url: _confidence(url, text, vehicle, source_topics) for url, text in valid.items()}
    rank = {"dusuk": 0, "orta": 1, "yuksek": 2}
    best = max(levels.values(), key=rank.get)
    brand = fold(vehicle.get("brand"))
    scoped = {url: text for url, text in valid.items()
              if risk_sources.source_kind(url, brand) not in ("user", "blocked")
              and _scoped(text, vehicle, source_topics)}
    if best == "yuksek":
        confidence, label = "yuksek", "Resmî kayıt"
        evidence = {u: t for u, t in valid.items() if levels[u] == "yuksek"}
    elif risk_sources.independent_count(scoped, brand) >= 2:
        confidence, label, evidence = "orta", "İki bağımsız teknik kaynak", scoped
    elif best == "orta":
        confidence, label = "orta", "Teknik kaynak"
        evidence = {u: t for u, t in valid.items() if levels[u] == "orta"}
    else:
        # Düşük güvenli risk müşteriye gösterilmez; önemi yine kaynaklı masrafla belirlenebilir, ama forum/şikâyet
        # metni masraf ya da km kanıtı olamaz.
        confidence, label = "dusuk", "Kullanıcı deneyimi"
        evidence = {u: t for u, t in valid.items() if risk_sources.source_kind(u, brand) not in ("user", "blocked")}
    cost = _cost(item.get("tahminiMaliyet"), evidence.values(), source_topics)
    category, severity = _classification(item, topics, cost)
    out = {"baslik": item["baslik"], "aciklama": str(item.get("aciklama") or ""),
            "etkiledigi": str(item.get("etkiledigi") or "Kapsamı servisle doğrulayın"),
            "belirtiler": [s for s in item.get("belirtiler", []) if isinstance(s, str)]
            if isinstance(item.get("belirtiler"), list) else [],
            "kontrol": str(item.get("kontrol") or "Şasi numarası ve servis kaydıyla doğrulayın."),
            "tahminiMaliyet": cost, "kategori": category, "onem": severity,
            "kaynaklar": list(valid), "guven": confidence}
    out['kanitSeviyesi'] = label
    uzman = _uzman(item, severity)
    if uzman:
        out['uzmanDegerlendirmesi'] = uzman
    if cost:
        url = next(url for url, text in evidence.items() if _cost(cost, [text], source_topics))
        out['maliyetKaynagi'] = {'url': url, 'tarih': risk_evidence.today()}
    km = risk_evidence.km_range(evidence, source_topics, _TOPICS) if evidence else None
    if km:
        out['tipikKm'], out['kmKaynagi'] = km
    return risk_evidence.at_km(out, vehicle.get('km'))


def _scoped(text, vehicle, topics):
    """Aynı cümlede model + (motor hacmi/ailesi ya da özel şanzıman) + risk konusu geçiyor mu?"""
    model = fold(vehicle.get("model")).strip()
    if not model:
        return False
    target = " ".join(str(vehicle.get(k) or "") for k in ("engine", "package"))
    displacements = _displacements(target)
    families = set(re.findall(r"\b[a-z]+\b", fold(target))) & _FAMILIES
    gears = _gear(target + " " + str(vehicle.get("transmission") or "")) - {"manual"}
    for sentence in re.split(r"(?<!\d)[.!?](?!\d)|[\n;]", text or ""):
        folded = fold(sentence)
        if (not model_aliases.matches(sentence, vehicle) or _incompatible(sentence, vehicle)
                or not set(_topics(sentence)) & set(topics)):
            continue
        direct = model_aliases.matches(sentence, {**vehicle, 'brand': ''})
        if not direct and not model_aliases.engine_scoped(sentence, vehicle):
            continue
        if ((displacements and displacements & _displacements(sentence))
                or families & set(re.findall(r"\b[a-z]+\b", folded)) or gears & _gear(sentence)):
            return True
    return False


def _price_scope_compatible(text, topics, vehicle):
    if _incompatible(text, vehicle):
        return False
    required = set(topics) - {'geri_cagirma'} or set(topics)
    return not any(_incompatible(sentence, vehicle) for sentence in risk_evidence.sentences(text)
                   if required & set(_topics(sentence)))


def _extra_evidence(extra, vehicle):
    """Modelin sayısını değil, atıfta dönen sayfanın aynı onarım fiyatını kabul eder."""
    output = []
    sources = extra.get('sources') or {}
    for item in extra.get('items') or []:
        if not isinstance(item, dict):
            continue
        title = str(item.get('baslik') or '')
        topics = risk_evidence.evidence_topics(_topics(title), title)
        urls = item.get('kaynaklar')
        for url in (urls if isinstance(urls, list) else []):
            if not isinstance(url, str):
                continue
            try:
                parsed = urlsplit(url)
                if parsed.scheme not in ('http', 'https') or not parsed.hostname or parsed.username:
                    continue
                if _domain(parsed.hostname, _USER_SOURCES + _COMPILATIONS + _BLOCKED) or any(
                        key in parsed.hostname for key in ('forum', 'reddit', 'club')):
                    continue
            except ValueError:
                continue
            text = sources.get(url.rstrip('/'))
            if not isinstance(text, str) or not _price_scope_compatible(text, topics, vehicle):
                continue
            cost = risk_evidence.cost_proof(item.get('tahminiMaliyet'), text,
                                             item.get('onarim'), topics, _topics, _cost)
            if cost:
                output.append({'baslik': item['baslik'], 'onarim': item['onarim'],
                               'cost': cost, 'url': url, 'text': text, 'tarih': risk_evidence.today()})
                break
    return output


def _apply_extra(risks, evidence, vehicle):
    for risk in risks:
        if risk.get('tahminiMaliyet') or risk.get('guven') not in ('orta', 'yuksek'):
            continue
        topics = risk_evidence.evidence_topics(_topics(risk['baslik']), risk['baslik'])
        for proof in evidence:
            if (not isinstance(proof, dict) or proof.get('baslik') != risk.get('baslik')
                    or not isinstance(proof.get('text'), str)
                    or not _price_scope_compatible(proof['text'], topics, vehicle)):
                continue
            cost = risk_evidence.cost_proof(proof.get('cost'), proof['text'], proof.get('onarim'),
                                            topics, _topics, _cost)
            if cost:
                risk['tahminiMaliyet'] = cost
                risk['maliyetKaynagi'] = {'url': proof['url'], 'tarih': proof['tarih'], 'onarim': proof['onarim']}
                break


def _classification(item, topics, cost):
    keys = set(topics)
    category = risk_evidence.category(risk_evidence.evidence_topics(topics, item.get('baslik')))
    if category == 'diger' and 'sanziman' in keys:
        category = 'sanziman'
    severity = item.get("onem")
    if severity not in ("yuksek", "orta", "dusuk"):
        if ((cost and cost["max"] >= 25000) or keys & {
                "motor", "sanziman", "mekatronik", "triger", "zincir", "yakit_pompasi",
                "yag_pompasi", "turbo", "sogutma"}):
            severity = "yuksek"
        elif keys & {"sensor", "adas", "elektronik_unite", "suspansiyon", "anahtarsiz", "gosterge"}:
            severity = "orta"
        else:
            severity = "dusuk"
    return category, severity


def _verified_items(items, sources, vehicle):
    output, seen = [], set()
    for item in items:
        verified = _verify(item, sources, vehicle)
        if verified and fold(verified["baslik"]) not in seen:
            output.append(verified)
            seen.add(fold(verified["baslik"]))
    return output


def _search_complaints(query, client):
    """Türkçe forum/şikâyet sitelerini hedefleyen ikinci arama (risk aramasıyla aynı anda)."""
    # Ölçüm (Tucson): DeepSeek+web eklentisi Türkçe forum getirmedi; Perplexity Sonar
    # şikayetvar, donanimhaber, araclo, forumarac sayfalarını 6 sn'de, 0,006 $'a buldu.
    body = {"model": _complaint_model(), "temperature": 0, "max_tokens": 2500,
            "messages": [{"role": "user", "content": _COMPLAINT_PROMPT.format(vehicle=query)}],
            "usage": {"include": True}}
    response = client.post(wmr._URL, headers={"Authorization": f"Bearer {os.getenv('OPENROUTER_API_KEY')}"}, json=body)
    response.raise_for_status()
    data = response.json()
    message = (data.get("choices") or [{}])[0].get("message") or {}
    # Sonar sayfa metni döndürmez; yalnız gerçekten dönen linkler ve başlıkları tutulur.
    cited = {}
    for annotation in message.get("annotations") or []:
        citation = annotation.get("url_citation") or {}
        if citation.get("url"):
            cited[citation["url"].rstrip("/")] = str(citation.get("title") or "")
    parsed = _lenient_json(message.get("content"))
    complaints = parsed.get("kullaniciSikayetleri") if isinstance(parsed, dict) else None
    return {"complaints": complaints if isinstance(complaints, list) else [], "cited": cited,
            "cost": (data.get("usage") or {}).get("cost") or 0}


def _search_seconds():
    """Model ve şikâyet aramalarının birlikte kesin üst sınırı (saniye)."""
    try:
        return max(1.0, float(os.getenv("WEB_RISK_SECONDS") or 60))
    except ValueError:
        return 60.0


def _complaint_model():
    return (os.getenv("WEB_COMPLAINT_MODEL") or "perplexity/sonar").strip()


def _tokens(text):
    return re.findall(r"[a-z0-9]+", fold(text))


def _verified_cited_complaints(items, cited, vehicle):
    """Sonar şikâyetleri: link aramada gerçekten dönmüş olmalı, linkte/başlıkta model adı
    geçmeli, en az 2 farklı kök alan adı. Sayfa metni olmadığından kullanıcı beyanıdır."""
    model_tokens = _tokens(vehicle.get("model"))
    if not model_tokens:
        return []
    output = []
    for item in items or []:
        if not isinstance(item, dict) or not isinstance(item.get("baslik"), str) or not item["baslik"].strip():
            continue
        details = " ".join(str(item.get(k) or "") for k in ("baslik", "aciklama"))
        if _fuel_incompatible(details, vehicle):
            continue
        urls = []
        for url in item.get("kaynaklar") or []:
            if not isinstance(url, str) or urlsplit(url).scheme not in ("https", "http"):
                continue
            url = url.rstrip("/")
            if url not in cited or _domain(urlsplit(url).hostname or "", _BLOCKED):
                continue
            label = unquote(urlsplit(url).path) + " " + cited[url]
            # Linkte/başlıkta başka kasa yılı aralığı, motor veya yakıt geçiyorsa atılır
            # (ör. 2021 araç için ".../tucson-alinir-mi-2015-2020-kronik-ariza").
            if _incompatible(label, vehicle):
                continue
            hay = set(_tokens(label))
            if all(token in hay for token in model_tokens) and url not in urls:
                urls.append(url)
        count = len({_root_domain(url) for url in urls})
        if count < 2:
            continue
        topics = _topics(item["baslik"])
        category, severity = _classification(item, topics, None)
        entry = {"baslik": item["baslik"].strip(), "aciklama": str(item.get("aciklama") or ""),
                 "kaynaklar": urls, "kategori": category, "onem": severity, "kaynakSayisi": count}
        uzman = _uzman(item, severity)
        if uzman:
            entry["uzmanDegerlendirmesi"] = uzman
        output.append(entry)
    return output


def _merge_complaints(*lists):
    """Aynı konu tek madde; kaynaklar birleşir, kaynak sayısı yeniden hesaplanır; en fazla 5."""
    merged = {}
    for entry in (e for group in lists for e in group):
        topics = risk_evidence.evidence_topics(_topics(entry["baslik"]), entry["baslik"])
        key = topics[0] if topics else fold(entry["baslik"])
        if key in merged:
            target = merged[key]
            target["kaynaklar"] += [u for u in entry["kaynaklar"] if u not in target["kaynaklar"]]
            target["kaynakSayisi"] = len({_root_domain(u) for u in target["kaynaklar"]})
        else:
            merged[key] = dict(entry, kaynaklar=list(entry["kaynaklar"]))
    return sorted(merged.values(), key=lambda e: e["kaynakSayisi"], reverse=True)[:5]


def _root_domain(url):
    """Alt alan adları bağımsız kaynak sayılmaz; com.tr/co.uk de birlikte kalır."""
    host = (urlsplit(url).hostname or "").lower().rstrip(".")
    labels = host.split(".")
    country_suffix = (len(labels) >= 3 and len(labels[-1]) == 2
                      and labels[-2] in {"com", "co", "org", "net", "gov", "ac", "edu"})
    return ".".join(labels[-3:] if country_suffix else labels[-2:])


def _verified_complaints(items, sources, vehicle):
    """Yalnız kaynak metniyle desteklenen, bağımsız alanlarda tekrarlanan konular."""
    model = fold(vehicle.get("model")).strip()
    model_pattern = r"(?<!\w)" + re.escape(model) + r"(?!\w)"
    groups = {}
    for item in items:
        verified = _verify(item, sources, vehicle)
        if not verified:
            continue
        topic = risk_evidence.evidence_topics(_topics(verified["baslik"]), verified["baslik"])[0]
        group = groups.setdefault(topic, {"baslik": verified["baslik"],
                                          "aciklama": verified["aciklama"], "kaynaklar": [],
                                          "kategori": verified["kategori"], "onem": verified["onem"],
                                          **({"uzmanDegerlendirmesi": verified["uzmanDegerlendirmesi"]}
                                             if verified.get("uzmanDegerlendirmesi") else {})})
        for url in verified["kaynaklar"]:
            text = sources[url]
            if (model and re.search(model_pattern, fold(text)) and topic in _topics(text)
                    and _root_domain(url) and url not in group["kaynaklar"]):
                group["kaynaklar"].append(url)
    output = []
    for group in groups.values():
        count = len({_root_domain(url) for url in group["kaynaklar"]})
        if count >= 2:
            output.append({**group, "kaynakSayisi": count})
    return sorted(output, key=lambda entry: entry["kaynakSayisi"], reverse=True)[:5]


def get_model_risks(vehicle) -> dict:
    """Tek arama; opsiyonel 30 günlük DB önbelleği, arıza teşhisi değildir."""
    started = time.monotonic()
    result = {"riskler": [], "kullaniciSikayetleri": [], "bulunamadi": True,
              "scope": {"cached": False, "searches": 0, "cost_usd": 0, "model": wmr.model_name()}}
    if not os.getenv("OPENROUTER_API_KEY") or not vehicle.get("brand") or not vehicle.get("model"):
        return result
    days, key = _cache_days(), _cache_key(vehicle)
    if days:
        cached = wmr._cache_read(key, days * 24)
        if cached:
            # Aynı kovadaki başka yıl, daha dar kapsamlı bir riski devralamaz.
            # Ham adayları tutmak, ilk araçta elenen bir adayın uygun yılda
            # yeniden değerlendirilmesini de sağlar; yeniden arama yapılmaz.
            candidates = cached.pop("_candidates", None)
            complaints = cached.pop("_complaint_candidates", [])
            cited_complaints = cached.pop("_cited_complaints", [])
            cited = cached.pop("_cited", {})
            sources = cached.pop("_sources", {})
            evidence = cached.pop('_cost_evidence', [])
            source_date = cached.pop('_source_date', None)
            if candidates is not None:
                cached["riskler"] = _verified_items(candidates, sources, vehicle)
                for entry in cached['riskler']:
                    for field in ('maliyetKaynagi', 'kmKaynagi'):
                        if field in entry:
                            entry[field]['tarih'] = source_date
                cached["kullaniciSikayetleri"] = _merge_complaints(
                    _verified_complaints(complaints, sources, vehicle),
                    _verified_cited_complaints(cited_complaints, cited, vehicle))
            else:
                # Eski, ham adaysız kayıt okunabilir kalır; yeni km verisi uydurulmaz.
                for entry in (cached.get('riskler') or []) + (cached.get('kullaniciSikayetleri') or []):
                    entry['kategori'] = _classification(entry, _topics(entry.get('baslik') or ''), entry.get('tahminiMaliyet'))[0]
                    if not entry.get('kaynaklar'):
                        entry.pop('tahminiMaliyet', None)
            _apply_extra(cached.get('riskler') or [], evidence, vehicle)
            cached['scope'] = {**cached.get('scope', {}), 'cached': True, 'cost_usd': 0, 'cost_searches': 0, 'cost_search_usd': 0}
            cached["bulunamadi"] = not bool(cached["riskler"])
            return cached
    errors = (httpx.HTTPError, ValueError, TypeError, KeyError, RuntimeError)
    query = wmr._vehicle_text({**vehicle, "km": None}) + " " + str(vehicle.get("engine") or "")
    aliases = model_aliases.aliases(vehicle)
    if aliases:
        query += " (yurt dışında: " + ", ".join(aliases) + ")"
    complaint_query = " ".join(str(p) for p in (vehicle.get("brand"), vehicle.get("model"),
                                                vehicle.get("engine") or vehicle.get("package")) if p)
    # Paket yalnız donanım adıysa ("Urban plus") arama dizel/benzinli ayırmıyordu (Egea 1.4 Fire, 08.11.2026).
    yakit = fold(vehicle.get("fuel"))
    if "dizel" in yakit or "diesel" in yakit:
        complaint_query += " dizel"
    elif "benzin" in yakit or "lpg" in yakit:
        complaint_query += " benzinli"
    complaint_query += " kronik sorun şikayet"
    # İki arama bağımsızdır: biri düşer ya da süreyi aşarsa diğerinin sonucu kullanılır.
    # (Ölçüm: geçici bir risk araması hatası, başarılı şikâyetleri de siliyordu.)
    client = httpx.Client(timeout=90.0)
    pool = ThreadPoolExecutor(2)
    try:
        risk_future = pool.submit(_search, query, client)
        complaint_future = pool.submit(_search_complaints, complaint_query, client)
        done, _pending = wait([risk_future, complaint_future], timeout=_search_seconds())

        def take(future, label, empty):
            if future not in done:
                logger.warning("[MODEL RISK] %s araması %.0f sn içinde bitmedi", label, _search_seconds())
                return empty, False
            try:
                return future.result(), True
            except errors as exc:
                logger.warning("[MODEL RISK] %s araması başarısız: %s", label, str(exc)[:200])
                return empty, False

        found, risks_ok = take(risk_future, "Risk", {"risks": [], "complaints": [], "sources": {}, "cost": 0})
        extra, complaints_ok = take(complaint_future, "Şikâyet", {"complaints": [], "cited": {}, "cost": 0})
    finally:
        client.close()  # süren istekleri keser
        pool.shutdown(wait=False, cancel_futures=True)
    # Risk araması düştüyse "bilinen sorun bulunamadı" denmez: bulunamamak ile aranamamak farklıdır.
    result["hata"] = not risks_ok
    if not risks_ok and not complaints_ok:
        return result
    try:
        cost = float(found.get("cost") or 0) + float(extra.get("cost") or 0)
        result["scope"].update(searches=2, cost_usd=cost, complaint_model=_complaint_model())
        result["riskler"] = _verified_items(found.get("risks") or [], found.get("sources") or {}, vehicle)
        result["kullaniciSikayetleri"] = _merge_complaints(
            _verified_complaints(found.get("complaints") or [], found.get("sources") or {}, vehicle),
            _verified_cited_complaints(extra.get("complaints") or [], extra.get("cited") or {}, vehicle))
        result["bulunamadi"] = not bool(result["riskler"])
        if complaints_ok and not result["kullaniciSikayetleri"]:
            # Sonar her seferinde aynı sayfaları getirmiyor (ölçüm: aynı araçta 0-5 şikâyet).
            # Boş kalırsa farklı sorgu cümlesiyle bir kez daha denenir (~0,006 $).
            retry_query = complaint_query.replace(" kronik sorun şikayet", "") + " kullanıcı yorumları sorunlar arıza forum"
            try:
                with httpx.Client(timeout=min(30.0, _search_seconds())) as retry_client:
                    again = _search_complaints(retry_query, retry_client)
                extra = {"complaints": (extra.get("complaints") or []) + (again.get("complaints") or []),
                         "cited": {**(extra.get("cited") or {}), **(again.get("cited") or {})},
                         "cost": float(extra.get("cost") or 0) + float(again.get("cost") or 0)}
                result["scope"].update(searches=3, cost_usd=float(found.get("cost") or 0) + extra["cost"])
                result["kullaniciSikayetleri"] = _merge_complaints(
                    _verified_complaints(found.get("complaints") or [], found.get("sources") or {}, vehicle),
                    _verified_cited_complaints(extra["complaints"], extra["cited"], vehicle))
            except errors as exc:
                logger.warning("[MODEL RISK] Şikâyet tekrar araması başarısız: %s", str(exc)[:200])
    except errors as exc:
        logger.warning("[MODEL RISK] Sonuç işlenemedi: %s", str(exc)[:200])
        return result
    # Başarıyla tamamlanan boş sonuç da aynı modelde yeniden arama maliyetini önler.
    # Aramalardan biri düştüyse önbelleğe yazılmaz (30 gün eksik sonuçla kalınmasın).
    visible = [r for r in result['riskler'] if r.get('guven') in ('orta', 'yuksek')]
    before = {'costs': sum(bool(r.get('tahminiMaliyet')) for r in visible), 'km': 0}
    cost_found = risk_cost_search.search(vehicle, result['riskler'], timeout=max(0, 85 - (time.monotonic() - started)))
    evidence = _extra_evidence(cost_found, vehicle)
    _apply_extra(result['riskler'], evidence, vehicle)
    result['scope']['cost_usd'] += cost_found['cost_usd']
    result['scope']['searches'] += cost_found['searches']
    result['scope']['cost_searches'] = cost_found['searches']
    result['scope']['cost_search_usd'] = cost_found['cost_usd']
    result['scope']['coverage'] = {'before': before,
        'after': {'costs': sum(bool(r.get('tahminiMaliyet')) for r in visible),
                  'km': sum(bool(r.get('tipikKm')) for r in visible)}}
    if days and risks_ok and complaints_ok:
        wmr._cache_write(key, {**result, "_candidates": found.get("risks") or [],
                               "_complaint_candidates": found.get("complaints") or [],
                               "_cited_complaints": extra.get("complaints") or [],
                               "_cited": extra.get("cited") or {},
                               "_sources": found.get("sources") or {}, '_cost_evidence': evidence,
                               '_source_date': risk_evidence.today()})
    return result


def _risk_items(risks):
    items = risks.get("riskler", []) if isinstance(risks, dict) else risks
    return [r for r in (items or []) if isinstance(r, dict)]


GENEL_BAKIM_KONTROLU = "Tarih, kilometre ve servis faturalarını karşılaştırın."

# Genel bakım maddelerinin kendi açıklaması ve kontrolü (eskiden dört maddede aynı kalıp cümle vardı).
# Üreticiye özel periyot yazılmaz; müşteriye neyi soracağı ve neye bakacağı söylenir.
BAKIM_REHBERI = {
    "Fren ve lastik kontrolü": (
        "Balata ve disklerin aşınmasını, lastiklerin diş derinliğini ve yaşını sorun; {km} km'de fren balatası "
        "en az bir kez değişmiş olabilir.",
        "Lastik yanağındaki DOT kodunun son dört hanesi (lastik üretim tarihi; ör. 2423 = 2023'ün 24. haftası) lastiğin yaşını gösterir; dört lastiğin yaşına ve diş derinliğine bakın."),
    "Periyodik bakım kayıtları": (
        "{km} km ve {age} yaşındaki araçta bakımların düzenli aralıklarla yapıldığını gösteren kayıtları isteyin; "
        "kayıtlar arasında uzun boşluk olmamalı.",
        "Servis kayıtlarını tarih sırasıyla dizin; kilometre her kayıtta artmalı, geriye gitmemeli."),
    "Akü kontrolü": (
        "{age} yaşındaki araçta akünün değişip değişmediğini sorun; marş zorluğu ve start-stop uyarıları akü "
        "yorgunluğuna işaret edebilir.",
        "Akü üzerindeki üretim tarihine ve servis kaydına bakın."),
    "Triger / zincir bakım geçmişi": (
        "Motorun triger kayışı (motorun zamanlamasını sağlayan kayış) mı zincir mi kullandığını ve üreticinin değişim aralığını yetkili servise sorun. "
        "Değişim zamanı geldiyse maliyetini pazarlıkta dikkate alın.",
        "Faturada triger seti ya da zincir değişimi ve yapıldığı kilometre yazıyor mu, kontrol edin."),
    "Şanzıman yağı ve filtre geçmişi": (
        "{km} km'de şanzıman yağı ve filtresinin değişip değişmediğini sorun; değişim aralığı şanzıman tipine ve "
        "üreticiye göre farklıdır.",
        "Test sürüşünde vites geçişlerinde vuruntu, gecikme ya da kaçırma olup olmadığına dikkat edin."),
    "Turbo ve enjektör kontrolü": (
        "{km} km'nin üzerindeki araçta turbo ve enjektörlerle (yakıt püskürtücüler) ilgili onarım geçmişini sorun.",
        "Hızlanmada ıslık sesi, güç kaybı ya da egzozdan mavi veya siyah duman olup olmadığına bakın."),
    "Debriyaj / çift kütleli volan kontrolü": (
        "Debriyaj setinin ve çift kütleli volanın (motor titreşimini sönümleyen debriyaj parçası) değişip "
        "değişmediğini sorun.",
        "Rölantide titreşim ya da tıkırtı ve kalkışta debriyajın kaçırması olup olmadığına dikkat edin."),
    "Debriyaj kontrolü": (
        "{km} km'deki manuel araçta debriyaj setinin değişip değişmediğini sorun.",
        "Kalkışta debriyajın kaçırıp kaçırmadığına ve pedalın çok yukarıdan tutup tutmadığına dikkat edin."),
    "Enjektör ve ateşleme kontrolü": (
        "{km} km'nin üzerindeki benzinli araçta buji, ateşleme bobini ve enjektörlerle ilgili bakım ya da "
        "onarım geçmişini sorun.",
        "Rölantide tekleme, hızlanmada sarsıntı ya da motor arıza lambası olup olmadığına bakın."),
    "DPF / EGR kontrolü": (
        "Dizel araçta partikül filtresi (DPF, egzoz is filtresi) ve EGR (egzoz gazı geri dönüş valfi) temizliği ya da değişimi yapılıp yapılmadığını sorun.",
        "Gösterge panelinde DPF uyarısı ve şehir içi kullanımda güç kaybı olup olmadığına bakın."),
    # Elektrikli ve hibrit araçta en pahalı parça yüksek voltaj bataryasıdır (BYD Seal U DM-i, 07.11.2026).
    # Eşik ya da rakam yazılmaz; müşteri raporu ister ve garantiyi sorar.
    "Yüksek voltaj batarya sağlığı ve garantisi": (
        "Satın almadan önce yetkili serviste batarya sağlık raporu (SoH) aldırın; kapasite kaybı aracın değerini "
        "doğrudan etkiler. Batarya garantisinin kalan süresini, kilometre sınırını ve ikinci sahibe geçip "
        "geçmediğini yetkili servise sorun.",
        "Raporda batarya sağlık yüzdesi ve test tarihi yazmalı; tam şarjda gösterilen menzili katalog değeriyle "
        "karşılaştırın."),
    "Şarj sistemi kontrolü": (
        "Şarj kablosunun ve ekipmanlarının araçla birlikte verildiğini, şarj soketinde hasar olmadığını kontrol edin.",
        "Test sırasında şarjın sorunsuz başladığını ve gösterge panelinde batarya ya da şarj uyarısı olmadığını görün."),
}


def _elektrik_turu(vehicle) -> str:
    """'elektrikli' | 'sarjli_hibrit' | 'hibrit' | '' (yakıt ve paket metninden)."""
    metin = fold(f"{vehicle.get('fuel') or ''} {vehicle.get('package') or ''}")
    if fold(vehicle.get("fuel")) in ("elektrik", "elektrikli", "electric", "ev"):
        return "elektrikli"
    if re.search(r"plug[- ]?in|\bphev\b|sarj edilebilir", metin):
        return "sarjli_hibrit"
    if re.search(r"hibrit|hybrid|\bhev\b", metin):
        return "hibrit"
    return ""


def upcoming_maintenance(vehicle, risks) -> list:
    """Genel kontrol eşikleri üretici değişim periyodu değildir; geçmişi sorgular."""
    km = wmr._int(vehicle.get("km")) or 0
    year = wmr._int(vehicle.get("year")) or datetime.now().year
    age = max(0, datetime.now().year - year)
    fuel = fold(vehicle.get("fuel"))
    electric = fuel in ("elektrik", "elektrikli", "electric", "ev")
    automatic = "otomatik" in fold(vehicle.get("transmission")) or bool(_gear(str(vehicle.get("package"))) - {"manual"})
    tur = _elektrik_turu(vehicle)
    labels = ["Fren ve lastik kontrolü", "Periyodik bakım kayıtları"]
    if tur:
        # En önemli kontrol başa: batarya; şarj edilebilen araçta şarj sistemi de.
        labels = ["Yüksek voltaj batarya sağlığı ve garantisi"] + (
            ["Şarj sistemi kontrolü"] if tur in ("elektrikli", "sarjli_hibrit") else []) + labels
    if age >= 4:
        labels += ["Akü kontrolü"]
    if not electric:
        if km >= 60000 or age >= 5:
            labels += ["Triger / zincir bakım geçmişi"]
        if km >= 60000:
            labels += ["Şanzıman yağı ve filtre geçmişi"]
        # Turbo ve çift kütleli volan yalnız dizelde ya da turbolu olduğu bilinen motorda sorulur
        # (1.4 Fire benzinli Egea'da "turbo" ve "çift kütleli volan" çıkıyordu, 08.11.2026).
        motor = fold(f"{vehicle.get('engine') or ''} {vehicle.get('package') or ''}")
        turbolu = ("dizel" in fuel or "diesel" in fuel or bool(re.search(wmr.DIZEL_ADLARI, motor))
                   or bool(re.search(r"\b(turbo|tsi|tfsi|tce|t[- ]?jet|ecoboost|puretech|t[- ]?gdi|tgdi|"
                                     r"multiair|thp|e[- ]?thp|bluehdi|\d\.\d\s*t)\b", motor)))
        if km >= 100000:
            labels += ["Turbo ve enjektör kontrolü" if turbolu else "Enjektör ve ateşleme kontrolü"]
            if not automatic:
                labels += ["Debriyaj / çift kütleli volan kontrolü" if turbolu else "Debriyaj kontrolü"]
        if ("dizel" in fuel or "diesel" in fuel) and (km >= 80000 or age >= 5):
            labels += ["DPF / EGR kontrolü"]
    output, seen = [], set()
    # Model bakım/risk başlıkları önce gelir; genel öneriler aynı parçayı tekrarlamaz.
    candidates = [r for r in _risk_items(risks) if set(_topics(r.get("baslik"))) - {"geri_cagirma"}]
    candidates += [{"baslik": label} for label in labels]
    for entry in candidates:
        title = str(entry.get("baslik") or "")
        keys = set(_topics(title)) or {fold(title)}
        if keys & seen:
            continue
        seen.update(keys)
        rehber = BAKIM_REHBERI.get(title)
        km_text = f"{km:,}".replace(",", ".")
        if rehber:
            aciklama, kontrol = rehber[0].format(km=km_text, age=age), rehber[1]
        else:
            # Modelin kendi risk başlığı: kaynaklı açıklaması korunur.
            aciklama = entry.get("aciklama") or (f"{title}: {km_text} km ve {age} yaşındaki araçta son yapıldığı "
                                                 "tarih ve kilometreyi doğrulayın.")
            kontrol = entry.get("kontrol") or GENEL_BAKIM_KONTROLU
        output.append({**entry, "baslik": title, "aciklama": aciklama, "kontrol": kontrol})
    return output


# Genel bakım maddelerinden doğal satıcı soruları. Periyodik bakım zaten ilk sorularda (faturalar) var: tekrar sorulmaz.
BAKIM_SORUSU = {
    "Fren ve lastik kontrolü": "Fren balataları ve lastikler en son ne zaman değişti?",
    "Periyodik bakım kayıtları": None,
    "Akü kontrolü": "Akü en son ne zaman değişti?",
    "Triger / zincir bakım geçmişi": "Triger seti veya zincir en son kaç km'de kontrol edildi/değişti? Faturası var mı?",
    "Şanzıman yağı ve filtre geçmişi": "Şanzıman yağı ve filtresi en son kaç km'de değişti? Faturası var mı?",
    "Turbo ve enjektör kontrolü": "Turbo ya da enjektörlerle ilgili bir onarım yapıldı mı?",
    "Debriyaj / çift kütleli volan kontrolü": "Debriyaj seti en son kaç km'de değişti?",
    "Debriyaj kontrolü": "Debriyaj seti en son kaç km'de değişti?",
    "Enjektör ve ateşleme kontrolü": "Bujiler ve ateşleme bobinleri en son ne zaman değişti?",
    "DPF / EGR kontrolü": "DPF ve EGR temizliği ya da değişimi yapıldı mı?",
    "Yüksek voltaj batarya sağlığı ve garantisi": ("Yetkili servisten batarya sağlık (SoH) raporu alabilir miyiz? "
                                                    "Batarya garantisi ne zamana kadar ve bana devrediliyor mu?"),
    "Şarj sistemi kontrolü": "Şarj kablosu ve şarj ekipmanları araçla birlikte veriliyor mu?",
}

def seller_questions(vehicle, risks, findings) -> list:
    """Risk, bakım ve beyanlardan tekrarsız 6–10 satıcı sorusu."""
    questions = ["Ekspertize izin veriyor musunuz?", "Servis ve bakım faturalarını tarih ve kilometreleriyle paylaşır mısınız?",
                 "Şasi numarasıyla açık geri çağırma ve servis kampanyası kontrolü yapabilir miyiz?"]
    if findings:
        questions.append("Tramer kaydının detay dökümünü ve onarım faturalarını paylaşır mısınız?")
        values = findings if isinstance(findings, list) else [findings]
        titles = [str((f.get("baslik") or f.get("parca")) if isinstance(f, dict) else f) for f in values]
        parcalar = [t for t in titles if t and t != "None" and "tramer" not in t.lower()]
        if parcalar:
            # Eskiden yalnız ilk parça soruluyordu (Chery: iki kapı değişmişken yalnız sol ön kapı).
            liste = ", ".join(parcalar[:3]) + (" ve diğer parçalar" if len(parcalar) > 3 else "")
            questions.append(f"Beyan edilen {liste} için hasarın nedeni ve onarım belgeleri var mı?")
    seen = set()
    for entry in upcoming_maintenance(vehicle, risks):
        title = entry["baslik"]
        topics = set(_topics(title)) or {fold(title)}
        if topics <= seen:
            continue
        seen.update(topics)
        if title in BAKIM_SORUSU:
            question = BAKIM_SORUSU[title]
        elif "triger" in topics or "zincir" in topics:
            question = "Triger seti veya zincir en son kaç km'de kontrol edildi/değişti? Faturası var mı?"
        else:
            question = f"{title} için son kontrol/bakım hangi tarih ve kilometrede yapıldı? Faturası var mı?"
        if question:
            questions.append(question)
        if len(questions) >= 9:
            break
    for question in ["Aracı soğuk motorla çalıştırıp test sürüşü yapabilir miyiz?",
                     "Kilometreyi TÜVTÜRK ve servis kayıtlarıyla doğrulayabilir miyiz?",
                     "Bilinen arızalar, uyarı lambaları veya bekleyen onarımlar var mı?"]:
        if len(questions) >= 10:
            break
        questions.append(question)
    return list(dict.fromkeys(questions))[:10]
