import 'dart:io';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/testing.dart';
import 'package:yerimebak/analiz/analiz_durumu.dart';
import 'package:yerimebak/analiz/arac_formu.dart';
import 'package:yerimebak/analiz/arac_katalogu.dart';
import 'package:yerimebak/analiz/ilan_metni.dart';
import 'package:yerimebak/api/api_client.dart';
import 'package:yerimebak/ekranlar/reports_screen.dart';
import 'package:yerimebak/oturum/token_store.dart';

class _Bellek implements TokenStore {
  @override
  Future<String?> read() async => 't';
  @override
  Future<void> write(String value) async {}
  @override
  Future<void> clear() async {}
}

void main() {
  test('ilan WebView yalnız https açar ve ilan açıldıktan sonra siteden çıkmaz', () {
    // Kısa link yönlendirmesi: site henüz belli değil.
    expect(gezinmeyeIzin('https://www.sahibinden.com/ilan/x'), isTrue);
    expect(gezinmeyeIzin('http://www.sahibinden.com/ilan/x'), isFalse);
    expect(gezinmeyeIzin('sahibinden://ilan/1'), isFalse);
    expect(gezinmeyeIzin('intent://x#Intent;end'), isFalse);
    const site = 'www.sahibinden.com';
    expect(gezinmeyeIzin('https://secure.sahibinden.com/x', site: site), isTrue);
    expect(gezinmeyeIzin('https://ornek.com/x', site: site), isFalse);
    expect(gezinmeyeIzin('https://sahibinden.com.kotu.net/x', site: site), isFalse);
    expect(gezinmeyeIzin('https://dogrulama.net/x', site: site, anaCerceve: false), isTrue);
    expect(anaAlan('www.ornek.com.tr'), 'ornek.com.tr');
    expect(gezinmeyeIzin('https://baska.com.tr/', site: 'www.ornek.com.tr'), isFalse);
  });

  test('form değişmeden tekrar gönderim aynı numarayı, değişince yeni numarayı kullanır', () {
    final t = AnalizTaslagi(AracFormu(marka: 'Tata', model: 'Vista', fiyat: '300000'));
    t.gonderimeHazirla();
    final ilk = t.istekNo;
    t.gonderimeHazirla();
    expect(t.istekNo, ilk);
    t.form.fiyat = '280000';
    t.gonderimeHazirla();
    expect(t.istekNo, isNot(ilk));
  });

  test('güvenli bağlantı hatası teknik metin göstermez', () async {
    final api = ApiClient(
      store: _Bellek(),
      client: MockClient((_) async => throw const HandshakeException('CERTIFICATE_VERIFY_FAILED')),
      baseUri: Uri.parse('https://api.test/v1'),
    );
    await expectLater(
      api.get('/x'),
      throwsA(isA<ApiFailure>().having((e) => e.message, 'mesaj', contains('Güvenli bağlantı'))),
    );
  });

  test('hata bildirimi rapor numaralı destek e-postası hazırlar', () {
    final u = Uri.parse(raporBildirimi('destek@yerimebak.com.tr', 'r 1'));
    expect(u.scheme, 'mailto');
    expect(u.path, 'destek@yerimebak.com.tr');
    expect(u.queryParameters['body'], contains('Rapor: r 1'));
  });

  test('katalog web ile aynı yeni markaları içerir', () {
    expect(aracKatalogu['Tata'], contains('Vista'));
    expect(aracKatalogu['Lada'], contains('Vesta'));
  });
}
