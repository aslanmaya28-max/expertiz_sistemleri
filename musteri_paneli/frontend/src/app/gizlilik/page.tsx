import type { Metadata } from "next";
import Link from "next/link";
import YasalSayfa from "@/bilesenler/YasalSayfa";
import { sirketBilgisi } from "@/lib/sirket";

export const metadata: Metadata = { title: "Gizlilik ve Çerez Politikası" };

export default async function GizlilikSayfasi() {
  const s = await sirketBilgisi();
  return (
    <YasalSayfa baslik="Gizlilik ve Çerez Politikası" guncelleme="Aralık 2026">
      <p>
        Bu politika, yerimebak.com.tr ve YerimeBak uygulamalarını kullanırken bilgilerinizin nasıl korunduğunu ve tarayıcınızda
        hangi verilerin saklandığını açıklar. Kişisel verilerin işlenmesine ilişkin ayrıntılar için{" "}
        <Link href="/kvkk" className="text-birincil underline">KVKK Aydınlatma Metni</Link>&apos;ni inceleyebilirsiniz.
      </p>

      <h2>1. Güvenlik</h2>
      <ul>
        <li>Siteye tüm erişim şifreli bağlantı (HTTPS) üzerinden yapılır.</li>
        <li>Şifreniz geri döndürülemez biçimde (bcrypt) saklanır; çalışanlarımız dahil kimse şifrenizi göremez.</li>
        <li>Kart bilgileriniz bizim sistemlerimize hiç ulaşmaz; ödeme sitede PayTR&apos;nin güvenli ödeme sayfasında, Android uygulamasında Google Play üzerinden alınır.</li>
        <li>Ekspertiz fotoğrafları ve raporlar yalnızca sizin ve yetkili personelimizin açabileceği, süreli imzalı bağlantılarla paylaşılır.</li>
      </ul>

      <h2>2. Çerezler ve tarayıcı depolaması</h2>
      <table>
        <thead>
          <tr><th>Ad</th><th>Tür</th><th>Amaç</th><th>Süre</th></tr>
        </thead>
        <tbody>
          <tr><td>yerimebak_token</td><td>Zorunlu (yerel depolama)</td><td>Oturumunuzu açık tutmak</td><td>Çıkış yapana veya 24 saat dolana kadar</td></tr>
          <tr><td>Son sipariş bilgisi</td><td>Zorunlu (yerel depolama)</td><td>Ödeme sonucunu gösterebilmek</td><td>Ödeme sonucu görüntülenene kadar</td></tr>
          <tr><td>PayTR çerezleri</td><td>Zorunlu (üçüncü taraf)</td><td>Ödeme güvenliği; yalnızca ödeme ekranında</td><td>PayTR politikasına göre</td></tr>
        </tbody>
      </table>
      <p>
        Reklam, pazarlama veya kullanıcı takibi amaçlı çerez ya da analiz aracı kullanmıyoruz. Zorunlu depolama olmadan giriş
        yapılamaz; tarayıcı ayarlarınızdan dilediğiniz zaman silebilirsiniz.
      </p>

      <h2>3. Android uygulaması</h2>
      <ul>
        <li><strong>Hesap:</strong> ad soyad, e-posta, telefon ve şifre; üyelik ve hesap güvenliği için. Oturum anahtarı telefonunuzda şifreli saklanır.</li>
        <li><strong>İlan bağlantısı:</strong> paylaştığınız ya da yapıştırdığınız ilan telefonunuzda açılır; sayfadaki ilan metni araç bilgilerini doldurmak için sunucumuza gönderilir. İlan sitesi, sayfa açıldığı için kendi politikasına göre IP adresi ve çerez işleyebilir.</li>
        <li><strong>Ekran görüntüsü:</strong> yalnız sizin seçtiğiniz görüntüler okunur; uygulama galerinizin tamamına erişim istemez. Görüntüler araç bilgisi okunduktan sonra sistemimizde saklanmaz.</li>
        <li><strong>Satın alma:</strong> kredi satın alırsanız Google Play sipariş ve doğrulama bilgisi saklanır; kart bilginiz bize ulaşmaz.</li>
        <li>Uygulama reklam göstermez; reklam kimliği, konum, rehber veya mikrofon izni istemez.</li>
      </ul>

      <h2>4. Yapay zekâ ile işleme</h2>
      <p>
        İlan bağlantısı, ilan metni, yüklediğiniz görüntüler ve araç bilgileri; bilgilerin okunması ve raporun hazırlanması için
        yapay zekâ hizmeti sağlayıcılarına (OpenRouter ve onun üzerinden kullanılan model sağlayıcıları) iletilir. Bu sağlayıcıların
        sunucuları yurt dışında olabilir. Şifreniz ve hesap iletişim bilgileriniz bu amaçla gönderilmez; ancak ilan metninde veya
        görüntüde yazan ad ve telefon gibi bilgiler içerikle birlikte iletilebilir.
      </p>

      <h2>5. Saklama ve hesap silme</h2>
      <p>
        Hesabınızı uygulamada Profil → Hesabımı sil bölümünden veya <Link href="/hesap-silme" className="text-birincil underline">hesap silme</Link>{" "}
        sayfasından silebilirsiniz. Neyin silindiği, neyin yasal süre boyunca saklandığı aynı sayfada açıklanır.
      </p>

      <h2>6. İletişim</h2>
      <p>Gizlilikle ilgili sorularınız için: <strong>{s.kvkkEposta}</strong></p>
    </YasalSayfa>
  );
}
