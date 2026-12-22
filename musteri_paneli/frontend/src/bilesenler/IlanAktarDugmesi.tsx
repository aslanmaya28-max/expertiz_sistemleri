"use client";

import { useEffect, useRef, useState } from "react";
import { yerImiKodu } from "@/lib/ilanAktar";

/** Müşteriye "YerimeBak'a aktar" yer imini kurdurur. */
export default function IlanAktarDugmesi() {
  const bag = useRef<HTMLAnchorElement>(null);
  const [durum, setDurum] = useState("");

  // React "javascript:" adresini JSX'te engeller; yer imi sürüklenebilsin diye sonradan yazılır.
  useEffect(() => {
    bag.current?.setAttribute("href", yerImiKodu(window.location.origin));
  });

  async function kopyala() {
    try {
      await navigator.clipboard.writeText(yerImiKodu(window.location.origin));
      setDurum("Kod kopyalandı.");
    } catch {
      setDurum("Kopyalanamadı; bilgisayarda düğmeyi yer imleri çubuğuna sürükleyin.");
    }
  }

  return (
    <details className="mt-3 text-sm">
      <summary className="cursor-pointer font-medium text-birincil">Tek dokunuşla aktarma (Sahibinden ve arabam.com)</summary>
      <p className="mt-2 text-metin-ikincil">Bir kez kurun; sonra ilan açıkken yer imine dokunun, bilgiler bu forma gelsin.</p>
      <p className="mt-2 text-metin-ikincil"><strong>Bilgisayar:</strong> şu düğmeyi yer imleri çubuğuna sürükleyin:{" "}
        <a ref={bag} onClick={(e) => e.preventDefault()} className="inline-block cursor-grab rounded-lg border border-birincil px-3 py-1 font-semibold text-birincil">YerimeBak&apos;a aktar</a>
      </p>
      <p className="mt-2 text-metin-ikincil"><strong>Telefon:</strong> kodu kopyalayın, herhangi bir sayfayı yer imlerine ekleyip adını &quot;YerimeBak aktar&quot; yapın ve adresini bu kodla değiştirin. İlanı tarayıcıda (uygulamada değil) açın; adres çubuğuna &quot;YerimeBak&quot; yazıp yer imini seçin.</p>
      <div className="mt-2 flex flex-wrap items-center gap-2">
        <button type="button" onClick={kopyala} className="rounded-lg border border-kenarlik-acik px-4 py-2 font-semibold text-metin-birincil">Kodu kopyala</button>
        {durum && <span role="status" className="text-metin-ikincil">{durum}</span>}
      </div>
    </details>
  );
}
