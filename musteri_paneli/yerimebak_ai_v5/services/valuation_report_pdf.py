"""Arşivdeki anlık görüntüden Türkçe araç değerleme PDF'i (ilan/beyan + internet ilanları)."""
from datetime import datetime
from functools import lru_cache
import io
import re
from pathlib import Path
from zoneinfo import ZoneInfo

from fpdf import FPDF
from fpdf.fonts import FontFace

from yerimebak_ai_v5.services.stamp_service import font_paths
from yerimebak_ai_v5.services.vehicle_risk import GENEL_BAKIM_KONTROLU

DISCLAIMER = 'Bu rapor ilan/müşteri beyanına ve internetteki ilanlara dayanır; uzman incelemesi değildir.'


TITLE = 'Araç değerleme raporu'
# Sitedeki rapor ve uygulamayla aynı yeşil/nane palet (032, 08.11.2026).
BRAND = (0, 107, 88)        # başlık ve vurgu metni (--yb-green-text)
BAND = (0, 87, 76)          # koyu yeşil bant ve kartlar (--yb-brand-band)
MINT = (92, 235, 198)       # koyu zeminde vurgu (--yb-mint)
INK = (16, 44, 54)
MUTED = (83, 98, 103)
LIGHT = (214, 245, 235)     # nane yüzey (--yb-mint-surface)
RULE = (220, 226, 219)
PEACH = (255, 237, 226)     # şeftali yüzey (--yb-peach-surface)
ORANGE = (180, 70, 27)      # turuncu metin (--yb-orange-text)
ALERT_BG = (253, 232, 232)  # kırmızı rozet yüzeyi
ALERT_TEXT = (163, 42, 42)  # kırmızı rozet metni
WHITE = (255, 255, 255)

ISSUE_GROUPS = (('motor', 'Motor'), ('sanziman', 'Şanzıman'), ('kaporta', 'Kaporta'),
                ('alt_takim', 'Alt takım'), ('elektronik', 'Elektronik'), ('diger', 'Diğer'))
LEGACY_ISSUE_GROUPS = (('mekanik_motor', 'Mekanik ve motor'),
                       ('elektronik', 'Elektronik ve sensör'),
                       ('trim_kasa', 'Trim, şasi ve kasa'))
ISSUE_IMPORTANCE = {'yuksek': ('Yüksek masraf', ALERT_TEXT),
                    'orta': ('Orta', (164, 91, 17)),
                    'dusuk': ('Küçük / konfor', MUTED)}
EXPERT_ASSESSMENT = {
    'normal': ('Normal karakteristik', BRAND, LIGHT),
    'kontrol': ('Kontrol edilmeli', ORANGE, PEACH),
    'onemli': ('Önemli', ALERT_TEXT, ALERT_BG),
}
EXPERT_LINE = 'YerimeBak uzmanı bunu yerinde kontrol eder.'
def _zero_loss_summary(ozet: str) -> str:
    """Kayıp sıfırken özetin "kaporta işlemi yok; değer kaybı %0,0" cümlesi kutudaki cümlenin tekrarıdır."""
    return re.sub(r'^Beyana göre araçta kaporta işlemi yok;[^.]*\.\s*', '', ozet or '').strip()


def takip_metni(market: dict) -> str:
    """Emsallerin piyasa takibinden gelen kısmı; sitedeki DegerlemeSonucu ile aynı metin."""
    takip, toplam = int(market.get('takipIlanSayisi') or 0), int(market.get('emsalSayisi') or 0)
    if not takip:
        return ''
    if takip >= toplam:
        return ('Bu emsallerin tamamı YerimeBak piyasa takibinden: ekibimizin ilan sitelerinden derlediği '
                'güncel ilanlar (tek tek listelenmez).')
    return (f'Bu emsallerin {takip} tanesi YerimeBak piyasa takibinden (ekibimizin ilan sitelerinden derlediği '
            f'güncel ilanlar), {toplam - takip} tanesi internetteki ilanlardan.')


ZERO_LOSS_TEXT = 'Beyana göre araçta boya/değişen bulunmadığı için değer kaybı 0 TL olarak hesaplanmıştır.'


def _money(value):
    return f'{value:,.0f} TL'.replace(',', '.') if isinstance(value, (float, int)) else '—'


def _num(value):
    """24000 -> '24.000' (Türkçe binlik)."""
    return f'{value:,.0f}'.replace(',', '.') if isinstance(value, (float, int)) else '—'


def _pct(value, digits=1):
    """1.84 -> '%1,8' (Türkçe ondalık virgül)."""
    return ('%' + f'{value:.{digits}f}'.replace('.', ',')) if isinstance(value, (float, int)) else '—'


def _market_value(valuation):
    """YerimeBak piyasa değeri; eski kayıtlarda aiDegeri (piyasa konumu cümlesiyle aynı değer), o da yoksa
    temizPiyasaDegeri - toplamDegerKaybiTutar aynı adımla yuvarlanır."""
    for key in ('piyasaDegeri', 'aiDegeri'):
        value = valuation.get(key)
        if isinstance(value, (int, float)) and value > 0:
            return value
    clean = valuation.get('temizPiyasaDegeri')
    if isinstance(clean, (int, float)):
        loss = valuation.get('toplamDegerKaybiTutar')
        return _thousand(clean - (loss if isinstance(loss, (int, float)) else 0))
    return None


def _thousand(value):
    """Gösterim için aiDegeri ile aynı adımla yuvarlar (ham 1.808.796 → 1.810.000; inspection_valuation._round_price)."""
    if not isinstance(value, (int, float)):
        return value
    step = 5_000 if value >= 1_000_000 else 1_000 if value >= 100_000 else 500
    return int(round(value / step) * step)


NOMINAL_NOTE = ('Tutarlar enflasyon etkisini içeren nominal değerlerdir; enflasyondan arındırılmış gerçek kazanç '
                'değildir.')


def _legacy_terms(value):
    """Eski kayıtlardaki 'tavsiye fiyat' terimi rapor genelindeki 'son teklif' ile gösterilir."""
    return str(value or '').replace('adil fiyat ve tavsiye fiyat', 'adil fiyat ve son teklif')


def _inflation_note(value):
    """Eski kayıtlardaki 'tavsiye alım fiyatı' terimi rapor genelindeki 'son teklif fiyatı' ile değiştirilir."""
    return str(value or '').replace('tavsiye alım fiyatına göre', 'son teklif fiyatına göre')


def _purchase_split_label(value):
    """Piyasa değerine göre alım farkı; ilan fiyatından edilen indirimle (beklenen kazanç) karışmasın."""
    return 'Piyasa altı alım avantajı' if value >= 0 else 'Piyasa üstü alım farkı'


def _final_offer(plan):
    """Son teklif fiyatı; eski kayıtlarda hedefFiyat."""
    value = plan.get('sonTeklif')
    return value if isinstance(value, (int, float)) else plan.get('hedefFiyat')


def _expected_gain(plan, listed_price):
    """Beklenen kazanç aralığı {min, max}; eski kayıtlarda ilan - sonTeklif .. ilan - acilisTeklifi."""
    gain = plan.get('beklenenKazanc')
    if isinstance(gain, dict) and isinstance(gain.get('min'), (int, float)) and isinstance(gain.get('max'), (int, float)):
        low, high = max(0, gain['min']), max(0, gain['max'])
        return (low, high) if low <= high else (high, low)
    opening = plan.get('acilisTeklifi')
    final = _final_offer(plan)
    if isinstance(listed_price, (int, float)) and isinstance(opening, (int, float)) and isinstance(final, (int, float)):
        low = max(0, listed_price - final)
        high = max(0, listed_price - opening)
        return (low, high) if low <= high else (high, low)
    return None


def _gain_text(gain):
    low, high = gain
    if low == high:
        return _money(low)
    return f'{_num(low)} – {_num(high)} TL'


def _is_web_url(value):
    return isinstance(value, str) and value.strip().startswith(('https://', 'http://'))


