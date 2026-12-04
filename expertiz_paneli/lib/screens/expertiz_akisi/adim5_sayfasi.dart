import 'package:yerimebak_sistemleri/bilesenler/yb_iskelet.dart';
import 'package:yerimebak_sistemleri/tema/renkler.dart';
import 'package:lucide_icons_flutter/lucide_icons.dart';
import 'dart:typed_data';

import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';
import 'package:image_picker/image_picker.dart';
import 'package:intl/intl.dart';
import 'package:printing/printing.dart';
import 'package:provider/provider.dart';

import '../../models/expertiz/kontrol_listesi.dart';
import '../../models/expertiz/rapor_medya.dart';
import '../../providers/expertiz_provider.dart';
import 'widgets/kontrol_listesi_widget.dart';

/// Adım 5: Kurumsal Ekspertiz ve Gönderim Özeti
///
/// Müşteri anlaşmalı bir ekspertiz firmasının paketini seçtiyse, firmanın
/// hazırladığı rapor (PDF veya fotoğraf) bu adımda dosyaya eklenir ve rapor
/// numarası girilir. Ardından "Kaydet ve Gönder" ile tüm dosya admin
/// paneline düşer.
class Adim5Sayfasi extends StatelessWidget {
  const Adim5Sayfasi({super.key});

  @override
  Widget build(BuildContext context) {
    final provider = context.watch<ExpertizProvider>();
    final model = provider.adim5Model;
    if (model == null) {
      return const Padding(padding: EdgeInsets.all(16), child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [YbIskelet(height: 24), SizedBox(height: 16), YbIskelet(height: 120)]));
    }
    final duzenlenebilir = provider.duzenlenebilir;

    return ListView(
      padding: const EdgeInsets.all(16),
      children: [
        AdimEksikleriKarti(eksikler: provider.adimEksikleri(5)),
        const SizedBox(height: 12),
        const _KurumsalRaporKarti(),
        const SizedBox(height: 16),
        _BelgeKontrolu(duzenlenebilir: duzenlenebilir),
        const SizedBox(height: 16),
        _MekanikOzet(duzenlenebilir: duzenlenebilir),
        const SizedBox(height: 16),
        _PersonelDegerlendirmesi(duzenlenebilir: duzenlenebilir),
        const SizedBox(height: 16),
        const _GonderimOzeti(),
        const SizedBox(height: 24),
      ],
    );
  }
}

class _KurumsalRaporKarti extends StatefulWidget {
  const _KurumsalRaporKarti();

  @override
  State<_KurumsalRaporKarti> createState() => _KurumsalRaporKartiState();
}

class _KurumsalRaporKartiState extends State<_KurumsalRaporKarti> {
  late final TextEditingController _raporNo;
  late final TextEditingController _ozet;

  @override
  void initState() {
    super.initState();
    final model = context.read<ExpertizProvider>().adim5Model;
    _raporNo = TextEditingController(text: model?.kurumsalRaporNo ?? '');
    _ozet = TextEditingController(text: model?.kurumsalSonucOzeti ?? '');
  }

  @override
  void dispose() {
    _raporNo.dispose();
    _ozet.dispose();
    super.dispose();
  }

  Future<void> _yukle(List<int> bytes, String ad) async {
    final provider = context.read<ExpertizProvider>();
    final messenger = ScaffoldMessenger.of(context);
    final renk = context.renkler; // await sonrası bağlam kullanılmaz
    try {
      final medya = await provider.kurumsalRaporYukle(bytes: bytes, dosyaAdi: ad);
      messenger.showSnackBar(SnackBar(
        content: Text(medya.resimMi
            ? 'Kurumsal rapor fotoğrafı eklendi. "Rapordan oku" ile bilgileri aktarabilirsiniz.'
            : 'Kurumsal rapor dosyaya eklendi'),
        backgroundColor: renk.birincilMetin,
        action: medya.resimMi && mounted
            ? SnackBarAction(
                label: 'Rapordan oku',
                textColor: Colors.white,
                onPressed: () {
                  if (mounted) _rapordanOku();
                },
              )
            : null,
      ));
    } catch (e) {
      messenger.showSnackBar(SnackBar(
          content: Text('Yüklenemedi: $e'),
          backgroundColor: renk.tehlike));
    }
  }

