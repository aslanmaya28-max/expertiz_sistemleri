import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const PAGE_SOURCE = readFileSync(
  new URL('../src/app/panel/raporlar/[id]/page.tsx', import.meta.url),
  'utf8',
);

const CSS_SOURCE = readFileSync(
  new URL('../src/app/ic-sayfalar.css', import.meta.url),
  'utf8',
);

test('müşteri ekspertiz raporu sayfasında ASCII Türkçe kalıp yoktur', () => {
  const yasakAscii = [
    'Dis ekspertiz',
    'Ic ekspertiz',
    'Panele don',
    'yukleniyor',
    'yuklenemedi',
    'Yapay zeka degeri',
    'Yapay zeka degerlemesi',
    'bulunamadi',
    'bulunmadi',
    'Hasarsiz piyasa degeri',
    'Deger kaybi',
    'Onerilen alim fiyati',
    'Pazarlik onerilir',
    'Fiyat avantajli',
    'Fiyat yuksek',
    'Yayin tarihi',
    'Arac ozeti',
    'Model yili',
    'Tum fotograflar',
    'Sadece bulgulari goster',
    'Tum ${items.length} maddeyi goster',
    'Piyasa karsilastirmasi',
    'Ic-dis kondisyon',
    'Ekspertiz fotografi',
  ];

  for (const kalip of yasakAscii) {
    assert.equal(
      PAGE_SOURCE.includes(kalip),
      false,
      `Sayfa kaynağında ASCII Türkçe kalıp bulundu: ${kalip}`,
    );
  }
});

test('müşteri ekspertiz raporu terim ve gizlilik kurallarına uyar', () => {
  assert.ok(PAGE_SOURCE.includes('YerimeBak notu'), 'YerimeBak notu başlığı bulunmalıdır');
  assert.equal(PAGE_SOURCE.includes('Uzman notu'), false, 'Eski "Uzman notu" başlığı kalmamalıdır');
  assert.equal(/Üst sınır|Ust sinir/i.test(PAGE_SOURCE), false, '"Üst sınır" ifadesi yasaktır');
  assert.equal(PAGE_SOURCE.includes('Hesaplanan eğilim'), false, '"Hesaplanan eğilim" gösterilmez');
  assert.equal(PAGE_SOURCE.includes('guvenSkoru'), false, 'Güven skoru müşteriye gösterilmez');
  assert.ok(
    PAGE_SOURCE.includes('tahmindir; kesin satış fiyatı veya teklif değildir'),
    'Mevcut uyarı cümlesi Türkçe karakterli olarak korunmalıdır',
  );
});

test('fotoğraf görüntüleyici (lightbox) erişilebilir ve klavye desteklidir', () => {
  assert.ok(PAGE_SOURCE.includes('role="dialog"'), 'Lightbox role="dialog" taşımalıdır');
  assert.ok(PAGE_SOURCE.includes('aria-modal="true"'), 'Lightbox aria-modal="true" taşımalıdır');
  assert.ok(PAGE_SOURCE.includes('e.key === "Escape"'), 'Lightbox Escape tuşu ile kapanmalıdır');
  assert.ok(PAGE_SOURCE.includes('e.key === "ArrowLeft"'), 'Lightbox sol ok tuşunu desteklemelidir');
  assert.ok(PAGE_SOURCE.includes('e.key === "ArrowRight"'), 'Lightbox sağ ok tuşunu desteklemelidir');
  assert.ok(PAGE_SOURCE.includes('e.key === "Tab"'), 'Lightbox odak tuzağı içermelidir');
  assert.ok(PAGE_SOURCE.includes('loading="lazy"'), 'Küçük resimler loading="lazy" taşımalıdır');
  assert.ok(PAGE_SOURCE.includes('Yakınlaştır (2×)'), 'Lightbox en az 2× yakınlaştırma düğmesi içermelidir');
  assert.ok(CSS_SOURCE.includes('.yb-exp-lightbox'), 'Lightbox stilleri ic-sayfalar.css içinde olmalıdır');
  assert.ok(CSS_SOURCE.includes('width: 200%'), 'Yakınlaştırmada görsel en az 2× büyütülmelidir');
});

test('kurumsal rapor görselleri bağlantı değil <img> olarak Sayfa N sırasıyla çizilir', () => {
  assert.ok(
    PAGE_SOURCE.includes('Kurumsal ekspertiz raporu sayfaları'),
    'Kurumsal rapor görselleri için sayfa ızgarası bulunmalıdır',
  );
  assert.ok(
    PAGE_SOURCE.includes('Sayfa ${idx + 1}') && PAGE_SOURCE.includes('yb-exp-corp-page-img'),
    'Kurumsal rapor görselleri <img> olarak Sayfa 1, Sayfa 2… sırasıyla çizilmelidir',
  );
  assert.ok(
    PAGE_SOURCE.includes('kurumsalPdfler.map'),
    'Yalnız PDF dosyaları yeni sekmede açılan bağlantı olarak listelenmelidir',
  );
  assert.equal(
    PAGE_SOURCE.includes('Görsel –'),
    false,
    'Kurumsal rapor görselleri metin bağlantısı olarak listelenmemelidir',
  );
});
