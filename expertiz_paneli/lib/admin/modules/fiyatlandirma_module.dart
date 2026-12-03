/// FİYATLANDIRMA MODULE
///
/// YerimeBak hizmet bedeli, aylık araç enflasyonu (değerleme getirisi) ve
/// kurumsal ekspertiz firma / paket fiyat kataloğu. Değişiklikler müşteri
/// panelinde anında geçerli olur. Merkezi API: `/expertiz/admin/pricing`.
library;

import 'package:flutter/material.dart';
import 'package:lucide_icons_flutter/lucide_icons.dart';
import 'package:yerimebak_sistemleri/tema/renkler.dart';
import 'package:yerimebak_sistemleri/bilesenler/bilesenler.dart';
import '../../services/yerimebak_expertiz_api_service.dart';

class FiyatlandirmaModule extends StatefulWidget {
  const FiyatlandirmaModule({super.key, this.apiService});

  /// Testlerde sahte servis vermek için.
  final YerimebakExpertizApiService? apiService;

  @override
  State<FiyatlandirmaModule> createState() => _FiyatlandirmaModuleState();
}

class _FiyatlandirmaModuleState extends State<FiyatlandirmaModule> {
  static const _targetFirmCount = 10;

  late final YerimebakExpertizApiService _api;
  final _feeController = TextEditingController();
  final _inflationController = TextEditingController();
  final _inflationNoteController = TextEditingController();
  final _benzinController = TextEditingController();
  final _dizelController = TextEditingController();
  final _lpgController = TextEditingController();
  final _elektrikController = TextEditingController();
  final _fuelNoteController = TextEditingController();

  bool _loading = true;
  bool _saving = false;
  String? _error;
  double _vatRate = 0.2;
  Map<String, dynamic>? _inflation;
  Map<String, dynamic>? _fuelPrices;
  Map<String, dynamic>? _fuelAuto;
  List<Map<String, dynamic>> _firms = [];

  @override
  void initState() {
    super.initState();
    _api = widget.apiService ?? YerimebakExpertizApiService();
    _load();
  }

  @override
  void dispose() {
    _feeController.dispose();
    _inflationController.dispose();
    _inflationNoteController.dispose();
    _benzinController.dispose();
    _dizelController.dispose();
    _lpgController.dispose();
    _elektrikController.dispose();
    _fuelNoteController.dispose();
    super.dispose();
  }

  static List<Map<String, dynamic>> _maps(dynamic v) => (v as List? ?? const [])
      .whereType<Map>()
      .map((e) => Map<String, dynamic>.from(e))
      .toList();