  Future<void> _rapordanOku() async {
    final provider = context.read<ExpertizProvider>();
    final messenger = ScaffoldMessenger.of(context);
    final renk = context.renkler;
    try {
      final okuma = await provider.kurumsalRapordanOku();
      if (!mounted) return;
      final aktarilsin = await showDialog<bool>(
        context: context,
        builder: (_) => KurumsalOkumaDialog(
          okuma: okuma,
          mevcutParcalar: provider.adim4Model?.parcaDurumlari ?? const {},
          mevcutTramerTutar: provider.adim1Model?.hasarKayitToplamTutar,
          mevcutTramerAdet: provider.adim1Model?.hasarKayitAdet,
        ),
      );
      if (aktarilsin == true && mounted) {
        final sayi = provider.kurumsalOkumayiBosAlanlaraAktar(okuma);
        final yeniOzet = provider.adim5Model?.kurumsalSonucOzeti ?? '';
        if (_ozet.text != yeniOzet) {
          _ozet.text = yeniOzet;
        }
        messenger.showSnackBar(SnackBar(
          content: Text(sayi > 0
              ? '$sayi boş alan rapordan aktarıldı. İşlemli parçalar için fotoğraf çekmeyi unutmayın.'
              : 'Aktarılacak yeni boş alan bulunmadı; mevcut seçimleriniz korundu.'),
          backgroundColor: renk.birincilMetin,
        ));
      }
    } catch (e) {
      messenger.showSnackBar(SnackBar(
        content: Text('Rapordan okunamadı: $e'),
        backgroundColor: renk.tehlike,
      ));
    }
  }

  Future<void> _dosyaSec() async {
    final result = await FilePicker.platform.pickFiles(
      type: FileType.custom,
      allowedExtensions: const ['pdf', 'jpg', 'jpeg', 'png', 'webp', 'heic'],
      withData: true,
    );
    final file = result?.files.single;
    if (file == null) return;
    final bytes = file.bytes;
    if (bytes == null) {
      if (!mounted) return;
      ScaffoldMessenger.of(context)
          .showSnackBar(const SnackBar(content: Text('Dosya okunamadı')));
      return;
    }
    await _yukle(bytes, file.name);
  }

  Future<void> _fotografCek() async {
    final foto = await ImagePicker().pickImage(
        source: ImageSource.camera, imageQuality: 85, maxWidth: 2400);
    if (foto == null) return;
    await _yukle(await foto.readAsBytes(),
        foto.name.isNotEmpty ? foto.name : 'kurumsal_rapor.jpg');
  }

  Future<void> _ac(RaporMedya medya) async {
    final provider = context.read<ExpertizProvider>();
    final messenger = ScaffoldMessenger.of(context);
    if (medya.resimMi) {
      showDialog<void>(
        context: context,
        builder: (_) => Dialog(
            child: InteractiveViewer(
                child: Image.network(provider.medyaUrl(medya)))),
      );
      return;
    }
    try {
      final bytes = await provider.api.downloadBytes(medya.url);
      await Printing.layoutPdf(
          onLayout: (_) async => Uint8List.fromList(bytes),
          name: medya.dosyaAdi ?? 'rapor.pdf');
    } catch (e) {
      messenger.showSnackBar(SnackBar(content: Text('Dosya açılamadı: $e')));
    }
  }

  Future<void> _tarihSec() async {
    final provider = context.read<ExpertizProvider>();
    final secilen = await showDatePicker(
      context: context,
      initialDate: provider.adim5Model?.kurumsalRaporTarihi ?? DateTime.now(),
      firstDate: DateTime.now().subtract(const Duration(days: 60)),
      lastDate: DateTime.now(),
    );
    if (secilen != null) {
      provider.updateAdim5(
          provider.adim5Model!.copyWith(kurumsalRaporTarihi: secilen));
    }
  }

