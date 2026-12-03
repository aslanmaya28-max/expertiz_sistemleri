#!/bin/sh
# Claude -> Gemini (Antigravity): bir gorev dosyasi icin ayri git calisma kopyasi (.worktrees/gemini-<ad>,
# dal gemini/<ad>) hazirlar ve Antigravity paneline yapistirilacak tek parca komutu yazar.
# Kullanici komutu panele yapistirir; Gemini isi o klasorde yapar, testleri calistirir, commit eder ve
# kopru/gemini_sonuc/<ad>.md raporunu yazar. Sonra Claude: sh kopru/kapi.sh kopru/gemini_icin/<ad>.md
#
# Kullanim: sh kopru/gemini_gorev.sh kopru/gemini_icin/045-ad.md
# Gorev dosyasi sablonu kopru/README.md ile ayni (Atanan: gemini).
set -eu

GOREV="$1"
[ -f "$GOREV" ] || { echo "Gorev dosyasi yok: $GOREV" >&2; exit 1; }

KOK="$(git rev-parse --show-toplevel)"
cd "$KOK"
KOK_W="$(pwd -W 2>/dev/null || pwd)"
AD="$(basename "$GOREV" .md)"
DAL_KAYNAK="$(sed -n 's/^Dal:[[:space:]]*\([^[:space:]]*\).*/\1/p' "$GOREV" | head -1)"
DAL_KAYNAK="${DAL_KAYNAK:-$(git rev-parse --abbrev-ref HEAD)}"
CALISMA=".worktrees/gemini-$AD"
DAL="gemini/$AD"
SONUC="kopru/gemini_sonuc/$AD.md"
mkdir -p kopru/gemini_sonuc kopru/log

DB_ADI="ybtest_$(printf '%s' "$AD" | cut -d- -f1)"
TEST_DB="postgresql://postgres:test@localhost:55432/$DB_ADI"
VARSAYILAN_TEST="cd musteri_paneli && python -m pytest tests -q -p no:cacheprovider -W ignore"
TEST_KOMUTU="$(sed -n 's/^Test:[[:space:]]*//p' "$GOREV" | head -1)"
TEST_KOMUTU="${TEST_KOMUTU:-$VARSAYILAN_TEST}"

# Uctan uca testler icin bos PostgreSQL (yoksa baslatilir)
if command -v docker >/dev/null 2>&1 && ! docker ps --format '{{.Names}}' | grep -qx yb-test-db; then
  docker run -d --rm --name yb-test-db -e POSTGRES_PASSWORD=test -e POSTGRES_DB=ybtest \
    -p 55432:5432 postgres:16-alpine >/dev/null && sleep 6 || echo "Uyari: test veritabani baslatilamadi" >&2
fi
docker exec yb-test-db psql -U postgres -tAc "SELECT 1 FROM pg_database WHERE datname='$DB_ADI'" 2>/dev/null | grep -q 1 \
  || docker exec yb-test-db psql -U postgres -c "CREATE DATABASE $DB_ADI" >/dev/null 2>&1 || true

if [ ! -d "$CALISMA" ]; then
  if git show-ref --verify --quiet "refs/heads/$DAL"; then
    git worktree add "$CALISMA" "$DAL"
  else
    git worktree add -b "$DAL" "$CALISMA" "$DAL_KAYNAK"
  fi
fi
if [ -d musteri_paneli/frontend/node_modules ] && [ ! -e "$CALISMA/musteri_paneli/frontend/node_modules" ]; then
  cmd //c mklink //J "$(cygpath -wa "$CALISMA/musteri_paneli/frontend/node_modules")" \
    "$(cygpath -wa musteri_paneli/frontend/node_modules)" >/dev/null 2>&1 \
    || ln -s "$KOK/musteri_paneli/frontend/node_modules" "$CALISMA/musteri_paneli/frontend/node_modules"
fi
if [ -d expertiz_paneli/.dart_tool ] && [ ! -d "$CALISMA/expertiz_paneli/.dart_tool" ]; then
  cp -r expertiz_paneli/.dart_tool "$CALISMA/expertiz_paneli/.dart_tool"
fi

if grep -q '^Atanan:' "$GOREV"; then sed -i 's/^Atanan:.*/Atanan: gemini/' "$GOREV"; else sed -i '0,/^Durum:/s//Atanan: gemini\
Durum:/' "$GOREV"; fi
sed -i 's/^Durum:.*/Durum: bekliyor/' "$GOREV"

CALISMA_W="$KOK_W/$CALISMA"
KOMUT="$KOK_W/kopru/log/$AD-antigravity-komut.txt"
cat > "$KOMUT" <<EOF
Sen Gemini'sin; YerimeBak deposunda Claude'un (baş mühendis) verdiği görevi yapıyorsun. Kurallar: $KOK_W/AGENTS.md ve $KOK_W/kopru/README.md.
Görev: $KOK_W/$GOREV dosyasını oku ve eksiksiz yap.
KÖPRÜ DURUMU (kullanıcı izliyor, zorunlu): Başlarken $KOK_W/$GOREV dosyasında 'Durum:' satırını 'Durum: calisiyor' yap ve hemen altına 'Alındı: <YYYY-AA-GG SS:DD>' satırı ekle. Her maddeyi bitirdikçe $KOK_W/kopru/log/$AD-ilerleme.md dosyasına '- SS:DD <madde no> <kısa ne yapıldı>' satırı ekle. Hepsi bitip testler geçince 'Durum: teslim' yap ve 'Bitti: <YYYY-AA-GG SS:DD>' satırı ekle (test geçmediyse 'Durum: kismen'). Görev dosyasında başka hiçbir şeyi değiştirme.
Çalışma klasörün YALNIZCA: $CALISMA_W (dal: $DAL). Bu klasör ve yukarıdaki köprü dosyaları dışında dosya değiştirme, dal değiştirme, push yapma; main'e dokunma; .env dosyalarını okuma.
Testler: işin bitince şu komutu çalışma klasörünün kökünden çalıştır (ortam: SECRET_KEY=test, OPENROUTER_API_KEY boş, TEST_DATABASE_URL=$TEST_DB):
  $TEST_KOMUTU
Değiştirdiğin bölümün testlerini de çalıştır (site: npx tsc --noEmit ve node --test tests/*.test.mjs; Flutter: flutter analyze --no-pub ve flutter test --no-pub). Kırmızı test varsa düzelt; testi gevşetme, atlama, silme.
Testler geçince bu dala Türkçe mesajla commit et.
Son olarak $KOK_W/$SONUC dosyasına şu başlıklarla Türkçe rapor yaz: ## Sonuç (bitti / kısmen / yapılamadı), ## Yapılanlar (dosya: ne değişti), ## Test sonuçları, ## Açık kalanlar / sorular. Çalıştıramadığın testi açıkça yaz; testler geçmeden 'bitti' deme.
EOF
echo "Calisma kopyasi hazir: $CALISMA (dal $DAL)"
echo "Antigravity paneline yapistirilacak komut: kopru/log/$AD-antigravity-komut.txt"
echo "-----"
cat "$KOMUT"
