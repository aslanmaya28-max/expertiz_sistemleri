import 'dart:convert';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import '../api/providers.dart';
import 'analiz_api.dart';
import 'arac_formu.dart';

final analizRepositoryProvider = Provider((ref) => AnalizRepository(ref.watch(apiProvider)));

final parcalarProvider = FutureProvider<List<Parca>>(
  (ref) => ref.watch(analizRepositoryProvider).parcalar(),
);

/// Ekranlar arası taşınan analiz taslağı. İstek numarası taslakla birlikte yaşar:
/// bekleme ekranından çıkıp dönen ya da kredi yükleyip dönen müşteri aynı numarayla devam eder.
class AnalizTaslagi {
  final AracFormu form;
  String istekNo;
  String? _gonderilen;
  AnalizTaslagi(this.form, [String? istekNo]) : istekNo = istekNo ?? yeniIstekNo();

  /// Analiz başlatılırken çağrılır. Form önceki gönderimden sonra değiştiyse yeni numara verilir;
  /// yoksa sunucu eski bilgilerle hazırlanmış raporu döndürürdü.
  void gonderimeHazirla() {
    final icerik = jsonEncode(form.istek(''));
    if (_gonderilen != null && _gonderilen != icerik) istekNo = yeniIstekNo();
    _gonderilen = icerik;
  }
}

final analizTaslagiProvider = StateProvider<AnalizTaslagi?>((ref) => null);

/// Paylaş menüsünden gelen ve oturum açılınca işlenecek link.
final bekleyenLinkProvider = StateProvider<String?>((ref) => null);