  @override
  Widget build(BuildContext context) {
    final provider = context.watch<ExpertizProvider>();
    final model = provider.adim5Model!;
    final raporlar = provider.kurumsalRaporlar;
    final zorunlu = provider.kurumsalZorunlu;
    final duzenlenebilir = provider.duzenlenebilir;
    final yukleniyor =
        provider.yukleniyor(ExpertizProvider.bolumKurumsal, 'rapor');
    final fotolar = provider.kurumsalFotograflar;
    final yalnizPdfVar = raporlar.isNotEmpty && fotolar.isEmpty;
    final okunuyor = provider.kurumsalOkunuyor;

    return Card(
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(12),
        side: BorderSide(
            color: zorunlu && raporlar.isEmpty
                ? context.renkler.tehlike
                : context.renkler.girdiKenarlik),
      ),
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Text('Kurumsal Ekspertiz Raporu',
                style: TextStyle(fontSize: 18, fontWeight: FontWeight.bold)),
            const SizedBox(height: 8),
            if (zorunlu) ...[
              Text(
                'Müşteri kurumsal ekspertiz talep etti: ${provider.kurumsalFirma.isEmpty ? 'Anlaşmalı firma' : provider.kurumsalFirma}'
                '${provider.kurumsalPaket.isEmpty ? '' : ' – ${provider.kurumsalPaket}'}',
                style: const TextStyle(fontWeight: FontWeight.w600),
              ),
              const SizedBox(height: 4),
              const Text(
                'Firmanın hazırladığı raporu (PDF veya fotoğraf) dosyaya ekleyin. Rapor eklenmeden gönderilemez.',
                style: TextStyle(fontSize: 12),
              ),
            ] else
              const Text(
                'Bu talepte kurumsal ekspertiz paketi yok. İsterseniz ek belge ekleyebilirsiniz.',
                style: TextStyle(fontSize: 12),
              ),
            const SizedBox(height: 12),
            for (final medya in raporlar)
              ListTile(
                contentPadding: EdgeInsets.zero,
                leading: Icon(medya.pdfMi ? LucideIcons.fileText : LucideIcons.image,
                    color: context.renkler.tehlike),
                title: Text(medya.dosyaAdi ?? 'Kurumsal rapor'),
                subtitle: Text(
                  medya.olusturulma == null
                      ? ''
                      : DateFormat('dd.MM.yyyy HH:mm')
                          .format(medya.olusturulma!.toLocal()),
                ),
                onTap: () => _ac(medya),
                trailing: duzenlenebilir
                    ? IconButton(
                        icon: const Icon(LucideIcons.trash2),
                        onPressed: () async {
                          final messenger = ScaffoldMessenger.of(context);
                          try {
                            await provider.medyaSil(medya);
                          } catch (e) {
                            messenger.showSnackBar(
                                SnackBar(content: Text('Silinemedi: $e')));
                          }
                        },
                      )
                    : null,
              ),
            if (duzenlenebilir)
              Wrap(
                spacing: 8,
                runSpacing: 8,
                children: [
                  FilledButton.icon(
                    onPressed: yukleniyor ? null : _dosyaSec,
                    icon: yukleniyor
                        ? const SizedBox(
                            width: 16,
                            height: 16,
                            child: CircularProgressIndicator(strokeWidth: 2))
                        : const Icon(LucideIcons.fileUp),
                    label: const Text('PDF / Dosya Ekle'),
                  ),
                  OutlinedButton.icon(
                    onPressed: yukleniyor ? null : _fotografCek,
                    icon: const Icon(LucideIcons.scanLine),
                    label: const Text('Kağıt Raporu Fotoğrafla'),
                  ),
                  if (fotolar.isNotEmpty)
                    FilledButton.tonalIcon(
                      onPressed: (yukleniyor || okunuyor) ? null : _rapordanOku,
                      icon: okunuyor
                          ? const SizedBox(
                              width: 16,
                              height: 16,
                              child: CircularProgressIndicator(strokeWidth: 2),
                            )
                          : const Icon(LucideIcons.sparkles),
                      label: Text(okunuyor ? 'Okunuyor…' : 'Rapordan oku'),
                    ),
                ],
              ),
            if (duzenlenebilir && yalnizPdfVar) ...[
              const SizedBox(height: 8),
              Text(
                'Sistemin okuması için raporun sayfalarını fotoğraflayın.',
                style: TextStyle(fontSize: 12, color: context.renkler.metinIkincil),
              ),
            ],
            if (zorunlu) ...[
              const SizedBox(height: 16),
              TextField(
                controller: _raporNo,
                enabled: duzenlenebilir,
                decoration: const InputDecoration(
                    labelText: 'Kurumsal rapor numarası *',
                    border: OutlineInputBorder()),
                onChanged: (v) => provider.updateAdim5(
                    provider.adim5Model!.copyWith(kurumsalRaporNo: v.trim())),
              ),
              const SizedBox(height: 8),
              InkWell(
                onTap: duzenlenebilir ? _tarihSec : null,
                child: InputDecorator(
                  decoration: const InputDecoration(
                      labelText: 'Rapor tarihi', border: OutlineInputBorder()),
                  child: Text(
                    model.kurumsalRaporTarihi == null
                        ? 'Seçilmedi'
                        : DateFormat('dd.MM.yyyy')
                            .format(model.kurumsalRaporTarihi!),
                  ),
                ),
              ),
              const SizedBox(height: 8),
              TextField(
                controller: _ozet,
                enabled: duzenlenebilir,
                maxLines: 3,
                decoration: const InputDecoration(
                  labelText: 'Firma raporunun sonuç özeti',
                  hintText:
                      'Ör. motor ve şanzıman sorunsuz, ön sol çamurluk boyalı...',
                  border: OutlineInputBorder(),
                ),
                onChanged: (v) => provider.updateAdim5(
                    provider.adim5Model!.copyWith(kurumsalSonucOzeti: v)),
              ),
            ],
          ],
        ),
      ),
    );
  }
}

