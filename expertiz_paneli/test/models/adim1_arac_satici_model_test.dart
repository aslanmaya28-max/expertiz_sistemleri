import 'package:flutter_test/flutter_test.dart';
import 'package:yerimebak_sistemleri/models/expertiz/adim1_arac_satici_model.dart';

void main() {
  group('Adim1AracSaticiModel.copyWith', () {
    test('başka bir alan değiştiğinde yil ve kayitTarihi korunur', () {
      final kayit = DateTime(2026, 12, 4, 10, 30);
      final ilk = Adim1AracSaticiModel(
        gorevId: 'G-1',
        personelId: 'P-1',
        marka: 'Seat',
        model: 'Arona',
        yil: '2024',
        yakitTuru: 'Benzin',
        plaka: '34 ABC 123',
        saseNo: 'VSSZZZ12345678901',
        motorNo: 'MTR123',
        guncelKm: 22000,
        ruhsatSahibiAdSoyad: 'Ali Yılmaz',
        iletisimTelefon: '05320000000',
        kayitTarihi: kayit,
      );

      final guncel = ilk.copyWith(plaka: 'X');

      expect(guncel.plaka, 'X');
      expect(guncel.yil, '2024');
      expect(guncel.kayitTarihi, kayit);
      expect(guncel.toJson()['yil'], '2024');
      expect(guncel.toJson()['kayitTarihi'], kayit.toIso8601String());
    });

    test('copyWith ile yil ve kayitTarihi güncellenebilir ve fromJson ile okunur', () {
      final ilk = Adim1AracSaticiModel.empty(gorevId: 'G-2', personelId: 'P-2');
      final yeniTarih = DateTime(2026, 12, 4, 14, 0);
      final guncel = ilk.copyWith(yil: '2023', kayitTarihi: yeniTarih);

      expect(guncel.yil, '2023');
      expect(guncel.kayitTarihi, yeniTarih);

      final tekrar = Adim1AracSaticiModel.fromJson(guncel.toJson());
      expect(tekrar.yil, '2023');
      expect(tekrar.kayitTarihi, yeniTarih);
    });
  });
}
