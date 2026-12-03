# Claude ↔ Codex / Gemini köprüsü

İki yapay zekâ ajanı aynı depoda, birbirinin dosyalarını ezmeden görev alışverişi yapar.

| Klasör | Kim yazar | Kim okur | İçerik |
|---|---|---|---|
| `codex_icin/` | Claude | Codex | Codex'e verilen görevler |
| `codex_sonuc/` | Codex (betik) | Claude | Codex'in görev sonuç raporu |
| `claude_icin/` | Codex | Claude | Claude'a bırakılan görevler / sorular |
| `claude_sonuc/` | Claude | Codex | Claude'un cevabı |
| `gemini_icin/` | Claude | Gemini (Antigravity) | Gemini'ye verilen görevler |
| `gemini_sonuc/` | Gemini | Claude | Gemini'nin görev sonuç raporu |
| `log/` | betik | hepsi | Çalıştırma kayıtları |

Görev ve sonuç dosyaları depoya girmez (`.gitignore`). Yalnızca bu README, şablon ve betik takip edilir.

## Dosya adı

`NNN-kisa-ad.md` — örn. `003-medya-supabase-storage.md`. Numara her klasörde artan sırayla gider. Sonuç dosyası görevle **aynı adı** taşır.

## Görev dosyası şablonu

```markdown
# <Başlık>
Durum: bekliyor        <!-- bekliyor | calisiyor | bitti | iptal | test-basarisiz | hata -->
Gönderen: Claude | Codex
Dal: degerleme-web-kaynak   <!-- görevin başlayacağı dal -->
Atanan: codex-exec          <!-- codex-exec: betik yapar | vscode: VS Code'daki Codex yapar -->
Test: <komut>              <!-- isteğe bağlı; çalışma kopyasının kökünden çalışır -->

## Amaç
## Bağlam (ilgili dosyalar, kararlar)
## Yapılacaklar
## Kabul ölçütleri (hangi testler geçmeli)
## Yapma (sınırlar)
## Teslim
```

`Test:` satırı yoksa tüm Python test paketi (`musteri_paneli/tests`) çalışır.

**Atanan** alanı aynı görevin iki Codex oturumunda birden yapılmasını önler: betik görevi başlatırken `Atanan: codex-exec` ve `Durum: calisiyor` yazar; VS Code'daki Codex bu görevi almaz. VS Code'da yaptırılacak görevler `Atanan: vscode` ile yazılır ve bitince Claude `kapi.sh` ile test kapısını çalıştırır.

Betik test ortamını kendisi hazırlar: `SECRET_KEY=test`, boş `OPENROUTER_API_KEY`, göreve özel test veritabanı (`TEST_DATABASE_URL`, `KOPRU_TEST_DB` = `ybtest_<numara>`), site `node_modules` bağlantısı ve Flutter paket ayarı. Paralel görevler birbirinin veritabanını sıfırlamaz. Testler geçtiği hâlde Codex commit edemediyse kapı, Codex adına commit eder.

## Claude → Codex

```sh
sh kopru/codex_gorev.sh kopru/codex_icin/003-medya-supabase-storage.md
```

Betik:

1. Görevin başlangıç dalından `.worktrees/codex-<ad>` çalışma kopyasını ve `codex/<ad>` dalını açar.
2. Codex'i o klasörde çalıştırır (`codex exec`, yazma izni yalnızca o klasörde).
3. Codex'in son mesajını `codex_sonuc/<ad>.md` dosyasına, tüm akışı `log/` altına yazar.

Codex işini `codex/<ad>` dalına commit eder. Claude farkı inceler ve uygunsa kendi dalına birleştirir. Codex `main`'e ya da başka bir dala dokunmaz, `push` yapmaz.

### Test kapısı

Codex teslimden önce testleri çalıştırır; başarısızlık varsa nedenini bulup düzeltir. Testi gevşetmez, atlamaz veya silmez; testler geçince Türkçe mesajla commit eder. Çalıştıramadığı testi açıkça yazar ve 'bitti' demez.

Betik testleri tekrar çalıştırır ve commit edilmemiş değişiklik kalmadığını denetler. Kapı geçilmezse sorunu Codex'e geri gönderir; en fazla 3 tur çalışır (`KOPRU_TUR` ile değişir). Tur sınırında kapı geçilmezse durum `test-basarisiz`, Codex hata koduyla çıkarsa `hata` olur.

Sonuç dosyasına **Köprü test kapısı** bölümü eklenir: sonuç, tur sayısı, test komutu ve son test çıktısının yolu. Test çıktıları `kopru/log/` altındadır.

### Görev VS Code'daki Codex'te yapıldıysa

Codex görevi kendi panelinde de yapabilir (`AGENTS.md` köprüyü anlatır). Bu durumda otomatik test kapısı çalışmaz; görev bitince Claude kapıyı ayrıca çalıştırır:

```sh
sh kopru/kapi.sh kopru/codex_icin/005-ad.md
```

Aynı testleri çalıştırır, yeşilse commit eder, `Durum`'u günceller ve çalışma kopyasındaki Claude notlarını `claude_icin/` klasörüne taşır.

### Betikle verilen görevleri izleme

`codex_gorev.sh` Codex'i panel dışında (`codex exec`) çalıştırır; bu oturumlar VS Code Codex panelinde listelenmez. İzlemek için:

- Canlı akış: `kopru/log/<ad>-<zaman>.log` dosyasını VS Code'da açın (Codex çalıştıkça dolar).
- Oturumun tamamı: terminalde `codex resume --all --include-non-interactive` → listeden görev klasörü `.worktrees/codex-<ad>` olan oturum.

## Codex → Claude

Codex (VS Code içinde ya da `codex exec` ile) Claude'a iş bırakmak isterse `claude_icin/` klasörüne şablona uygun bir dosya yazar. Claude her çalışma başında bu klasörü kontrol eder (`sh kopru/bekleyenler.sh`), görevi yapar, cevabı `claude_sonuc/` klasörüne aynı adla yazar ve görev dosyasındaki durumu `bitti` yapar.

## Claude → Gemini (Antigravity)

Ekip: **Claude baş mühendis** (planlar, görev yazar, inceler, birleştirir, canlıya alır); **Gemini yardımcı** (Antigravity
panelinde görev dosyasını uygular). Görev şablonu yukarıdakiyle aynı, `Atanan: gemini`.

```sh
sh kopru/gemini_gorev.sh kopru/gemini_icin/045-ad.md
```

Betik `.worktrees/gemini-<ad>` çalışma kopyasını ve `gemini/<ad>` dalını açar, görevi `Durum: calisiyor` yapar ve
Antigravity paneline yapıştırılacak tek parça komutu `kopru/log/<ad>-antigravity-komut.txt` dosyasına yazar. Görev `Durum: bekliyor` kalır; Gemini alınca `calisiyor` + `Alındı:` yazar, her maddeyi `kopru/log/<ad>-ilerleme.md`'ye ekler, bitince `teslim` + `Bitti:` yazar. Durum: `sh kopru/bekleyenler.sh`.
Kullanıcı komutu panele yapıştırır (Gemini'nin çalışmasını panelde görmek istiyor; başsız `agy` çalıştırılmaz).
Gemini yalnız o klasörde çalışır, testleri geçirip commit eder, raporu `gemini_sonuc/<ad>.md`'ye yazar.
Ardından Claude test kapısını çalıştırır, farkı inceler ve birleştirir:

```sh
sh kopru/kapi.sh kopru/gemini_icin/045-ad.md
```

Görev numarası tektir: yeni görevden önce `codex_icin/` ve `gemini_icin/` içindeki en büyük numaraya bak.