class _BelgeKontrolu extends StatelessWidget {
  final bool duzenlenebilir;
  const _BelgeKontrolu({required this.duzenlenebilir});

  @override
  Widget build(BuildContext context) {
    final provider = context.watch<ExpertizProvider>();
    final m = provider.adim5Model!;
    Widget satir(String baslik, bool? deger, void Function(bool) onChanged) {
      return SwitchListTile(
        contentPadding: EdgeInsets.zero,
        title: Text(baslik),
        subtitle: Text(
            deger == null ? 'Kontrol edilmedi' : (deger ? 'Mevcut' : 'Yok')),
        value: deger ?? false,
        onChanged: duzenlenebilir ? onChanged : null,
      );
    }

    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Text('Belge Kontrolü',
                style: TextStyle(fontSize: 18, fontWeight: FontWeight.bold)),
            satir('Ruhsat', m.ruhsatDosyasiVar,
                (v) => provider.updateAdim5(m.copyWith(ruhsatDosyasiVar: v))),
            satir('Bakım defteri / servis kayıtları', m.bakimDefteriVar,
                (v) => provider.updateAdim5(m.copyWith(bakimDefteriVar: v))),
            satir('Sigorta / kasko poliçesi', m.sigortaPolicesiVar,
                (v) => provider.updateAdim5(m.copyWith(sigortaPolicesiVar: v))),
            satir('Muayene belgesi', m.muayeneBelgesiVar,
                (v) => provider.updateAdim5(m.copyWith(muayeneBelgesiVar: v))),
          ],
        ),
      ),
    );
  }
}

/// Kurumsal rapordan veya sürüş testinden mekanik özet (opsiyonel)
class _MekanikOzet extends StatelessWidget {
  final bool duzenlenebilir;
  const _MekanikOzet({required this.duzenlenebilir});