def draw_vector_seal(pdf, x, y, diameter, report_no, date_str, verification_code):
    """Vektörel mühür: halkalar + seçilebilir gerçek font metni (PNG/OCR yok)."""
    r = diameter / 2
    cx, cy = x + r, y + r
    clean = lambda v: ''.join(c for c in str(v if v is not None else '—') if c in '\n\t' or ord(c) >= 32)
    # Dış kalın halka ve iç ince halkalar
    pdf.set_draw_color(*BAND)
    pdf.set_line_width(1.1)
    pdf.circle(cx, cy, r, style='D')
    pdf.set_line_width(0.35)
    pdf.circle(cx, cy, r - 1.8, style='D')
    pdf.set_line_width(0.55)
    pdf.circle(cx, cy, r - 8.5, style='D')
    pdf.set_line_width(0.2)
    # Yan süs noktaları
    pdf.set_fill_color(*BAND)
    for sx in (cx - r + 5.1, cx + r - 5.1):
        pdf.circle(sx, cy, 1.0, style='F')
    # Üst bant: YERİMEBAK (halkalar arasında temiz, çizgiye değmez)
    inner_w = diameter - 10
    pdf.set_font('Report', 'B', size=7.2)
    pdf.set_text_color(*BAND)
    pdf.set_xy(cx - inner_w / 2, cy - r + 3.4)
    pdf.cell(inner_w, 3.6, 'YERİMEBAK', align='C')
    # İç daire üstü: DEĞERLEME + küçük amblem
    pdf.set_font('Report', 'B', size=5.5)
    pdf.set_text_color(*BRAND)
    pdf.set_xy(cx - inner_w / 2, cy - r + 10.2)
    pdf.cell(inner_w, 3.0, 'DEĞERLEME', align='C')
    logo_path = Path(__file__).resolve().parents[1]/'assets'/'yerimebak_mark.png'
    if logo_path.is_file():
        pdf.image(str(logo_path), x=cx - 3.6, y=cy - 13.0, w=7.2, h=7.2)
    pdf.set_draw_color(*MINT)
    pdf.set_line_width(0.35)
    pdf.line(cx - 13, cy - 4.4, cx + 13, cy - 4.4)
    pdf.set_line_width(0.2)
    # Orta bölüm: rapor no, tarih, doğrulama kodu
    pdf.set_font('Report', 'B', size=7.2)
    pdf.set_text_color(*INK)
    pdf.set_xy(cx - inner_w / 2, cy - 3.0)
    pdf.cell(inner_w, 3.8, clean(report_no), align='C')
    pdf.set_font('Report', 'B', size=7.2)
    pdf.set_text_color(*BAND)
    pdf.set_xy(cx - inner_w / 2, cy + 1.2)
    pdf.cell(inner_w, 3.8, clean(date_str), align='C')
    pdf.set_font('Report', '', size=6.2)
    pdf.set_text_color(*MUTED)
    pdf.set_xy(cx - inner_w / 2, cy + 5.4)
    pdf.cell(inner_w, 3.4, clean(verification_code), align='C')
    # Alt bant: DİJİTAL DOĞRULAMA (halkalar arasında temiz)
    pdf.set_font('Report', 'B', size=5.2)
    pdf.set_text_color(*BRAND)
    pdf.set_xy(cx - inner_w / 2, cy + r - 6.8)
    pdf.cell(inner_w, 3.2, 'DİJİTAL DOĞRULAMA', align='C')


WATERMARK = 'YERİMEBAK DEĞERLEME'


@lru_cache(maxsize=1)
def _watermark_png():
    """Gerçek rapor filigranı saydam PNG olarak çizilir: döndürülmüş PDF metni, metin çıkarımında ve
    kopyalamada harfleri satırların arasına karıştırıyordu ("ModeYlin"). Görsel metne karışmaz."""
    from PIL import Image, ImageDraw, ImageFont
    font = next((ImageFont.truetype(path, 120) for path in font_paths(True) if Path(path).is_file()), None)
    if font is None:
        return None
    left, top, right, bottom = font.getbbox(WATERMARK)
    layer = Image.new('RGBA', (right-left+40, bottom-top+40), (0, 0, 0, 0))
    ImageDraw.Draw(layer).text((20-left, 20-top), WATERMARK, font=font, fill=BRAND + (255,))
    layer = layer.rotate(45, expand=True, resample=Image.BICUBIC)
    buffer = io.BytesIO()
    layer.save(buffer, format='PNG', optimize=True)
    return buffer.getvalue()


class ValuationPDF(FPDF):
    verification_code = ''
    ornek = False

    def header(self):
        if self.page_no() > 1:
            self.set_font('Report', size=8)
            self.set_text_color(*MUTED)
            self.set_xy(self.l_margin, 9)
            self.cell(0, 4, 'YERİMEBAK  /  '+TITLE)
            self.set_draw_color(*RULE)
            self.line(self.l_margin, 15, self.w-self.r_margin, 15)
            self.set_y(21)

    def footer(self):
        # Altbilgi her sayfanın içeriğinden sonra çalışır: dolu kartların üzerinde de görünen,
        # okumayı engellemeyen çapraz filigran. Örnekte "ÖRNEK", gerçek raporda marka (03.12.2026).
        if self.ornek:
            with self.local_context(fill_opacity=0.15):
                self.set_font('Report', 'B', size=68)
                self.set_text_color(*BRAND)
                with self.rotation(45, self.w/2, self.h/2):
                    self.text((self.w-self.get_string_width('ÖRNEK'))/2, self.h/2, 'ÖRNEK')
        elif (mark := _watermark_png()):
            size = self.w * 0.78
            with self.local_context(fill_opacity=0.06, stroke_opacity=0.06):
                self.image(io.BytesIO(mark), x=(self.w-size)/2, y=(self.h-size)/2, w=size, h=size)
        self.set_draw_color(*RULE)
        self.line(self.l_margin, self.h-17, self.w-self.r_margin, self.h-17)
        self.set_y(-14)
        self.set_font('Report', size=7.5)
        self.set_text_color(*MUTED)
        identity = '' if self.ornek else ' • '+self.verification_code
        self.cell(0, 6, f'YerimeBak araç değerleme raporu • sayfa {self.page_no()}/{{nb}}{identity}', align='C')


