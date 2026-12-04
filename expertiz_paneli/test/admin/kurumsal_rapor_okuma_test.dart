import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:yerimebak_sistemleri/admin/modules/rapor_inceleme_module.dart';
import 'package:yerimebak_sistemleri/models/expertiz/adim1_arac_satici_model.dart';
import 'package:yerimebak_sistemleri/models/expertiz/adim4_boya_kaporta_model.dart';
import 'package:yerimebak_sistemleri/models/expertiz/adim5_kurumsal_ekspertiz_model.dart';
import 'package:yerimebak_sistemleri/models/expertiz/kontrol_listesi.dart';
import 'package:yerimebak_sistemleri/providers/expertiz_provider.dart';
import 'package:yerimebak_sistemleri/screens/expertiz_akisi/adim5_sayfasi.dart';
import 'package:yerimebak_sistemleri/tema/tema.dart';

void main() {
  testWidgets('KurumsalOkumaDialog boş alanlara aktarır, seçili parçaya dokunmaz', (tester) async {
    final provider = ExpertizProvider();
    provider.updateAdim1(Adim1AracSaticiModel.empty(gorevId: 'G1', personelId: 'P1'));
    provider.updateAdim4(Adim4BoyaKaportaModel(
      gorevId: 'G1',
      personelId: 'P1',
      parcaDurumlari: {'solOnKapi': ParcaDurumu.orijinal},
    ));
    provider.updateAdim5(Adim5KurumsalEkspertizModel.empty(gorevId: 'G1', personelId: 'P1'));

    final okuma = <String, dynamic>{
      'firma_adi': 'Pilot Garage',
      'rapor_tarihi': '2026-12-04',
      'parts': {
        'solOnKapi': ParcaDurumu.degisen,
        'kaput': ParcaDurumu.boyali,
      },
      'tramer_amount': 25000,
      'tramer_count': 1,
      'bulgular': [
        {'kategori': 'motor', 'metin': 'Motor yağ kaçağı', 'ciddiyet': 'ciddi'},
      ],
      'okunamayan_alanlar': ['tavan'],
    };

    bool? sonuc;
    await tester.pumpWidget(MaterialApp(
      theme: YbTema.acik,
      home: Builder(
        builder: (context) => Scaffold(
          body: ElevatedButton(
            onPressed: () async {
              sonuc = await showDialog<bool>(
                context: context,
                builder: (_) => KurumsalOkumaDialog(
                  okuma: okuma,
                  mevcutParcalar: provider.adim4Model!.parcaDurumlari,
                ),
              );
            },
            child: const Text('Aç'),
          ),
        ),
      ),
    ));

    await tester.tap(find.text('Aç'));
    await tester.pumpAndSettle();

    expect(find.textContaining('Yapay zekâ okudu; kontrol edip aktarın'), findsOneWidget);
    expect(find.text('Mevcut: Orijinal'), findsOneWidget);
    expect(find.text('Boş alanlara aktar'), findsOneWidget);

    await tester.tap(find.text('Boş alanlara aktar'));
    await tester.pumpAndSettle();

    expect(sonuc, isTrue);
    final aktarilan = provider.kurumsalOkumayiBosAlanlaraAktar(okuma);
    expect(aktarilan, greaterThanOrEqualTo(4));
    // Önceden seçili parça korunur
    expect(provider.adim4Model!.parcaDurumlari['solOnKapi'], ParcaDurumu.orijinal);
    // Boş parça doldurulur
    expect(provider.adim4Model!.parcaDurumlari['kaput'], ParcaDurumu.boyali);
    // Boş tramer ve özet doldurulur
    expect(provider.adim1Model!.hasarKayitToplamTutar, 25000);
    expect(provider.adim1Model!.hasarKayitAdet, 1);
    expect(provider.adim5Model!.kurumsalSonucOzeti, contains('Motor yağ kaçağı'));
    provider.dispose();
  });

  testWidgets('Admin KurumsalCeliskiKutusu başlık ve çelişki satırını gösterir', (tester) async {
    await tester.pumpWidget(MaterialApp(
      theme: YbTema.acik,
      home: const Scaffold(
        body: KurumsalCeliskiKutusu(
          celiskiler: [
            {
              'alan': 'solOnKapi',
              'mesaj': 'Sol Ön Kapı: kurumsal rapor Değişen, personel Orijinal',
            },
          ],
        ),
      ),
    ));

    expect(find.textContaining('KURUMSAL RAPORLA ÇELİŞKİ'), findsOneWidget);
    expect(find.textContaining('Sol Ön Kapı: kurumsal rapor Değişen, personel Orijinal'), findsOneWidget);
  });
}