  @override
  Widget build(BuildContext context) {
    final provider = context.watch<ExpertizProvider>();
    final m = provider.adim5Model!;
    final satirlar = <(String, String?, void Function(String?))>[
      (
        'Motor',
        m.motorDurumu,
        (v) =>
            provider.updateAdim5(provider.adim5Model!.copyWith(motorDurumu: v))
      ),
      (
        'Şanzıman',
        m.sanzimanDurumu,
        (v) => provider
            .updateAdim5(provider.adim5Model!.copyWith(sanzimanDurumu: v))
      ),
      (
        'Fren sistemi',
        m.frenSistemi,
        (v) =>
            provider.updateAdim5(provider.adim5Model!.copyWith(frenSistemi: v))
      ),
      (
        'Direksiyon / yürüyen',
        m.direksiyonSistemi,
        (v) => provider
            .updateAdim5(provider.adim5Model!.copyWith(direksiyonSistemi: v))
      ),
      (
        'Elektrik / OBD',
        m.elektrikSistemi,
        (v) => provider
            .updateAdim5(provider.adim5Model!.copyWith(elektrikSistemi: v))
      ),
    ];
    const secenekler = [
      KontrolDurumu.iyi,
      KontrolDurumu.orta,
      KontrolDurumu.sorunlu,
      KontrolDurumu.kotu
    ];

    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Text('Mekanik Özet (opsiyonel)',
                style: TextStyle(fontSize: 18, fontWeight: FontWeight.bold)),
            const Text('Kurumsal rapordaki veya test sürüşündeki sonuçlar.',
                style: TextStyle(fontSize: 12)),
            const SizedBox(height: 8),
            for (final (baslik, deger, onChanged) in satirlar)
              Padding(
                padding: const EdgeInsets.symmetric(vertical: 6),
                child: LayoutBuilder(builder: (context, constraints) {
                  final choices = Wrap(
                    spacing: 6,
                    runSpacing: 6,
                    children: secenekler.map((s) {
                      final secili = deger == s;
                      return ChoiceChip(
                        label: Text(KontrolDurumu.etiket(s)),
                        selected: secili,
                        selectedColor:
                            DurumSecenekleri.kontrol.temaRengi(context, s).withValues(alpha: .25),
                        onSelected: duzenlenebilir
                            ? (_) => onChanged(secili ? null : s)
                            : null,
                      );
                    }).toList(),
                  );
                  if (constraints.maxWidth < 560) {
                    return Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(baslik,
                              style:
                                  const TextStyle(fontWeight: FontWeight.w600)),
                          const SizedBox(height: 6),
                          choices
                        ]);
                  }
                  return Row(children: [
                    SizedBox(width: 150, child: Text(baslik)),
                    Expanded(child: choices)
                  ]);
                }),
              ),
          ],
        ),
      ),
    );
  }
}

class _PersonelDegerlendirmesi extends StatelessWidget {
  final bool duzenlenebilir;
  const _PersonelDegerlendirmesi({required this.duzenlenebilir});

  @override
  Widget build(BuildContext context) {
    final provider = context.watch<ExpertizProvider>();
    final m = provider.adim5Model!;
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Text('Personel Değerlendirmesi',
                style: TextStyle(fontSize: 18, fontWeight: FontWeight.bold)),
            const SizedBox(height: 8),
            Text(
                'Genel puan: ${m.genelPuan == null ? 'verilmedi' : m.genelPuan!.toStringAsFixed(0)} / 100'),
            Slider(
              value: m.genelPuan ?? 0,
              min: 0,
              max: 100,
              divisions: 20,
              label: (m.genelPuan ?? 0).toStringAsFixed(0),
              onChanged: duzenlenebilir
                  ? (v) => provider.updateAdim5(m.copyWith(genelPuan: v))
                  : null,
            ),
            GenelNotAlani(
              deger: m.ozetNot ?? '',
              etiket: 'Müşteriye özet (raporda görünür)',
              duzenlenebilir: duzenlenebilir,
              onChanged: (v) => provider
                  .updateAdim5(provider.adim5Model!.copyWith(ozetNot: v)),
            ),
            const SizedBox(height: 8),
            GenelNotAlani(
              deger: m.oneriler ?? '',
              etiket: 'Öneriler',
              duzenlenebilir: duzenlenebilir,
              onChanged: (v) => provider
                  .updateAdim5(provider.adim5Model!.copyWith(oneriler: v)),
            ),
          ],
        ),
      ),
    );
  }
}

/// Gönderim öncesi tüm adımların özeti
class _GonderimOzeti extends StatelessWidget {
  const _GonderimOzeti();

