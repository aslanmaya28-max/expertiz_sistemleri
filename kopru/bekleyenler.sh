#!/bin/sh
# Kopruda bekleyen isleri listeler (Claude her calisma basinda ve kullanici "kopruyu kontrol et" deyince calistirir).
# Gemini gorevlerinde alinma/bitis zamani ve son ilerleme satiri da gosterilir.
cd "$(git rev-parse --show-toplevel)" || exit 1
for klasor in kopru/claude_icin kopru/codex_icin kopru/gemini_icin; do
  [ -d "$klasor" ] || continue
  echo "== $klasor"
  for f in "$klasor"/*.md; do
    [ -f "$f" ] || continue
    durum="$(sed -n 's/^Durum:[[:space:]]*//p' "$f" | head -1)"
    baslik="$(head -1 "$f" | sed 's/^# //')"
    printf '  %-14s %s  (%s)\n' "${durum:-?}" "$(basename "$f")" "$baslik"
    if [ "$klasor" = kopru/gemini_icin ]; then
      ad="$(basename "$f" .md)"
      alindi="$(sed -n 's/^Alındı:[[:space:]]*//p' "$f" | head -1)"
      bitti="$(sed -n 's/^Bitti:[[:space:]]*//p' "$f" | head -1)"
      [ -n "$alindi" ] && echo "                 alındı: $alindi"
      [ -n "$bitti" ] && echo "                 bitti:  $bitti"
      if [ -f "kopru/log/$ad-ilerleme.md" ]; then
        echo "                 ilerleme ($(grep -c '^- ' "kopru/log/$ad-ilerleme.md") madde), son: $(grep '^- ' "kopru/log/$ad-ilerleme.md" | tail -1 | cut -c3-140)"
      fi
      [ -f "kopru/gemini_sonuc/$ad.md" ] && echo "                 rapor: kopru/gemini_sonuc/$ad.md"
    fi
  done
done