def build_pdf(report, ornek=False, indirim=None):
    pdf = ValuationPDF()
    pdf.ornek = ornek
    pdf.verification_code = '' if ornek else report['rapor']['verification_code']
    for style, bold in (('', False), ('B', True)):
        path = next((p for p in font_paths(bold) if Path(p).is_file()), None)
        if not path:
            raise RuntimeError('Türkçe PDF için DejaVuSans veya Arial yazı tipi gerekli')
        pdf.add_font('Report', style=style, fname=path)
    pdf.set_margins(18, 18, 18)
    pdf.set_auto_page_break(True, margin=22)
    pdf.alias_nb_pages()
    pdf.set_title(TITLE)
    pdf.add_page()

    def clean(value):
        return ''.join(c for c in str(value if value is not None else '—') if c in '\n\t' or ord(c) >= 32)

    def measure(value, bold=False, size=9.5, width=None, line_height=5):
        pdf.set_font('Report', 'B' if bold else '', size=size)
        return pdf.multi_cell(width or pdf.epw, line_height, clean(value), dry_run=True, output='HEIGHT')

    def ensure(height):
        if pdf.get_y()+height > pdf.h-pdf.b_margin and height <= pdf.h-pdf.t_margin-pdf.b_margin:
            pdf.add_page()

    def text(value, bold=False, size=9.5, color=INK, width=None, x=None, line_height=5, link=None):
        pdf.set_font('Report', 'B' if bold else '', size=size)
        pdf.set_text_color(*color)
        pdf.set_x(pdf.l_margin if x is None else x)
        # Müşteri/ilan metnindeki denetim karakterlerini PDF komutu olarak yorumlama.
        pdf.multi_cell(width or pdf.epw, line_height, clean(value), new_x='LMARGIN', new_y='NEXT',
                       align='L', wrapmode='CHAR' if link else 'WORD', link=link or '')

    def heading(label, min_follow=36):
        ensure(15 + min_follow)
        pdf.ln(5)
        top = pdf.get_y()
        # Sitedeki kart başlıkları gibi: solda nane şerit, yeşil başlık.
        pdf.set_fill_color(*MINT)
        pdf.rect(pdf.l_margin, top+.5, 1.6, 5.5, style='F', round_corners=True, corner_radius=.8)
        text(label, True, 12.5, BAND, x=pdf.l_margin+4, width=pdf.epw-4, line_height=6.5)
        pdf.ln(2.5)

    def bullet(value, index=None):
        indent = 8 if index is not None else 6
        ensure(measure(value, width=pdf.epw-indent)+1)
        top = pdf.get_y()
        text(f'{index}.' if index is not None else '•', size=9, color=BRAND, width=indent)
        pdf.set_y(top)
        text(value, width=pdf.epw-indent, x=pdf.l_margin+indent)
        pdf.ln(1)

    def info_box(body, fill=LIGHT, accent=BRAND, text_color=INK, bold=False):
        height = measure(body, bold=bold, size=9, width=pdf.epw-10, line_height=4.8) + 8
        ensure(height + 3)
        top = pdf.get_y()
        pdf.set_fill_color(*fill)
        pdf.rect(pdf.l_margin, top, pdf.epw, height, style='F', round_corners=True, corner_radius=3)
        pdf.set_fill_color(*accent)
        pdf.rect(pdf.l_margin, top+2.5, 1.4, height-5, style='F', round_corners=True, corner_radius=.7)
        pdf.set_y(top+4)
        text(body, bold=bold, size=9, color=text_color, width=pdf.epw-10, x=pdf.l_margin+5, line_height=4.8)
        pdf.set_y(top+height+3)

    def panel(label, body, fill=LIGHT, accent=BRAND, badge=False):
        # Gerçekten uzun metinlerde her sayfaya sığan ayrı bir kutu çizilir.
        pdf.set_font('Report', size=9.5)
        lines = pdf.multi_cell(pdf.epw-10, 5, clean(body), dry_run=True, output='LINES')
        # Bir sayfaya sığan kutu bölünmez, bütün olarak sonraki sayfaya taşınır; yalnız sayfadan uzun metin bölünür.
        full_height = 18+5*len(lines)
        if full_height <= pdf.h-pdf.t_margin-pdf.b_margin-24:
            ensure(full_height+4)
        first = True
        while lines:
            ensure(32)
            available = int((pdf.h-pdf.b_margin-pdf.get_y()-20)//5)
            count = max(1, min(len(lines), available))
            chunk, lines = lines[:count], lines[count:]
            height = 18+5*len(chunk)
            top = pdf.get_y()
            pdf.set_fill_color(*fill)
            pdf.rect(pdf.l_margin, top, pdf.epw, height, style='F', round_corners=True, corner_radius=3)
            pdf.set_fill_color(*accent)
            pdf.rect(pdf.l_margin, top+3, 1.4, height-6, style='F', round_corners=True, corner_radius=.7)
            pdf.set_y(top+4)
            if badge and first:
                pdf.set_font('Report', 'B', size=9)
                badge_width = min(pdf.epw-10, pdf.get_string_width(clean(label))+8)
                pdf.rect(pdf.l_margin+4, top+3, badge_width, 7, style='F')
                text(label, True, 9, WHITE, width=badge_width-4, x=pdf.l_margin+6, line_height=5)
            else:
                text(label if first else label+' (devam)', True, 10, accent, width=pdf.epw-10, x=pdf.l_margin+5)
            pdf.set_y(top+11)
            text('\n'.join(chunk), width=pdf.epw-10, x=pdf.l_margin+5)
            pdf.set_y(top+height+4)
            first = False
            if lines:
                pdf.add_page()

    def cards(items, note=None, sizes=None, dark=None, highlight=None, subtitles=None):
        """Fiyat kartları. Köşeli dikdörtgen kalır: PDF–web eşlik testi kartı dikdörtgeninden bulur.
        dark: koyu yeşil kart (ilan fiyatı); highlight: nane kenarlı vurgulu kart (son teklif fiyatı)."""
        gap, height = 4, 36 if (note or subtitles) else 27
        width = (pdf.epw-gap*(len(items)-1))/len(items)
        ensure(height+6)
        top, left = pdf.get_y(), pdf.l_margin
        for index, (label, value) in enumerate(items):
            x = left+index*(width+gap)
            koyu = index == dark
            pdf.set_fill_color(*(BAND if koyu else LIGHT))
            pdf.set_draw_color(*(MINT if index == highlight else BAND if koyu else LIGHT))
            pdf.set_line_width(.6 if index == highlight else .2)
            pdf.rect(x, top, width, height, style='DF')
            pdf.set_line_width(.2)
            pdf.set_y(top+4.5)
            text(label, True, 8, MINT if koyu else MUTED, width=width-8, x=x+4.5, line_height=4)
            pdf.set_y(top+13)
            size = sizes[index] if sizes else 15
            text(value, True, size, WHITE if koyu else BAND, width=width-8, x=x+4.5, line_height=6)
            sub = subtitles[index] if (subtitles and index < len(subtitles)) else None
            if sub:
                pdf.set_y(top+24)
                text(sub, size=7.5, color=WHITE if koyu else MUTED, width=width-8, x=x+4.5, line_height=3.6)
            elif note and index == len(items)-1:
                pdf.set_y(top+25)
                text(note, size=7.5, color=WHITE if koyu else MUTED, width=width-8, x=x+4.5, line_height=3.5)
        pdf.set_y(top+height+4)

    def draw_cta():
        ensure(42)
        pdf.ln(3)
        cta_top = pdf.get_y()
        pdf.set_fill_color(*BAND)
        pdf.rect(pdf.l_margin, cta_top, pdf.epw, 34, style='F', round_corners=True, corner_radius=4)
        pdf.set_y(cta_top+5)
        text('Bu aracı YerimeBak ile yerinde inceletin', True, 12.5, WHITE, x=pdf.l_margin+6, width=pdf.epw-12, line_height=6)
        text('Satın almadan önce satıcı beyanlarını aracın başında doğrulatın → YerimeBak Yerinde Ekspertiz Talebi oluşturun',
             size=9, color=WHITE, x=pdf.l_margin+6, width=pdf.epw-12, line_height=4.5)
        text('https://www.yerimebak.com.tr/ekspertiz-talebi', True, 9.5, MINT, x=pdf.l_margin+6, width=pdf.epw-12,
             line_height=5, link='https://www.yerimebak.com.tr/ekspertiz-talebi')
        pdf.set_y(cta_top+38)

    def table(headers, rows, widths, align, font_size=9, padding=2, line_height=5):
        # Küçük tablolar bütün olarak sığmıyorsa yeni sayfaya geçer; büyük tablolarda başlık tekrarlanır.
        if rows and len(rows) <= 12:
            est_height = 10 + len(rows) * (line_height + padding * 2 + 1)
            ensure(est_height)
        else:
            ensure(26)
        pdf.set_x(pdf.l_margin)
        pdf.set_font('Report', size=font_size)
        pdf.set_text_color(*INK)
        pdf.set_draw_color(*RULE)
        pdf.set_fill_color(*WHITE)
        with pdf.table(col_widths=widths, line_height=line_height, padding=padding,
                       text_align=align, align='LEFT', borders_layout='HORIZONTAL_LINES',
                       headings_style=FontFace(emphasis='BOLD', color=WHITE, fill_color=BAND),
                       cell_fill_color=LIGHT, cell_fill_mode='ROWS') as grid:
            header_row = grid.row()
            for value in headers:
                header_row.cell(clean(value))
            for values in rows:
                row = grid.row()
                for value in values:
                    if isinstance(value, tuple) and len(value) == 2:
                        label_text, link_url = value
                        if _is_web_url(link_url):
                            row.cell(clean(label_text), link=link_url, style=FontFace(emphasis='BOLD', color=BRAND))
                        else:
                            row.cell(clean(label_text))
                    else:
                        row.cell(clean(value))
        pdf.ln(3)

    def source_links(sources):
        valid = [str(s).strip() for s in (sources or []) if _is_web_url(str(s))]
        if not valid:
            return
        ensure(6)
        pdf.set_font('Report', 'B', size=8)
        pdf.set_text_color(*BRAND)
        x = pdf.l_margin
        y = pdf.get_y()
        for index, url in enumerate(valid, 1):
            label = f'[Kaynak {index}]'
            w = pdf.get_string_width(label) + 2
            if x + w > pdf.w - pdf.r_margin and x > pdf.l_margin:
                x = pdf.l_margin
                y += 5
                if y + 5 > pdf.h - pdf.b_margin:
                    pdf.add_page()
                    y = pdf.get_y()
            pdf.set_xy(x, y)
            pdf.cell(w, 4.5, label, link=url)
            x += w + 2.5
        pdf.set_xy(pdf.l_margin, y + 5)

    expert_line_count = 0

    def expert_assessment_data(item):
        uzman = item.get('uzmanDegerlendirmesi')
        if not isinstance(uzman, dict):
            return None
        etiket = uzman.get('etiket')
        metin = (uzman.get('metin') or '').strip()
        if etiket in EXPERT_ASSESSMENT and metin:
            label, fg, bg = EXPERT_ASSESSMENT[etiket]
            # Yorum yapay zekâdan gelir; rapor "uzman incelemesi değildir" dediği için "YerimeBak notu" diye anılır.
            return f'YerimeBak notu · {label}', fg, bg, metin
        return None

    def draw_expert_assessment(item):
        data = expert_assessment_data(item)
        if not data:
            return
        label, fg, bg, metin = data
        full_text = f'{label} — {metin}'
        height = measure(full_text, bold=False, size=8.5, width=pdf.epw-8, line_height=4.4) + 5
        ensure(height + 2)
        top = pdf.get_y()
        pdf.set_fill_color(*bg)
        pdf.rect(pdf.l_margin, top, pdf.epw, height, style='F', round_corners=True, corner_radius=2)
        pdf.set_fill_color(*fg)
        pdf.rect(pdf.l_margin, top+1.5, 1.4, height-3, style='F', round_corners=True, corner_radius=.7)
        pdf.set_y(top+2.5)
        text(full_text, bold=True, size=8.5, color=fg, width=pdf.epw-8, x=pdf.l_margin+4.5, line_height=4.4)
        pdf.set_y(top+height+1.5)

    def issue_label(item):
        label = ISSUE_IMPORTANCE.get(item.get('onem'))
        if label:
            text('Öncelikli kontrol' if item.get('kilometreUyarisi') and item.get('onem') == 'yuksek' else label[0], True, 8.5, label[1], line_height=4)
        if item.get('kilometreUyarisi'):
            text(item['kilometreUyarisi'], True, 8.5, line_height=4)

    def expert_line(item):
        nonlocal expert_line_count
        if expert_assessment_data(item):
            return
        if item.get('onem') == 'yuksek' and expert_line_count < 3:
            text(EXPERT_LINE, size=8.5, color=BRAND)
            expert_line_count += 1

    def issue_groups(items):
        modern = (report.get('modelRiskleri') or {}).get('gorunumSurumu') == 2 or any(
            item.get('kategori') in ('motor', 'sanziman', 'kaporta', 'alt_takim', 'diger') for item in items)
        groups = ISSUE_GROUPS if modern else LEGACY_ISSUE_GROUPS
        # Kısmi/eski kayıtta kategorisiz maddeyi düşürmeden eski görünümü koru.
        if not items or not all(item.get('kategori') in dict(groups) for item in items):
            return [(None, items)]
        return [(label, [item for item in items if item['kategori'] == category])
                for category, label in groups
                if any(item['kategori'] == category for item in items)]

    ISSUE_ORDER = {'yuksek': 0, 'orta': 1, 'dusuk': 2}

    def first_issue_height(items, measure_block, intro):
        """Bölüm başlığından sonra açıklama + ilk kategori başlığı + ilk madde aynı sayfaya sığmalı."""
        h = measure(intro) + 2
        for label, group in issue_groups(items):
            if label:
                group = sorted(group, key=lambda item: ISSUE_ORDER.get(item.get('onem'), 3))
                h += measure(label, True, 10.5) + 2
            return h + (measure_block(group[0]) if group else 0)
        return max(h, 36)

    def issue_details(items, render, measure_block):
        order = ISSUE_ORDER
        for label, group in issue_groups(items):
            if label:
                group = sorted(group, key=lambda item: order.get(item.get('onem'), 3))
                # Kategori başlığı ilk maddesiyle birlikte taşınır; sayfa sonunda tek başına kalmaz.
                ensure(measure(label, True, 10.5) + 2 + measure_block(group[0]))
                text(label, True, 10.5, BRAND)
                pdf.ln(2)
            for item in group:
                render(item)

    def measure_risk_block(item):
        h = measure(item.get('baslik'), bold=True)
        uzman = expert_assessment_data(item)
        if uzman:
            h += measure(f'{uzman[0]} — {uzman[3]}', size=8.5, width=pdf.epw-8, line_height=4.4) + 7
        if ISSUE_IMPORTANCE.get(item.get('onem')):
            h += 4.5
        if item.get('kilometreUyarisi'):
            h += 4.5
        h += measure(item.get('aciklama'))
        if item.get('etkiledigi'):
            h += measure('Etkilediği sürümler: '+item['etkiledigi'])
        if item.get('belirtiler'):
            h += measure('Belirtiler: '+'; '.join(item['belirtiler']))
        h += measure('Nasıl kontrol edilir: '+str(item.get('kontrol') or 'Servis kayıtlarıyla doğrulayın.'))
        h += 15
        if isinstance(item.get('tipikKm'), dict):
            h += 5
        for field in ('maliyetKaynagi', 'kmKaynagi'):
            if isinstance(item.get(field), dict):
                h += 10
        if item.get('kaynaklar'):
            h += 6
        return h + 6

    def risk_details(item):
        ensure(measure_risk_block(item))
        text(item.get('baslik'), True)
        draw_expert_assessment(item)
        issue_label(item)
        text(item.get('aciklama'))
        if item.get('etkiledigi'):
            text('Etkilediği sürümler: '+item['etkiledigi'])
        if item.get('belirtiler'):
            text('Belirtiler: '+'; '.join(item['belirtiler']))
        text('Nasıl kontrol edilir: '+str(item.get('kontrol') or 'Servis kayıtlarıyla doğrulayın.'))
        text(item.get('kanitSeviyesi') or ('Resmî kayıt' if item.get('guven') == 'yuksek' else 'Teknik kaynak'))
        cost = item.get('tahminiMaliyet')
        text('Tahmini masraf: '+(f'{_num(cost.get("min"))}–{_num(cost.get("max"))} TL'
                                 if isinstance(cost, dict) else 'kaynakta belirtilmemiş'))
        span = item.get('tipikKm')
        if isinstance(span, dict):
            text('Genelde '+(_num(span.get('min'))+' km civarı' if span.get('min') == span.get('max')
                             else _num(span.get('min'))+'–'+_num(span.get('max'))+' km'))
        for field, label in (('maliyetKaynagi', 'Masraf kaynağı'), ('kmKaynagi', 'Kilometre kaynağı')):
            source = item.get(field)
            if isinstance(source, dict):
                text(label + (f' · {source["onarim"]}' if source.get('onarim') else '')
                     + (f' · Erişim: {source["tarih"]}' if source.get('tarih') else ''), size=8.5, color=MUTED)
                source_links([source.get('url')])
        source_links(item.get('kaynaklar'))
        expert_line(item)
        pdf.ln(4)

    def measure_complaint_block(item):
        h = measure(item.get('baslik'), bold=True)
        uzman = expert_assessment_data(item)
        if uzman:
            h += measure(f'{uzman[0]} — {uzman[3]}', size=8.5, width=pdf.epw-8, line_height=4.4) + 7
        if ISSUE_IMPORTANCE.get(item.get('onem')):
            h += 4.5
        h += 5 + measure(item.get('aciklama')) + 11
        if item.get('kaynaklar'):
            h += 6
        return h + 5

    def complaint_details(item):
        ensure(measure_complaint_block(item))
        text(item.get('baslik'), True)
        draw_expert_assessment(item)
        issue_label(item)
        text('Kullanıcı deneyimi', size=8.5, color=MUTED)
        text(item.get('aciklama'))
        text(f'{item.get("kaynakSayisi", 0)} farklı kaynakta geçiyor', size=8.5, color=MUTED)
        source_links(item.get('kaynaklar'))
        expert_line(item)
        pdf.ln(4)

    vehicle = report['arac']
    valuation, market = report['degerleme'], report['piyasa']

    def legacy_comparable_warning(value):
        message = f'Yalnızca {market.get("emsalSayisi")} doğrulanmış emsal ilan bulundu (hedef 5)'
        return (market.get('emsalSayisi') in (3, 4)
                and value in (message, message+'.'))

    identity = report['rapor']
    date = datetime.fromisoformat(identity['created_at'].replace('Z', '+00:00')).astimezone(ZoneInfo('Europe/Istanbul')).strftime('%d.%m.%Y')

    # Kapak: sitedeki rapor başlığı gibi koyu yeşil bant (032 referansı, 08.11.2026).
    band_height = 64
    pdf.set_fill_color(*BAND)
    pdf.rect(0, 0, pdf.w, band_height, style='F')
    # Süs dairesi yalnız bandın içinde görünür; beyaz zemine taşmaz.
    with pdf.rect_clip(0, 0, pdf.w, band_height), pdf.local_context(fill_opacity=0.10):
        pdf.set_fill_color(*MINT)
        pdf.circle(pdf.w-12, band_height+4, 52, style='F')
    logo = Path(__file__).resolve().parents[1]/'assets'/'yerimebak_mark.png'
    pdf.set_fill_color(*WHITE)
    pdf.rect(pdf.l_margin, 12, 15, 15, style='F', round_corners=True, corner_radius=3.5)
    pdf.image(str(logo), x=pdf.l_margin+1.75, y=13.75, w=11.5, h=11.5)
    pdf.set_y(12.5)
    text('YERİMEBAK', True, 9, MINT, width=pdf.epw-80, x=pdf.l_margin+20, line_height=4.5)
    text(TITLE, True, 17, WHITE, width=pdf.epw-80, x=pdf.l_margin+20, line_height=8)
    # Sağ üst: rapor kimliği (örnekte "ÖRNEK").
    pdf.set_font('Report', 'B', size=9.5)
    pdf.set_text_color(*WHITE)
    pdf.set_xy(pdf.w-pdf.r_margin-70, 13)
    pdf.cell(70, 5, 'ÖRNEK' if ornek else identity['report_no'], align='R')
    pdf.set_font('Report', size=8.5)
    pdf.set_text_color(*MINT)
    pdf.set_xy(pdf.w-pdf.r_margin-70, 19)
    pdf.cell(70, 5, date, align='R')
    pdf.set_y(33)
    text(f'{vehicle["marka"]} {vehicle["model"]} {vehicle["yil"]}', True, 19, WHITE, line_height=8.5)
    if vehicle.get('paket'):
        text(vehicle['paket'], True, 12.5, MINT, line_height=6.5)
    pdf.set_y(band_height+5)

    # Bilgi çipleri: yıl, km, yakıt, vites.
    chips = (('Model yılı', str(vehicle.get('yil') or '—')), ('Kilometre', f'{_num(vehicle.get("km"))} km'),
             ('Yakıt', vehicle.get('yakit') or '—'), ('Vites', vehicle.get('vites') or '—'))
    gap = 3
    chip_width = (pdf.epw-gap*3)/4
    chip_top = pdf.get_y()
    for index, (label, value) in enumerate(chips):
        x = pdf.l_margin+index*(chip_width+gap)
        pdf.set_fill_color(*LIGHT)
        pdf.rect(x, chip_top, chip_width, 14, style='F', round_corners=True, corner_radius=3)
        pdf.set_y(chip_top+2.5)
        text(label, size=7.5, color=MUTED, width=chip_width-6, x=x+4, line_height=3.5)
        text(value, True, 10.5, INK, width=chip_width-6, x=x+4, line_height=5)
    pdf.set_y(chip_top+18)
    text(f'{date} • {_num(vehicle.get("km"))} km • {vehicle.get("yakit") or "—"} • {vehicle.get("vites") or "—"}'
         + (f' • İlan fiyatı {_money(vehicle.get("ilanFiyati"))}' if vehicle.get('ilanFiyati') else ''), size=8.5, color=MUTED)
    text('YerimeBak uzman incelemesi içermez. Müşterinin sunduğu ekspertiz raporu ve beyanına dayalı hesaplama.'
         if report.get('ekspertizRaporu') else 'Uzman incelemesi içermez. İlan/müşteri beyanına dayalı hesaplama.', size=8.5, color=MUTED)

    inspection = report.get('ekspertizRaporu')
    if inspection:
        heading('Ekspertiz raporundan okunan bulgular')
        text(inspection.get('aciklama'), size=9, color=MUTED)
        for finding in inspection.get('bulgular') or []:
            label = {'ciddi': 'Yerinde doğrulatın', 'pazarlik': 'Kozmetik / küçük onarım', 'bilgi': 'Bilgi'}.get(finding.get('ciddiyet'), 'Bilgi')
            bullet(label + ': ' + str(finding.get('metin') or ''))

    # 1. Fiyatlar: yalnız iki kart yan yana (İlan fiyatı ve YerimeBak piyasa değeri)
    summary = report.get('ozet') or {}
    heading('Fiyatlar')
    cards([
        ('İlan fiyatı', _money(vehicle.get('ilanFiyati'))),
        ('YerimeBak piyasa değeri', _money(_market_value(valuation))),
    ], sizes=[16, 16], dark=0)
    # 2. Piyasa konumu cümlesi rapor başında bir kez (kartların altında)
    market_position = (summary.get('piyasaKonumu') or {}).get('metin')
    if market_position:
        info_box(market_position, fill=LIGHT, accent=BRAND, text_color=BAND, bold=True)
    if summary.get('kararOzeti'):
        ensure(measure(summary['kararOzeti'], size=9.5) + 4)
        text(summary['kararOzeti'], size=9.5, color=INK)
        pdf.ln(2)
    # Enflasyon bölümüne merak uyandıran tek satırlık ön izleme.
    one_year = ((report.get('getiri') or {}).get('birYil') or {}).get('tahminiDeger')
    if isinstance(one_year, (int, float)) and one_year > 0:
        text(f'Bu aracı son teklif fiyatınızdan alırsanız 1 yıl sonraki tahmini piyasa değeri: {_money(one_year)}',
             True, 9.5, BAND)

    # Özet: Piyasaya göre fiyatı ve Adil fiyat satırları kalkar; CTA "En önemli riskler" altına gelir.
    cta_drawn = False
    top_risks = [risk for risk in (summary or {}).get('riskler') or [] if not legacy_comparable_warning(risk)]
    if summary:
        heading('Özet')
        for key, label, value in (
            ('riskler', 'En önemli risk' if len(top_risks) == 1 else 'En önemli riskler', top_risks),
            ('gerekceler', 'Pazarlık gerekçeleri', summary.get('pazarlikGerekceleri') or []),
            ('simdi', 'Şimdi ne yapmalı?', summary.get('simdiNeYapmali')),
        ):
            # Boş gerekçe listesi "Belirtilmedi" diye gösterilmez (ilan piyasanın altındaysa gerekçe olmaz).
            if key == 'gerekceler' and not value:
                continue
            # Pazarlık planı aynı gerekçeleri zaten yazıyor: iki kez basılmaz (04.12.2026).
            if key == 'gerekceler' and (report.get('pazarlikPlani') or {}).get('gerekceler'):
                continue
            body_height = sum(measure(item, width=pdf.epw-6)+1 for item in value) if isinstance(value, list) else measure(value)
            ensure(measure(label, True)+body_height+2)
            text(label, True)
            if isinstance(value, list):
                for item in value:
                    bullet(item)
                if not value:
                    text('Belirtilmedi')
            else:
                text(value)
            pdf.ln(1)
            if key == 'riskler':
                draw_cta()
                cta_drawn = True
    if not cta_drawn:
        draw_cta()

    # 4. Pazarlık planı
    plan = report.get('pazarlikPlani')
    if plan:
        ensure(72)
        heading('Pazarlık planı')
        text('Araç alırken kazanılır.', True, 11, BAND, line_height=6)
        pdf.ln(1.5)
        cards([
            ('Açılış teklifi', _money(plan.get('acilisTeklifi'))),
            ('Son teklif fiyatı', _money(_final_offer(plan))),
        ], sizes=[15, 15], highlight=1, subtitles=[
            'Pazarlığı başlatacağınız ilk rakam',
            'Masadan kalkma sınırınız — bu rakamın üzerine çıkmayın',
        ])
        gain = _expected_gain(plan, vehicle.get('ilanFiyati'))
        if gain is not None:
            text('Beklenen kazanç: ' + _gain_text(gain), True, 10, BAND)
        text('Son teklifin altında kaldığınız her tutar doğrudan kazancınızı artırır.', size=8.5, color=MUTED)
        pdf.ln(1.5)
        if plan.get('uyari'):
            text(plan['uyari'])
        text('Adımlar', True)
        for index, step in enumerate(plan.get('adimlar') or [], 1):
            bullet(step, index)
        if plan.get('gerekceler'):
            text('Gerekçeler', True)
            for reason in plan['gerekceler']:
                bullet(reason)

    # Satıcıya gönderilecek mesaj ayrı bölüm
    if plan and plan.get('saticiMesaji'):
        ensure(55)
        heading('Satıcıya gönderilecek mesaj')
        text('Kopyalayıp ilan sahibine gönderin; rakam pazarlık planındaki açılış teklifinizdir.', size=8.5, color=MUTED)
        pdf.ln(1)
        panel('Mesajınız', plan['saticiMesaji'])

    # Ayrıntılar ayracı (04.12.2026): ilk sayfalar karar için yeterli; buradan sonrası hesabın dayanaklarıdır.
    pdf.add_page()
    text('AYRINTILAR', True, 8.5, MUTED, line_height=4.5)
    text('Hesabın dayanakları ve kontrol listeleri', True, 15, BAND, line_height=8)
    text('Karar için önceki sayfalar yeterlidir. Bu bölümde değer tahmini, yıllık giderler, bilinen sorunlar, '
         'kontrol listeleri, benzer ilanlar ve kaynaklar yer alır.', size=9, color=MUTED)
    pdf.ln(1)

    # 9. Enflasyona göre değer tahmini
    projection = report.get('getiri')
    if projection:  # oran girilmemişse bölüm hiç gösterilmez
        aylik = projection.get('aylikEnflasyonYuzde')
        oran = (lambda ay: round(((1+aylik/100)**ay-1)*100, 1)) if isinstance(aylik, (int, float)) else (lambda ay: None)
        alti = projection.get('altiAylikEnflasyonYuzde', oran(6))
        yillik = projection.get('yillikEnflasyonYuzde', oran(12))
        ensure(110)
        heading('Enflasyona göre değer tahmini')
        text(f'Aracı son teklif fiyatınızdan ({_money(projection.get("alisFiyati"))}) alırsanız araç enflasyonuna '
             'göre tahmini değeri ve alış fiyatınıza göre değer artışı.', size=8.5, color=MUTED)
        pdf.ln(1)
        cards([('6 aylık araç enflasyonu:', _pct(alti)), ('Yıllık araç enflasyonu:', _pct(yillik)),
               ('Aylık araç enflasyonu:', _pct(aylik))], sizes=[15, 15, 12])

        def isaretli(value):
            return ('+' if value >= 0 else '−') + _money(abs(value)) if isinstance(value, (int, float)) else '—'

        for key, label in (('altiAy', '6 ay sonra'), ('birYil', '1 yıl sonra')):
            horizon = projection.get(key) or {}
            kazanc = isaretli(horizon.get('getiriTl'))
            if horizon.get('getiriYuzde') is not None:
                kazanc += f' ({_pct(horizon.get("getiriYuzde"))})'
            ayrim = None
            if horizon.get('alimKazanciTl') is not None and horizon.get('enflasyonKazanciTl') is not None:
                ayrim = (f'{_purchase_split_label(horizon["alimKazanciTl"])} {isaretli(horizon["alimKazanciTl"])} · '
                         f'Enflasyon etkisi {isaretli(horizon["enflasyonKazanciTl"])}')
            cards([(f'{label} tahmini değer:', _money(horizon.get('tahminiDeger'))),
                   (f'{label} tahmini değer artışı:', kazanc)], note=ayrim, sizes=[15, 13],
                  dark=1 if key == 'birYil' else None)
        tarih = str(projection.get('gecerlilikTarihi') or '').split('T')[0]
        tarih = '.'.join(reversed(tarih.split('-'))) if tarih.count('-') == 2 else tarih
        note = ' · '.join(str(v) for v in (projection.get('kaynak'), tarih) if v)
        text(((note + '. ') if note else '') + _inflation_note(projection.get('aciklama')) + ' ' + NOMINAL_NOTE,
             size=8.5, color=MUTED)

    # Modül 4: Alırsanız yıllık sabit giderler (yalnız 2026 MTV + yakıt gideri; Enflasyon bölümünden hemen sonra)
    ownership = report.get('sahipOlmaMaliyeti')
    if isinstance(ownership, dict):
        def _range_tl(entry):
            if not isinstance(entry, dict):
                return None
            lo, hi = entry.get('min'), entry.get('max')
            if not isinstance(lo, (int, float)) or not isinstance(hi, (int, float)):
                return None
            return _money(lo) if lo == hi else f'{_num(lo)} – {_num(hi)} TL'

        cost_rows = []
        cost_sources = []
        mtv = ownership.get('mtv')
        if isinstance(mtv, dict) and _range_tl(mtv):
            cost_rows.append(('MTV (yıllık motorlu taşıtlar vergisi)', _range_tl(mtv), mtv.get('not') or ''))
            if mtv.get('kaynakUrl'):
                cost_sources.append(mtv['kaynakUrl'])
        yakit = ownership.get('yakit')
        if isinstance(yakit, dict) and _range_tl(yakit):
            y_note = (f"{_num(yakit.get('yillikKm', 15000))} km × {str(yakit.get('tuketim')).replace('.', ',')} "
                      f"{yakit.get('birim') or ''} × {str(yakit.get('birimFiyat')).replace('.', ',')} {yakit.get('fiyatBirim') or ''}")
            if yakit.get('fiyatTarihi'):
                y_note += f" ({yakit['fiyatTarihi']})"
            cost_rows.append(('Yıllık yakıt gideri', _range_tl(yakit), y_note))
            if yakit.get('kaynakUrl'):
                cost_sources.append(yakit['kaynakUrl'])
        if cost_rows:
            heading('Alırsanız yıllık sabit giderler', min_follow=44)
            table(('Kalem', 'Tahmini tutar', 'Not'), cost_rows, (2.6, 1.9, 3.5), ('LEFT', 'RIGHT', 'LEFT'),
                  font_size=8.5, padding=1.8, line_height=4.5)
            toplam = ownership.get('toplam')
            # Tek kalem varken toplam aynı rakamı tekrar eder; yalnız iki kalem gösterilince çizilir.
            shown_items = sum(1 for key in ('mtv', 'yakit') if _range_tl(ownership.get(key)))
            if isinstance(toplam, dict) and _range_tl(toplam) and shown_items > 1:
                info_box(f"{toplam.get('etiket') or 'Yaklaşık yıllık toplam'}: {_range_tl(toplam)}",
                         fill=LIGHT, accent=BRAND, text_color=BAND, bold=True)
            meta_notes = []
            if isinstance(mtv, dict) and mtv.get('kaynak'):
                meta_notes.append(f"MTV: {mtv['kaynak']}")
            if isinstance(yakit, dict) and yakit.get('fiyatNotu'):
                meta_notes.append(f"Yakıt: {yakit['fiyatNotu']}")
            if meta_notes:
                text(' · '.join(meta_notes), size=8, color=MUTED)
            source_links(cost_sources)

    # Riskler ve şikâyetler
    risks = report.get('modelRiskleri') or {}
    # Eski kayıtlarda düşük güvenli maddeler olabilir; müşteriye gösterilmez.
    shown = [r for r in risks.get('riskler') or [] if r.get('guven') in ('yuksek', 'orta')]
    complaints = report.get('kullaniciSikayetleri') or []
    critical = [item for item in shown if item.get('onem') == 'yuksek'][:2]
    critical += sorted((item for item in complaints if item.get('onem') == 'yuksek'),
                       key=lambda item: item.get('kaynakSayisi') or 0, reverse=True)[:2-len(critical)]
    if critical:
        pdf.ln(4)
        panel('Bu araçta en çok dikkat etmeniz gerekenler',
              '\n'.join(f'{index}. {item.get("baslik") or "Kontrol başlığı"}'
                        for index, item in enumerate(critical, 1)),
              fill=PEACH, accent=ALERT_TEXT)
    if 'modelRiskleri' in report:
        intro = 'Bu başlıklar arıza teşhisi değildir; araç sürümü, şasi numarası ve servis kayıtlarıyla doğrulayın.'
        heading('Bu araçta dikkat edilecekler' if risks.get('gorunumSurumu') == 2 else 'Modelin bilinen sorunları',
                min_follow=first_issue_height(shown, measure_risk_block, intro))
        text(intro)
        issue_details(shown, risk_details, measure_risk_block)
        if not shown:
            text(risks.get('mesaj') or 'Bu model/motor için kaynağı doğrulanmış bilinen sorun bulunamadı.')
    if 'kullaniciSikayetleri' in report:
        intro = 'Forum ve kullanıcı yorumlarından derlenmiştir; kullanıcı beyanıdır, arıza teşhisi değildir.'
        heading('Kullanıcıların en sık şikâyet ettiği konular',
                min_follow=first_issue_height(complaints, measure_complaint_block, intro))
        text(intro)
        if not complaints:
            text('Birden fazla kaynakta tekrarlanan kullanıcı şikâyeti bulunamadı.')
        issue_details(complaints, complaint_details, measure_complaint_block)
    first_look = report.get('ilkBakis') or []
    if first_look:
        heading('5 dakikalık ilk bakış (ekspertiz öncesi)')
        for index, check in enumerate(first_look, 1):
            bullet(check, index)
    if 'bakim' in report:
        heading('Bu kilometrede doğrulanacak bakımlar')
        # Açıklama her maddede aynı: bir kez yazılır, maddeler kısa liste olur.
        text(f'{_num(vehicle.get("km"))} km ve {vehicle.get("yil")} model araç için aşağıdaki işlemlerin son yapıldığı '
             'tarih ve kilometreyi servis faturalarından kontrol edin; üreticinin araç sürümüne özel bakım planını esas alın.')
        for item in report.get('bakim') or []:
            specific = item.get('kontrol') and item['kontrol'] != GENEL_BAKIM_KONTROLU
            bullet(str(item.get('baslik'))+(f' (kontrol: {item["kontrol"]})' if specific else ''))
    if 'saticiSorulari' in report:
        heading('Satıcıya sorulacak sorular')
        for index, question in enumerate(report.get('saticiSorulari') or [], 1):
            bullet(question, index)

    # 8. Değer kaybı
    loss_items = valuation.get('kalemler') or []
    loss_total = valuation.get('toplamDegerKaybiTutar')
    if loss_total is None:
        loss_total = sum(k.get('tutar') or 0 for k in loss_items if isinstance(k.get('tutar'), (int, float)))
    # Tablo yoksa başlık "tablosu" demez.
    heading('Değer kaybı tablosu' if loss_total else 'Değer kaybı analizi')
    if not loss_total:
        info_box(ZERO_LOSS_TEXT, fill=LIGHT, accent=BRAND, text_color=INK)
    else:
        table(('Kalem', 'Durum', 'Yüzde', 'Tutar'), [
            (str(k.get('baslik') or '—'), str(k.get('durum') or '—'), _pct(k.get('yuzde', 0), 2), _money(k.get('tutar')))
            for k in loss_items], (3, 2, 1, 2), ('LEFT', 'LEFT', 'RIGHT', 'RIGHT'))
        text(f'Toplam kayıp: {_pct(valuation.get("toplamDegerKaybiYuzde", 0), 2)} • {_money(loss_total)}')
    loss_summary = valuation.get('ozet') or ''
    if not loss_total:
        loss_summary = _zero_loss_summary(loss_summary)
    if loss_summary:
        text(loss_summary)

    transition = market.get('gecisYili')
    if transition:
        heading(f"{transition.get('yil')} bu model için kasa geçiş yılı")
        text('O yıl iki farklı kasa satıldı ve fiyatları farklıdır. Fiyatlar bu araca (yıl ve km) göre düzeltilmiştir.')
        names = {'eski': 'Önceki kasa', 'yeni': 'Yeni kasa'}
        for code in ('eski', 'yeni'):
            pool = transition.get(code) or {}
            end = pool.get('bitis')
            years = f"{pool.get('baslangic') or '?'}–{end if end and end < datetime.now().year else ''}"
            value = _money(pool.get('ortaFiyat')) + f" ({pool.get('emsal')} ilanın orta fiyatı)" if pool.get('ortaFiyat') else 'Yeterli ilan yok'
            mark = ' • değerleme bu kasaya göre' if transition.get('secilen') == code else ''
            text(f"{names[code]}: {pool.get('kasa') or names[code]} ({years}): {value}{mark}", True)
        new, old = transition.get('yeni') or {}, transition.get('eski') or {}
        if new.get('ortaFiyat') and old.get('ortaFiyat'):
            text(f"İki kasa arasındaki fark yaklaşık {_money(abs(new['ortaFiyat'] - old['ortaFiyat']))}. "
                 'Satıcı önceki kasayı yeni kasa fiyatına satıyorsa fazla ödersiniz.')
        chosen = transition.get('secilen')
        chosen_name = ((transition.get(chosen) or {}).get('kasa')) or names.get(chosen, '')
        other = 'eski' if chosen == 'yeni' else 'yeni'
        other_name = ((transition.get(other) or {}).get('kasa')) or names[other]
        text({'musteri': f'Değerleme sizin seçtiğiniz {chosen_name} kasasına göre yapıldı.',
              'ilan_fiyati': f'Kasa seçilmediği için değerleme, ilan fiyatının daha yakın olduğu {chosen_name} kasasına göre yapıldı. '
                             f'Aracınız {other_name} ise o kasanın ortalamasını esas alın.',
              'tek_havuz': f'{other_name} kasası için yeterli ilan bulunamadı; değerleme {chosen_name} kasasına göre yapıldı.',
              'bulunamadi': 'İki kasa için de yeterli ilan bulunamadı.'}.get(transition.get('neden'), ''))
        text('Nasıl anlarsınız: ilan fotoğraflarında ön ızgara, far ve stop tasarımına bakın; satıcıdan ruhsattaki ilk tescil '
             'tarihini ve aracın kasa kodunu isteyin. Yerinde ekspertizde uzmanımız kasayı da doğrular.', size=9, color=MUTED)

    # 1. Fiyat ayrıntıları (Benzer ilanlar bölümünün hemen önü)
    heading('Fiyat ayrıntıları', min_follow=36)
    fair = valuation.get('adilFiyatAraligi') or {}
    cards([
        ('Adil fiyat aralığı', _money(fair.get('min'))+' -\n'+_money(fair.get('max'))),
        ('Son teklif fiyatı', _money(_final_offer(plan or {}) or valuation.get('tavsiyeFiyat'))),
        ('Hasarsız piyasa değeri', _money(_thousand(valuation.get('temizPiyasaDegeri')))),
    ], sizes=[11.5, 14, 14])

    # 7. Benzer ilanlar tablosu
    heading('Benzer ilanlar')
    if market.get('emsalSayisi') in (3, 4):
        text(f"{market['emsalSayisi']} benzer ilan bulundu; 5'ten az olduğu için fiyatlar yön göstericidir.")
    fix = market.get('duzeltme') or {}
    label = ' (bu araca göre)' if fix else ''
    text(f'{market.get("emsalSayisi", 0)} emsal • Ortalama{label}: {_money(market.get("ortalama"))} • Orta fiyat{label}: {_money(market.get("medyan"))}')
    if takip_metni(market):
        text(takip_metni(market), size=9, color=MUTED)
    if fix:
        rate = fix.get('yillikOran')
        note = (f"İlan fiyatları yılda {_pct(rate * 100 if isinstance(rate, (int, float)) else None)} değer kaybı ve "
                f"km farkıyla bu araca ({fix.get('aracYili')}, {_num(fix.get('aracKm'))} km) göre düzeltildi.")
        years = fix.get('yilAraligi')
        if fix.get('kasa') and years:
            note += f" Yalnız aynı kasa ({fix['kasa']}, {years[0]}–{years[1]} model) ilanları kullanıldı."
        text(note, size=9, color=MUTED)
    samples = list(market.get('kaynaklar') or [])
    for sample in (plan or {}).get('kanitIlanlar') or []:
        if sample not in samples and not (sample.get('url') and any(s.get('url') == sample['url'] for s in samples)):
            samples.append(sample)

    def _listing_cell(sample):
        url = sample.get('url')
        return ('[İlanı gör]', url) if _is_web_url(url) else '—'

    # Paket/Vites hiçbir ilanda yoksa sütun gösterilmez: boş "—" sütunu "sistem bulamamış" izlenimi verir.
    columns = [('Site', 2.1, 'LEFT', lambda s: s.get('site') or 'Kaynak'),
               ('Yıl', 0.9, 'CENTER', lambda s: str(s.get('yil') or '—')),
               ('Km', 1.35, 'RIGHT', lambda s: _num(s.get('km')))]
    if any(s.get('paket') for s in samples):
        columns.append(('Paket', 1.95, 'LEFT', lambda s: str(s.get('paket') or '—')))
    if any(s.get('vites') for s in samples):
        columns.append(('Vites', 1.35, 'LEFT', lambda s: str(s.get('vites') or '—')))
    columns.append(('Fiyat', 1.85, 'RIGHT', lambda s: _money(s.get('fiyat'))))
    if any(s.get('duzeltilmisFiyat') for s in samples):
        columns.append(('Bu araca göre', 1.95, 'RIGHT', lambda s: _money(s.get('duzeltilmisFiyat'))))
    columns.append(('İlan', 1.35, 'CENTER', _listing_cell))
    dense = len(columns) > 6
    table(tuple(c[0] for c in columns), [tuple(c[3](sample) for c in columns) for sample in samples],
          tuple(c[1] for c in columns), tuple(c[2] for c in columns),
          font_size=7.5 if dense else 8, padding=1.5 if dense else 1.6, line_height=4.2 if dense else 4.4)
    for warning in market.get('uyarilar') or []:
        if legacy_comparable_warning(warning):
            continue
        text(warning)

    # Modül 8: ROI kutusu (yalnız ekspertiz aktifken ve canlı raporda) + Paylaşım özeti (her zaman)
    if not ornek and isinstance(indirim, dict) and indirim.get('aktif') and isinstance(indirim.get('tutar_tl'), (int, float)) and indirim['tutar_tl'] > 0 and plan:
        gain_roi = _expected_gain(plan, vehicle.get('ilanFiyati'))
        if gain_roi is not None:
            n_tl = _num(indirim['tutar_tl'])
            rno = identity.get('report_no') or ''
            roi_text = (
                f"Bu rapor için ödediğiniz {n_tl} TL karşılığında pazarlık planıyla {_gain_text(gain_roi)} tasarruf "
                f"potansiyeli elde ettiniz. Aracı almaya karar verirseniz bu rapor numarasıyla ({rno}) "
                f"YerimeBak Yerinde Ekspertiz'de {n_tl} TL rapor ücretinizi faturanızdan düşüyoruz."
            )
            panel('Rapor ücreti indirimi', roi_text, fill=LIGHT, accent=BAND)

    pos_short = {
        'altinda': 'Piyasanın altında',
        'uyumlu': 'Piyasayla uyumlu',
        'ustunde': 'Piyasanın üstünde',
    }.get((summary.get('piyasaKonumu') or {}).get('durum') or '', '')
    pkg_part = f" {vehicle['paket']}" if vehicle.get('paket') else ''
    share_lines = [
        f"{vehicle.get('yil') or ''} {vehicle.get('marka') or ''} {vehicle.get('model') or ''}{pkg_part} · {_num(vehicle.get('km'))} km".strip(),
        f"İlan: {_money(vehicle.get('ilanFiyati'))} · YerimeBak piyasa değeri: {_money(_market_value(valuation))}",
    ]
    if pos_short:
        share_lines.append(pos_short)
    final_offer_share = _final_offer(plan or {}) or valuation.get('tavsiyeFiyat')
    if final_offer_share:
        share_lines.append(f"Son teklif önerisi: {_money(final_offer_share)}")
    share_lines.append('YerimeBak Araç Değerleme Raporu ile analiz edildi')
    panel('Paylaşım özeti', '\n'.join(share_lines), fill=LIGHT, accent=BRAND)

    # 10. Bilgi kaynakları + Dijital doğrulama her zaman kendi temiz son sayfasında başlar.
    if pdf.get_y() > pdf.t_margin + 10:
        pdf.add_page()
    sources = [source for source in report.get('bilgiKaynaklari') or []
               if source.get('kaynak') != 'tahmin' or report.get('getiri')
               or (source.get('alan') == 'Yıllık maliyet' and report.get('sahipOlmaMaliyeti'))]
    if sources:
        heading('Bilgi kaynakları', min_follow=20)
        for source in sources:
            text(f'{_legacy_terms(source.get("alan"))}: {source.get("aciklama")}')
    if ornek:
        ensure(20)
        pdf.ln(5)
        text('Örnek rapordur, doğrulanamaz', True, color=BRAND)
    else:
        heading('Dijital doğrulama', min_follow=68)
        text(identity['report_no'], True)
        text(identity['verification_code'])
        verify_url = 'https://www.yerimebak.com.tr/dogrula/' + identity['verification_code']
        text(verify_url, link=verify_url, color=BRAND)
        pdf.ln(4)
        seal_y = pdf.get_y()
        draw_vector_seal(pdf, pdf.l_margin, seal_y, 52, identity['report_no'], date, identity['verification_code'])
        pdf.set_y(seal_y + 56)
    text(DISCLAIMER, size=9, color=MUTED)
    return bytes(pdf.output())