  @override
  Widget build(BuildContext context) {
    final provider = context.watch<ExpertizProvider>();
    return Card(
      color: context.renkler.yuzeyIkincil,
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Text('Gönderim Özeti',
                style: TextStyle(fontSize: 18, fontWeight: FontWeight.bold)),
            const SizedBox(height: 8),
            for (var step = 1; step <= 5; step++)
              ListTile(
                dense: true,
                contentPadding: EdgeInsets.zero,
                leading: Icon(
                  provider.adimGecerli(step)
                      ? LucideIcons.circleCheck
                      : LucideIcons.circleAlert,
                  color:
                      provider.adimGecerli(step) ? context.renkler.birincilMetin : context.renkler.uyari,
                ),
                title: Text('$step. ${ExpertizProvider.stepTitles[step - 1]}'),
                subtitle: provider.adimGecerli(step)
                    ? null
                    : Text('${provider.adimEksikleri(step).length} eksik'),
                onTap: () => provider.goToStep(step),
              ),
            const Divider(),
            Text('Kaydedilen fotoğraf: ${provider.toplamFotograf}'),
            Text('Kurumsal rapor dosyası: ${provider.kurumsalRaporlar.length}'),
            if (provider.taslakKayitZamani != null)
              Text(
                'Son taslak kaydı: ${DateFormat('HH:mm:ss').format(provider.taslakKayitZamani!.toLocal())}',
                style: const TextStyle(fontSize: 12),
              ),
            const SizedBox(height: 4),
            const Text(
              'Alttaki "Kaydet ve Gönder" ile rapor admin paneline düşer. Gönderildikten sonra değişiklik yapılamaz; '
              'admin reddederse düzeltme için size geri döner.',
              style: TextStyle(fontSize: 12),
            ),
          ],
        ),
      ),
    );
  }
}

/// Kurumsal rapordan yapay zekâ ile okunan bilgilerin onay ve aktarım diyaloğu.
class KurumsalOkumaDialog extends StatelessWidget {
  final Map<String, dynamic> okuma;
  final Map<String, String> mevcutParcalar;
  final double? mevcutTramerTutar;
  final int? mevcutTramerAdet;

  const KurumsalOkumaDialog({
    super.key,
    required this.okuma,
    this.mevcutParcalar = const {},
    this.mevcutTramerTutar,
    this.mevcutTramerAdet,
  });

  static String _parcaEtiket(String key) {
    for (final p in BoyaKaportaListesi.parcalar) {
      if (p.key == key) return p.label;
    }
    return key;
  }

  static String _tl(num? val) {
    if (val == null) return '-';
    return '${NumberFormat('#,###', 'tr_TR').format(val.round())} TL';
  }