  Future<void> _load() async {
    if (!mounted) return;
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final r = await _api.getAdminPricing();
      if (!mounted) return;
      final inflation = r['vehicle_inflation'] is Map
          ? Map<String, dynamic>.from(r['vehicle_inflation'] as Map)
          : null;
      final fuel = r['fuel_prices'] is Map
          ? Map<String, dynamic>.from(r['fuel_prices'] as Map)
          : null;
      final fuelAuto = r['fuel_prices_auto'] is Map
          ? Map<String, dynamic>.from(r['fuel_prices_auto'] as Map)
          : null;
      setState(() {
        _vatRate = (r['vat_rate'] as num?)?.toDouble() ?? 0.2;
        _inflation = inflation;
        _fuelPrices = fuel;
        _fuelAuto = fuelAuto;
        _firms = _maps(r['firms']);
        _feeController.text = _plain((r['service_fee_tl'] as num?) ?? 0);
        _inflationController.text = inflation == null
            ? ''
            : _plain(inflation['monthly_pct'] as num? ?? 0);
        _inflationNoteController.text = inflation?['note']?.toString() ?? '';
        _benzinController.text =
            fuel?['benzin'] is num ? _plain(fuel!['benzin'] as num) : '';
        _dizelController.text =
            fuel?['dizel'] is num ? _plain(fuel!['dizel'] as num) : '';
        _lpgController.text =
            fuel?['lpg'] is num ? _plain(fuel!['lpg'] as num) : '';
        _elektrikController.text =
            fuel?['elektrik'] is num ? _plain(fuel!['elektrik'] as num) : '';
        _fuelNoteController.text = fuel?['note']?.toString() ?? '';
        _loading = false;
      });
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _loading = false;
        _error = e.toString();
      });
    }
  }

  static String _plain(num v) =>
      v == v.roundToDouble() ? v.toInt().toString() : v.toString();

  /// 72.7 -> "72,70" (pompa fiyatı gösterimi).
  static String _tl2(num v) => v.toStringAsFixed(2).replaceAll('.', ',');

  String _fuelAutoText() {
    final auto = _fuelAuto;
    if (auto == null) {
      return "Otomatik fiyat henüz çekilmedi; ilk değerlemede Petrol Ofisi/Opet'ten çekilir.";
    }
    const etiketler = {'benzin': 'Benzin', 'dizel': 'Dizel', 'lpg': 'LPG'};
    final parcalar = [
      for (final e in etiketler.entries)
        if (auto[e.key] is num) '${e.value} ${_tl2(auto[e.key] as num)}',
    ];
    return 'Otomatik (raporlarda kullanılır): ${parcalar.join(' • ')} TL/L • '
        '${auto['effective_date'] ?? '-'}';
  }

  static double? _parse(String text) =>
      double.tryParse(text.trim().replaceAll('.', '').replaceAll(',', '.'));

  static String _tl(num value) {
    final parts = value.toDouble().toStringAsFixed(2).split('.');
    final digits =
        parts[0].replaceAllMapped(RegExp(r'\B(?=(\d{3})+(?!\d))'), (_) => '.');
    return parts[1] == '00' ? '$digits TL' : '$digits,${parts[1]} TL';
  }

  void _toast(String message, {bool error = false}) {
    if (!mounted) return;
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(
          content: Text(message),
          backgroundColor:
              error ? context.renkler.tehlike : context.renkler.birincilMetin),
    );
  }

  String _err(Object e) => e is ApiException ? e.message : e.toString();

  Future<void> _run(Future<void> Function() action, String success) async {
    setState(() => _saving = true);
    try {
      await action();
      _toast(success);
      await _load();
    } catch (e) {
      _toast(_err(e), error: true);
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  Future<void> _saveFee() async {
    final fee = _parse(_feeController.text);
    if (fee == null || fee < 0) {
      _toast('Geçerli bir hizmet bedeli girin', error: true);
      return;
    }
    await _run(() => _api.updatePricingSettings(serviceFeeTl: fee),
        'Hizmet bedeli güncellendi');
  }

  Future<void> _saveInflation() async {
    final rate =
        double.tryParse(_inflationController.text.trim().replaceAll(',', '.'));
    if (rate == null) {
      _toast('Aylık enflasyon oranını girin (ör. 2,5)', error: true);
      return;
    }
    await _run(
      () => _api.updatePricingSettings(
          inflationMonthlyPct: rate,
          inflationNote: _inflationNoteController.text.trim()),
      'Araç enflasyonu güncellendi',
    );
  }

  Future<void> _saveFuelPrices() async {
    double? parseOpt(TextEditingController c) {
      final t = c.text.trim();
      if (t.isEmpty) return null;
      return double.tryParse(t.replaceAll(',', '.'));
    }

    final benzin = parseOpt(_benzinController);
    final dizel = parseOpt(_dizelController);
    final lpg = parseOpt(_lpgController);
    final elektrik = parseOpt(_elektrikController);
    if (benzin == null && dizel == null && lpg == null && elektrik == null) {
      _toast('En az bir yakıt fiyatı girin', error: true);
      return;
    }
    await _run(
      () => _api.updatePricingSettings(fuelPrices: {
        'benzin': benzin,
        'dizel': dizel,
        'lpg': lpg,
        'elektrik': elektrik,
        'note': _fuelNoteController.text.trim(),
      }),
      'Yakıt fiyatları güncellendi',
    );
  }

  Future<Map<String, String>?> _formDialog(
      String title, List<(String, String, String)> fields) {
    final controllers = {
      for (final f in fields) f.$1: TextEditingController(text: f.$3)
    };
    return showDialog<Map<String, String>>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        title: Text(title),
        scrollable: true,
        content: SizedBox(
          width: 420,
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: fields
                .map((f) => TextField(
                      controller: controllers[f.$1],
                      decoration: InputDecoration(labelText: f.$2),
                      keyboardType: f.$1 == 'price'
                          ? const TextInputType.numberWithOptions(decimal: true)
                          : null,
                    ))
                .toList(),
          ),
        ),
        actions: [
          TextButton(
              onPressed: () => Navigator.pop(dialogContext),
              child: const Text('Vazgeç')),
          FilledButton(
            onPressed: () => Navigator.pop(dialogContext, {
              for (final e in controllers.entries) e.key: e.value.text.trim()
            }),
            child: const Text('Kaydet'),
          ),
        ],
      ),
    ).whenComplete(() {
      // Kapanış animasyonu bittikten sonra
      Future.delayed(const Duration(milliseconds: 400), () {
        for (final c in controllers.values) {
          c.dispose();
        }
      });
    });
  }

  Future<void> _addFirm() async {
    final values = await _formDialog('Firma ekle', [
      ('name', 'Firma adı', ''),
      ('source_url', 'Fiyat kaynağı (web sayfası)', '')
    ]);
    if (values == null || (values['name'] ?? '').isEmpty) return;
    await _run(
        () => _api.createFirm(values['name']!, sourceUrl: values['source_url']),
        'Firma eklendi');
  }

  Future<void> _editFirm(Map<String, dynamic> firm) async {
    final values = await _formDialog('Firmayı düzenle', [
      ('name', 'Firma adı', firm['name']?.toString() ?? ''),
      (
        'source_url',
        'Fiyat kaynağı (web sayfası)',
        firm['source_url']?.toString() ?? ''
      ),
    ]);
    if (values == null || (values['name'] ?? '').isEmpty) return;
    await _run(
        () => _api.updateFirm(firm['id'] as String,
            {'name': values['name'], 'source_url': values['source_url']}),
        'Firma güncellendi');
  }

  Future<void> _packageDialog(Map<String, dynamic> firm,
      [Map<String, dynamic>? pkg]) async {
    final values = await _formDialog(
        pkg == null ? '${firm['name']} — paket ekle' : 'Paketi düzenle', [
      ('name', 'Paket adı', pkg?['name']?.toString() ?? ''),
      (
        'price',
        'Fiyat (TL, KDV dahil)',
        pkg == null ? '' : _plain(pkg['price'] as num)
      ),
      (
        'features',
        'Kapsam (virgülle ayırın)',
        ((pkg?['features'] as List?) ?? const []).join(', ')
      ),
    ]);
    if (values == null) return;
    final price = _parse(values['price'] ?? '');
    if ((values['name'] ?? '').isEmpty || price == null || price <= 0) {
      _toast('Paket adı ve geçerli bir fiyat girin', error: true);
      return;
    }
    final features = (values['features'] ?? '')
        .split(',')
        .map((e) => e.trim())
        .where((e) => e.isNotEmpty)
        .toList();
    if (pkg == null) {
      await _run(
          () => _api.createPackage(firm['id'] as String,
              name: values['name']!, price: price, features: features),
          'Paket eklendi');
    } else {
      await _run(
        () => _api.updatePackage(firm['id'] as String, pkg['id'] as String,
            {'name': values['name'], 'price': price, 'features': features}),
        'Paket güncellendi',
      );
    }
  }

  @override
  Widget build(BuildContext context) {
    final textColor = context.renkler.metin;
    final subColor = context.renkler.metinIkincil;
    final cardColor = context.renkler.yuzey;

    if (_loading) {
      return const Padding(
          padding: EdgeInsets.all(24),
          child: Column(children: [
            YbIskelet(height: 80),
            SizedBox(height: 16),
            YbIskelet(height: 80),
            SizedBox(height: 16),
            YbIskelet(height: 80)
          ]));
    }
    if (_error != null) {
      return Center(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Icon(LucideIcons.circleAlert,
                color: context.renkler.tehlike, size: 48),
            const SizedBox(height: 12),
            Text('Fiyatlandırma yüklenemedi',
                style: TextStyle(
                    fontSize: 16,
                    fontWeight: FontWeight.bold,
                    color: textColor)),
            const SizedBox(height: 8),
            Text(_error!,
                textAlign: TextAlign.center,
                style: TextStyle(color: context.renkler.metinIkincil)),
            const SizedBox(height: 16),
            FilledButton.icon(
                onPressed: _load,
                icon: const Icon(LucideIcons.refreshCw),
                label: const Text('Tekrar Dene')),
          ],
        ),
      );
    }

    final activeFirms = _firms
        .where((f) =>
            f['active'] == true &&
            _maps(f['packages']).any((p) => p['active'] == true))
        .length;
    final monthly =
        double.tryParse(_inflationController.text.replaceAll(',', '.'));

    return RefreshIndicator(
      onRefresh: _load,
      child: ListView(
        physics: const AlwaysScrollableScrollPhysics(),
        padding: const EdgeInsets.all(20),
        children: [
          Row(
            children: [
              Expanded(
                  child: Text('Fiyatlandırma',
                      style: TextStyle(
                          fontSize: 24,
                          fontWeight: FontWeight.bold,
                          color: textColor))),
              IconButton(
                  onPressed: _load,
                  icon: const Icon(LucideIcons.refreshCw),
                  tooltip: 'Yenile'),
            ],
          ),
          Text('Değişiklikler müşteri panelinde hemen geçerli olur.',
              style: TextStyle(color: subColor)),
          const SizedBox(height: 16),

          // HİZMET BEDELİ
          YbKart(
            padding: EdgeInsets.zero,
            child: Padding(
              padding: const EdgeInsets.all(16),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text('YerimeBak hizmet bedeli',
                      style: TextStyle(
                          fontSize: 16,
                          fontWeight: FontWeight.bold,
                          color: textColor)),
                  const SizedBox(height: 4),
                  Text(
                      'KDV hariç tutardır; KDV %${(_vatRate * 100).round()} yalnız hizmet bedeline eklenir. Firma paket fiyatlarını KDV dahil girin.',
                      style: TextStyle(fontSize: 13, color: subColor)),
                  const SizedBox(height: 12),
                  Wrap(
                    spacing: 12,
                    runSpacing: 12,
                    crossAxisAlignment: WrapCrossAlignment.center,
                    children: [
                      SizedBox(
                        width: 200,
                        child: TextField(
                          key: const Key('serviceFeeField'),
                          controller: _feeController,
                          keyboardType: const TextInputType.numberWithOptions(
                              decimal: true),
                          decoration: const InputDecoration(
                              labelText: 'Hizmet bedeli',
                              suffixText: 'TL',
                              isDense: true),
                        ),
                      ),
                      FilledButton(
                          onPressed: _saving ? null : _saveFee,
                          child: const Text('Kaydet')),
                    ],
                  ),
                ],
              ),
            ),
          ),
          const SizedBox(height: 12),

          // ARAÇ ENFLASYONU
          YbKart(
            padding: EdgeInsets.zero,
            child: Padding(
              padding: const EdgeInsets.all(16),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text('Aylık araç enflasyonu',
                      style: TextStyle(
                          fontSize: 16,
                          fontWeight: FontWeight.bold,
                          color: textColor)),
                  const SizedBox(height: 4),
                  Text(
                    _inflation == null
                        ? 'Henüz girilmedi: müşteri değerlemelerinde 6 aylık / yıllık getiri gösterilmez.'
                        : 'Son güncelleme: ${_inflation!['effective_date'] ?? '-'}'
                            '${_inflation!['updated_by'] != null ? ' • ${_inflation!['updated_by']}' : ''}',
                    style: TextStyle(
                        fontSize: 13,
                        color: _inflation == null
                            ? context.renkler.uyari
                            : subColor),
                  ),
                  const SizedBox(height: 12),
                  Wrap(
                    spacing: 12,
                    runSpacing: 8,
                    crossAxisAlignment: WrapCrossAlignment.center,
                    children: [
                      SizedBox(
                        width: 160,
                        child: TextField(
                          key: const Key('inflationField'),
                          controller: _inflationController,
                          onChanged: (_) => setState(() {}),
                          keyboardType: const TextInputType.numberWithOptions(
                              decimal: true, signed: true),
                          decoration: const InputDecoration(
                              labelText: 'Aylık oran',
                              suffixText: '%',
                              isDense: true),
                        ),
                      ),
                      SizedBox(
                        width: 260,
                        child: TextField(
                          controller: _inflationNoteController,
                          decoration: const InputDecoration(
                              labelText: 'Kaynak (ör. TÜİK / ODMD Eylül)',
                              isDense: true),
                        ),
                      ),
                      FilledButton(
                          onPressed: _saving ? null : _saveInflation,
                          child: const Text('Kaydet')),
                    ],
                  ),
                  if (monthly != null) ...[
                    const SizedBox(height: 8),
                    Text(
                      'Yıllık karşılığı ≈ %${((_pow(1 + monthly / 100, 12) - 1) * 100).toStringAsFixed(1)}',
                      style: TextStyle(fontSize: 13, color: subColor),
                    ),
                  ],
                ],
              ),
            ),
          ),
          const SizedBox(height: 12),

          // GÜNCEL YAKIT FİYATLARI (Modül 4 yıllık maliyet hesabı)
          YbKart(
            padding: EdgeInsets.zero,
            child: Padding(
              padding: const EdgeInsets.all(16),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text('Güncel yakıt fiyatları',
                      style: TextStyle(
                          fontSize: 16,
                          fontWeight: FontWeight.bold,
                          color: textColor)),
                  const SizedBox(height: 4),
                  // Otomatik pompa fiyatı (04.12.2026): raporlar önce bunu kullanır; aşağıdaki alanlar yedektir.
                  Text(
                    key: const Key('fuelAutoInfo'),
                    _fuelAutoText(),
                    style: TextStyle(
                        fontSize: 13,
                        fontWeight: FontWeight.w600,
                        color: _fuelAuto == null ? context.renkler.uyari : textColor),
                  ),
                  const SizedBox(height: 4),
                  Text(
                    _fuelPrices == null
                        ? 'Elle girilen yedek fiyat yok. Otomatik çekim çalışmazsa ya da elektrik için aşağıdan girebilirsiniz.'
                        : 'Elle girilen yedek: ${_fuelPrices!['effective_date'] ?? '-'}'
                            '${_fuelPrices!['updated_by'] != null ? ' • ${_fuelPrices!['updated_by']}' : ''}',
                    style: TextStyle(
                        fontSize: 13,
                        color: subColor),
                  ),
                  const SizedBox(height: 12),
                  Wrap(
                    spacing: 12,
                    runSpacing: 8,
                    crossAxisAlignment: WrapCrossAlignment.center,
                    children: [
                      SizedBox(
                        width: 140,
                        child: TextField(
                          key: const Key('fuelBenzinField'),
                          controller: _benzinController,
                          keyboardType: const TextInputType.numberWithOptions(
                              decimal: true),
                          decoration: const InputDecoration(
                              labelText: 'Benzin',
                              suffixText: 'TL/L',
                              isDense: true),
                        ),
                      ),
                      SizedBox(
                        width: 140,
                        child: TextField(
                          key: const Key('fuelDizelField'),
                          controller: _dizelController,
                          keyboardType: const TextInputType.numberWithOptions(
                              decimal: true),
                          decoration: const InputDecoration(
                              labelText: 'Dizel',
                              suffixText: 'TL/L',
                              isDense: true),
                        ),
                      ),
                      SizedBox(
                        width: 140,
                        child: TextField(
                          key: const Key('fuelLpgField'),
                          controller: _lpgController,
                          keyboardType: const TextInputType.numberWithOptions(
                              decimal: true),
                          decoration: const InputDecoration(
                              labelText: 'LPG',
                              suffixText: 'TL/L',
                              isDense: true),
                        ),
                      ),
                      SizedBox(
                        width: 150,
                        child: TextField(
                          key: const Key('fuelElektrikField'),
                          controller: _elektrikController,
                          keyboardType: const TextInputType.numberWithOptions(
                              decimal: true),
                          decoration: const InputDecoration(
                              labelText: 'Elektrik',
                              suffixText: 'TL/kWh',
                              isDense: true),
                        ),
                      ),
                      SizedBox(
                        width: 240,
                        child: TextField(
                          controller: _fuelNoteController,
                          decoration: const InputDecoration(
                              labelText: 'Kaynak notu (ör. EPDK / Opet)',
                              isDense: true),
                        ),
                      ),
                      FilledButton(
                          key: const Key('saveFuelPricesButton'),
                          onPressed: _saving ? null : _saveFuelPrices,
                          child: const Text('Yakıt fiyatlarını kaydet')),
                    ],
                  ),
                ],
              ),
            ),
          ),
          const SizedBox(height: 20),

          // FİRMALAR
          Row(
            children: [
              Expanded(
                child: Text('Kurumsal ekspertiz firmaları',
                    style: TextStyle(
                        fontSize: 18,
                        fontWeight: FontWeight.bold,
                        color: textColor)),
              ),
              FilledButton.icon(
                  onPressed: _saving ? null : _addFirm,
                  icon: const Icon(LucideIcons.plus),
                  label: const Text('Firma Ekle')),
            ],
          ),
          const SizedBox(height: 8),
          if (activeFirms < _targetFirmCount)
            Container(
              padding: const EdgeInsets.all(12),
              margin: const EdgeInsets.only(bottom: 8),
              decoration: BoxDecoration(
                color: context.renkler.uyari.withValues(alpha: 0.12),
                borderRadius: BorderRadius.circular(10),
              ),
              child: Text(
                'Müşteriye $activeFirms firma gösteriliyor (hedef $_targetFirmCount). '
                'Başlangıç fiyatları internetteki kaynaklardan alındı; firmalardan teyit edip "Doğrulandı" işaretleyin.',
                style: const TextStyle(fontSize: 13),
              ),
            ),
          ..._firms
              .map((firm) => _buildFirm(firm, cardColor, textColor, subColor)),
        ],
      ),
    );
  }

  static double _pow(double base, int exp) {
    var result = 1.0;
    for (var i = 0; i < exp; i++) {
      result *= base;
    }
    return result;
  }

  Widget _buildFirm(Map<String, dynamic> firm, Color cardColor, Color textColor,
      Color? subColor) {
    final active = firm['active'] == true;
    final verified = firm['verified'] == true;
    final packages = _maps(firm['packages']);
    return YbKart(
      padding: EdgeInsets.zero,
      child: Opacity(
        opacity: active ? 1 : 0.55,
        child: Padding(
          padding: const EdgeInsets.all(12),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(firm['name']?.toString() ?? '',
                  style: TextStyle(
                      fontSize: 16,
                      fontWeight: FontWeight.bold,
                      color: textColor)),
              if ((firm['source_url'] ?? '').toString().isNotEmpty)
                Text('Kaynak: ${firm['source_url']}',
                    style: TextStyle(fontSize: 13, color: subColor)),
              const SizedBox(height: 8),
              Wrap(
                  spacing: 6,
                  runSpacing: 6,
                  crossAxisAlignment: WrapCrossAlignment.center,
                  children: [
                    FilterChip(
                        label: Text(verified ? 'Doğrulandı' : 'Doğrulanmadı'),
                        selected: verified,
                        onSelected: _saving
                            ? null
                            : (v) => _run(
                                () => _api.updateFirm(
                                    firm['id'] as String, {'verified': v}),
                                v
                                    ? 'Fiyatlar doğrulandı'
                                    : 'Doğrulama kaldırıldı')),
                    Switch(
                        value: active,
                        onChanged: _saving
                            ? null
                            : (v) => _run(
                                () => _api.updateFirm(
                                    firm['id'] as String, {'active': v}),
                                v ? 'Firma yayında' : 'Firma gizlendi')),
                    IconButton(
                        icon: const Icon(LucideIcons.pencil),
                        tooltip: 'Düzenle',
                        onPressed: _saving ? null : () => _editFirm(firm)),
                  ]),
              const Divider(),
              ...packages.map((pkg) {
                final pActive = pkg['active'] == true;
                return Padding(
                  padding: const EdgeInsets.symmetric(vertical: 8),
                  child: Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [
                        Text(pkg['name']?.toString() ?? '',
                            style: TextStyle(
                                color: textColor,
                                decoration: pActive
                                    ? null
                                    : TextDecoration.lineThrough)),
                        if (((pkg['features'] as List?) ?? const []).isNotEmpty)
                          Text((pkg['features'] as List).join(' • '),
                              style: TextStyle(fontSize: 13, color: subColor)),
                        Wrap(
                            spacing: 8,
                            runSpacing: 6,
                            crossAxisAlignment: WrapCrossAlignment.center,
                            children: [
                              Text(_tl((pkg['price'] as num?) ?? 0),
                                  style: TextStyle(
                                      fontWeight: FontWeight.bold,
                                      color: textColor)),
                              Switch(
                                  value: pActive,
                                  onChanged: _saving
                                      ? null
                                      : (v) => _run(
                                          () => _api.updatePackage(
                                              firm['id'] as String,
                                              pkg['id'] as String,
                                              {'active': v}),
                                          v
                                              ? 'Paket yayında'
                                              : 'Paket gizlendi')),
                              IconButton(
                                  icon:
                                      const Icon(LucideIcons.pencil, size: 18),
                                  tooltip: 'Paketi düzenle',
                                  onPressed: _saving
                                      ? null
                                      : () => _packageDialog(firm, pkg)),
                            ]),
                      ]),
                );
              }),
              Align(
                alignment: Alignment.centerLeft,
                child: TextButton.icon(
                  onPressed: _saving ? null : () => _packageDialog(firm),
                  icon: const Icon(LucideIcons.plus),
                  label: const Text('Paket ekle'),
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