  @override
  Widget build(BuildContext context) {
    final renk = context.renkler;
    final rawParts = okuma['parts'] is Map ? Map<String, dynamic>.from(okuma['parts'] as Map) : <String, dynamic>{};
    final rawBulgular = okuma['bulgular'] is List ? (okuma['bulgular'] as List).whereType<Map>().toList() : <Map>[];
    final okunamayanlar = okuma['okunamayan_alanlar'] is List
        ? (okuma['okunamayan_alanlar'] as List).map((e) => e.toString()).toList()
        : <String>[];
    final firmaAdi = okuma['firma_adi']?.toString();
    final raporTarihi = okuma['rapor_tarihi']?.toString();
    final tramerTutar = okuma['tramer_amount'] is num ? okuma['tramer_amount'] as num : null;
    final tramerAdet = okuma['tramer_count'] is num ? okuma['tramer_count'] as num : null;

    return AlertDialog(
      title: const Text('Kurumsal Rapordan Okunanlar'),
      content: SizedBox(
        width: 520,
        child: SingleChildScrollView(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            mainAxisSize: MainAxisSize.min,
            children: [
              Container(
                width: double.infinity,
                padding: const EdgeInsets.all(10),
                decoration: BoxDecoration(
                  color: renk.uyari.withValues(alpha: 0.12),
                  borderRadius: BorderRadius.circular(8),
                  border: Border.all(color: renk.uyari.withValues(alpha: 0.5)),
                ),
                child: Text(
                  'Yapay zekâ okudu; kontrol edip aktarın. Mevcut seçimlerinizin üzerine yazılmaz.',
                  style: TextStyle(fontSize: 13, fontWeight: FontWeight.w600, color: renk.uyari),
                ),
              ),
              if (firmaAdi != null || raporTarihi != null) ...[
                const SizedBox(height: 12),
                Text(
                  [
                    if (firmaAdi != null && firmaAdi.isNotEmpty) 'Firma: $firmaAdi',
                    if (raporTarihi != null && raporTarihi.isNotEmpty) 'Tarih: $raporTarihi',
                  ].join(' • '),
                  style: const TextStyle(fontWeight: FontWeight.w600),
                ),
              ],
              if (tramerTutar != null || tramerAdet != null) ...[
                const SizedBox(height: 12),
                const Text('Tramer Bilgisi', style: TextStyle(fontWeight: FontWeight.bold)),
                const SizedBox(height: 4),
                if (tramerTutar != null)
                  _farkSatiri(
                    context,
                    'Tramer tutarı',
                    _tl(tramerTutar),
                    mevcutTramerTutar != null && mevcutTramerTutar!.round() != tramerTutar.round()
                        ? _tl(mevcutTramerTutar)
                        : null,
                  ),
                if (tramerAdet != null)
                  _farkSatiri(
                    context,
                    'Tramer adedi',
                    '${tramerAdet.toInt()}',
                    mevcutTramerAdet != null && mevcutTramerAdet != tramerAdet.toInt()
                        ? '$mevcutTramerAdet'
                        : null,
                  ),
              ],
              if (rawParts.isNotEmpty) ...[
                const SizedBox(height: 12),
                Text('Boya / Kaporta (${rawParts.length} parça)',
                    style: const TextStyle(fontWeight: FontWeight.bold)),
                const SizedBox(height: 6),
                for (final entry in rawParts.entries)
                  _parcaSatiri(context, entry.key, entry.value.toString()),
              ],
              if (rawBulgular.isNotEmpty) ...[
                const SizedBox(height: 12),
                Text('Teknik Bulgular (${rawBulgular.length})',
                    style: const TextStyle(fontWeight: FontWeight.bold)),
                const SizedBox(height: 4),
                for (final b in rawBulgular)
                  Padding(
                    padding: const EdgeInsets.only(bottom: 4),
                    child: Text('• ${b['metin'] ?? ''}', style: const TextStyle(fontSize: 13)),
                  ),
              ],
              if (okunamayanlar.isNotEmpty) ...[
                const SizedBox(height: 12),
                Text(
                  'Okunamayan / belirsiz alanlar: ${okunamayanlar.map(_parcaEtiket).join(', ')}',
                  style: TextStyle(fontSize: 12, color: renk.metinIkincil),
                ),
              ],
            ],
          ),
        ),
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.of(context).pop(false),
          child: const Text('Vazgeç'),
        ),
        FilledButton(
          onPressed: () => Navigator.of(context).pop(true),
          child: const Text('Boş alanlara aktar'),
        ),
      ],
    );
  }

  Widget _parcaSatiri(BuildContext context, String key, String okunanDurum) {
    final mevcut = mevcutParcalar[key];
    final farkli = mevcut != null && mevcut.isNotEmpty && mevcut != okunanDurum;
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 3),
      child: Row(
        children: [
          Expanded(child: Text(_parcaEtiket(key), style: const TextStyle(fontSize: 13))),
          if (farkli) ...[
            Container(
              padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 2),
              margin: const EdgeInsets.only(right: 6),
              decoration: BoxDecoration(
                color: context.renkler.uyari.withValues(alpha: 0.14),
                borderRadius: BorderRadius.circular(6),
              ),
              child: Text(
                'Mevcut: ${ParcaDurumu.etiket(mevcut)}',
                style: TextStyle(fontSize: 11, color: context.renkler.uyari, fontWeight: FontWeight.w600),
              ),
            ),
          ],
          Container(
            padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 2),
            decoration: BoxDecoration(
              color: ParcaDurumu.renk(okunanDurum).withValues(alpha: 0.15),
              borderRadius: BorderRadius.circular(6),
            ),
            child: Text(
              ParcaDurumu.etiket(okunanDurum),
              style: TextStyle(fontSize: 12, fontWeight: FontWeight.w600, color: ParcaDurumu.renk(okunanDurum)),
            ),
          ),
        ],
      ),
    );
  }

  Widget _farkSatiri(BuildContext context, String etiket, String okunan, String? mevcut) {
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 2),
      child: Row(
        children: [
          Expanded(child: Text(etiket, style: const TextStyle(fontSize: 13))),
          if (mevcut != null)
            Padding(
              padding: const EdgeInsets.only(right: 8),
              child: Text('Mevcut: $mevcut',
                  style: TextStyle(fontSize: 12, color: context.renkler.uyari, fontWeight: FontWeight.w600)),
            ),
          Text(okunan, style: const TextStyle(fontSize: 13, fontWeight: FontWeight.w600)),
        ],
      ),
    );
  }
}
