# Builds delivery/Amira_Story.pptx: the Task 4 story, from the brief to what was delivered (Arabic, RTL).
# Numbers come from delivery/BUSINESS_REPORT.md and dashboard/src/data.json (all verified there).
import json
import re
from pathlib import Path

from lxml import etree
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION, XL_LABEL_POSITION
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Emu, Inches, Pt

ROOT = Path(r"C:\ai atuomation\hvia\TASK 4")
SP = ROOT / "scripts" / "assets"  # logo + dashboard screenshot (no customer names)
OUT = ROOT / "delivery" / "Amira_Story.pptx"
D = json.loads((ROOT / "dashboard" / "src" / "data.json").read_text(encoding="utf-8"))

FONT = "Segoe UI"
INK, TEXT2, MUTED = "262026", "4D444C", "857B84"
ROSE, ROSE_SOFT = "C9517F", "FBEEF3"
BLUE, BLUE_SOFT = "3F7FD0", "EAF2FC"
TEAL, TEAL_SOFT = "2F8F7F", "E6F4F1"
SOFT, LINE, WHITE = "FAF7F8", "EEEAEC", "FFFFFF"
DARK, DARK2 = "2A2230", "3A3040"
AMBER = "A6771A"

prs = Presentation()
prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
BLANK = prs.slide_layouts[6]
W = 13.333
M = 0.6


def rgb(h):
    return RGBColor.from_string(h)


LATIN = re.compile(r"[A-Za-z][A-Za-z0-9_&/+.\-]*(?:[ ·]+[A-Za-z0-9][A-Za-z0-9_&/+.\-]*)*")


def add_runs(para, t, size, color, bold=False):
    """English pieces get their own en-US run, so PowerPoint keeps "P4", "Task 4" and "PostgreSQL 16" in order."""
    has_ar = re.search(r"[؀-ۿ]", t)
    parts, i = [], 0
    for m in (LATIN.finditer(t) if has_ar else []):
        if m.start() > i:
            parts.append((t[i:m.start()], "ar-EG"))
        parts.append((m.group(0), "en-US"))
        i = m.end()
    if i < len(t):
        parts.append((t[i:], "ar-EG" if has_ar else "en-US"))
    for piece, lang in parts:
        r = para.add_run()
        r.text = piece
        style_run(r, size, color, bold, lang)


def style_run(run, size, color, bold=False, lang="ar-EG"):
    f = run.font
    f.size = Pt(size)
    f.bold = bold
    f.color.rgb = rgb(color)
    f.name = FONT
    rpr = run._r.get_or_add_rPr()
    rpr.set("lang", lang)
    latin = rpr.find(qn("a:latin"))
    for tag in ("a:ea", "a:cs"):
        el = rpr.find(qn(tag))
        if el is None:
            el = etree.SubElement(rpr, qn(tag))
            latin.addnext(el) if tag == "a:ea" else rpr.find(qn("a:ea")).addnext(el)
        el.set("typeface", FONT)


def text(slide, x, y, w, h, paras, size=16, color=INK, bold=False, align="r", anchor="t", space=6, name=None):
    """paras: str | list of (str | list of (text, {size,color,bold}))"""
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    if name:
        tb.name = name
    tf = tb.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = {"t": MSO_ANCHOR.TOP, "m": MSO_ANCHOR.MIDDLE, "b": MSO_ANCHOR.BOTTOM}[anchor]
    if isinstance(paras, str):
        paras = [paras]
    for i, p in enumerate(paras):
        para = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        para.alignment = {"r": PP_ALIGN.RIGHT, "c": PP_ALIGN.CENTER, "l": PP_ALIGN.LEFT}[align]
        para._p.get_or_add_pPr().set("rtl", "0" if align == "l" else "1")
        if i:
            para.space_before = Pt(space)
        runs = p if isinstance(p, list) else [(p, {})]
        for t, o in runs:
            add_runs(para, t, o.get("size", size), o.get("color", color), o.get("bold", bold))
    return tb


def box(slide, x, y, w, h, fill, shape=MSO_SHAPE.ROUNDED_RECTANGLE, radius=0.08, line=None, name=None):
    s = slide.shapes.add_shape(shape, Inches(x), Inches(y), Inches(w), Inches(h))
    if name:
        s.name = name
    s.fill.solid()
    s.fill.fore_color.rgb = rgb(fill)
    if line:
        s.line.color.rgb = rgb(line)
        s.line.width = Pt(1)
    else:
        s.line.fill.background()
    s.shadow.inherit = False
    if shape == MSO_SHAPE.ROUNDED_RECTANGLE:
        s.adjustments[0] = radius
    return s


def badge(slide, x, y, d, label, fill=ROSE, color=WHITE, size=16):
    c = box(slide, x, y, d, d, fill, shape=MSO_SHAPE.OVAL)
    text(slide, x, y, d, d, label, size=size, color=color, bold=True, align="c", anchor="m")
    return c


def arrow(slide, x, y, w=0.35, h=0.3, color=LINE):
    a = slide.shapes.add_shape(MSO_SHAPE.LEFT_ARROW, Inches(x), Inches(y), Inches(w), Inches(h))
    a.fill.solid()
    a.fill.fore_color.rgb = rgb(color)
    a.line.fill.background()
    a.shadow.inherit = False
    return a


def bg(slide, color):
    f = slide.background.fill
    f.solid()
    f.fore_color.rgb = rgb(color)


def header(slide, kick, title, n):
    text(slide, M, 0.42, W - 2 * M, 0.35, kick, size=13, color=ROSE, bold=True, name="Kicker")
    text(slide, M, 0.78, W - 2 * M, 0.9, title, size=30, color=INK, bold=True, name="Title")
    text(slide, M, 7.0, 3, 0.3, f"{n}", size=10, color=MUTED, align="l", name="Page")
    text(slide, W - M - 6, 7.0, 6, 0.3, "أميرة السبوع · HVIA Task 4", size=10, color=MUTED, name="Footer")


def notes(slide, t):
    slide.notes_slide.notes_text_frame.text = t


def new(title_kick, title, n, note):
    s = prs.slides.add_slide(BLANK)
    bg(s, WHITE)
    header(s, title_kick, title, len(prs.slides))
    notes(s, note)
    return s


def stat_card(s, x, y, w, h, big, label, fill=SOFT, big_color=INK, big_size=40):
    box(s, x, y, w, h, fill)
    text(s, x + 0.3, y + 0.25, w - 0.6, 0.85, big, size=big_size, color=big_color, bold=True)
    text(s, x + 0.3, y + 0.25 + big_size / 72 * 1.25, w - 0.6, h - 0.5 - big_size / 72 * 1.25, label, size=14, color=TEXT2)


# ======================================================================= 1. cover
s = prs.slides.add_slide(BLANK)
bg(s, DARK)
s.shapes.add_picture(str(SP / "logo.png"), Inches(W - M - 1.5), Inches(0.7), Inches(1.5), Inches(1.5))
text(s, M, 2.55, W - 2 * M, 0.4, "HVIA · Task 4 · Data & AI", size=15, color="E59AB8", bold=True)
text(s, M, 3.0, W - 2 * M, 1.6, "أميرة السبوع: من داتا متلخبطة لقرارات نقدر نثق فيها", size=40, color=WHITE, bold=True)
text(s, W - M - 9.5, 4.65, 9.5, 1.0, "إزاي حوّلنا 6 أسابيع من داتا محل حقيقي لطبقة موثوقة، وداشبورد بتقفل المشاكل مش بس بتعرضها، و5 workflows بتتحرك لوحدها",
     size=17, color="D9CFD8")
text(s, M, 6.55, W - 2 * M, 0.4, "أمير · Junior AI Automation Engineer · ديسمبر 2026", size=13, color="B3A6B2")
notes(s, "افتتاحية 20 ثانية: ده محل حقيقي بيبيع هدايا سبوع. خدنا داتا 6 أسابيع من السيستم بتاعه. السؤال كان: نقدر نثق في الأرقام؟ والإجابة كانت لأ. فالقصة دي هي إزاي بنينا أرقام نثق فيها، وبعدها إزاي حوّلناها لحلول.")

# ======================================================================= 2. the story in a minute
s = new("القصة في دقيقة", "المحل بيبيع كويس… بس مش شايف نفسه", 2,
        "اربع أرقام بيلخصوا الموقف. إضافات الخزنة في الجدول 13 ضعف الحقيقي. فيه فلوس بتدخل من غير فاتورة. محدش عارف الربح. وفيه فلوس قاعدة عند العملاء. وكمان 178 تعديل فلوس من غير ما حد يراجعهم.")
cards = [("13×", "إضافات الخزنة في الجدول 3.2 مليون، والحقيقي 247 ألف بس", ROSE),
         ("142,830", "جنيه دخلوا من غير فاتورة (13.7% فوق المبيعات)", ROSE),
         ("46%", "بس من الإيراد تكلفته معروفة، فالربح الحقيقي مجهول", BLUE),
         ("122,227", "جنيه عند العملاء، منهم 54,925 عدّى عليهم أكتر من أسبوعين", BLUE)]
cw, gap = (W - 2 * M - 3 * 0.3) / 4, 0.3
for i, (big, lab, col) in enumerate(cards):
    x = W - M - (i + 1) * cw - i * gap
    stat_card(s, x, 2.0, cw, 2.75, big, lab, big_color=col, big_size=36)
box(s, M, 5.1, W - 2 * M, 1.35, ROSE_SOFT)
text(s, M + 0.35, 5.1, W - 2 * M - 0.7, 1.35,
     [[("178", {"bold": True, "color": ROSE, "size": 22}), (" تعديل ومسح فلوس في 6 أسابيع، ", {}), ("89%", {"bold": True, "color": ROSE, "size": 22}),
       (" منهم من user واحد، و", {}), ("0", {"bold": True, "color": ROSE, "size": 22}), (" موافقات من المالك", {})]],
     size=18, color=INK, anchor="m")

# ======================================================================= 3. the brief
s = new("المطلوب", "الـ brief: «الجزء الصعب إن الداتا تبقى موثوقة»", 3,
        "الـ brief كان طالب 6 حاجات: معمل لجودة الداتا، و5 تطبيقات BI و AI. وكل App ليه سؤال بيزنس. وقواعد المنتور: الـ preprocessing يبقى أوتوماتيك جوه الكود، ومفيش داتا تطلع على AI أونلاين، والداتابيز PostgreSQL. ومشينا بالترتيب: نفهم، نلاقي المشاكل، نأكدها بالأرقام، وبعدين الحلول. مثال: أول رقم قال الشنط 61% من المبيعات، وبعد تنضيف الأسماء طلعت 52%.")
items = [("Data Quality Lab", "نقدر نثق في الداتا؟"), ("App 1 · Executive", "البيزنس بيكسب كام فعلًا؟"),
         ("App 2 · Pricing & Profit", "فين الأسعار والهوامش الغلط؟"), ("App 3 · Customer 360", "مين بيرجع ومين بيمشي وليه؟"),
         ("App 4 · Treasury", "نقدر نثق في رصيد الخزنة؟"), ("App 5 · Forecasting", "الطلب رايح فين؟")]
gw, gh, gx, gy = 2.75, 1.85, 0.3, 0.3
for i, (t1, t2) in enumerate(items):
    r, c = divmod(i, 3)
    x = W - M - (c + 1) * gw - c * gx
    y = 1.95 + r * (gh + gy)
    box(s, x, y, gw, gh, BLUE_SOFT if i else ROSE_SOFT)
    text(s, x + 0.25, y + 0.3, gw - 0.5, 0.5, t1, size=15, color=BLUE if i else ROSE, bold=True)
    text(s, x + 0.25, y + 0.85, gw - 0.5, 0.9, t2, size=17, color=INK)
rx = M
box(s, rx, 1.95, 3.3, 2 * gh + gy, SOFT)
text(s, rx + 0.3, 2.2, 2.7, 0.45, "قواعد المنتور", size=16, color=INK, bold=True)
rules = ["الـ preprocessing أوتوماتيك جوه الكود", "ممنوع نرفع الداتا لـ AI أونلاين", "الداتابيز PostgreSQL", "ممنوع شغل يدوي على الداتا", "ممنوع نمسح صفوف من غير سبب"]
text(s, rx + 0.3, 2.75, 2.7, 3.0, [[("✓  ", {"color": TEAL, "bold": True}), (r, {})] for r in rules], size=14, color=TEXT2, space=10)

# ======================================================================= 5. the business
s = new("البيزنس", "هدايا سبوع بالطلب، بعربون وباقي", 5,
        "البيزنس: شنط وبوكسات سبوع بتتملي وبتتخصص باسم المولود ولونه. الأوردر بيبقى كمية، بعربون، والباقي بعد حوالي 4 أيام. نص المبيعات شنط، ونص المبيعات على مندوبة واحدة.")
chain = ["موردين\nشنط · شيكولاتة · تل", "تجهيز وتخصيص\nاسم المولود + اللون", "أوردر + عربون\nمعرض أو أونلاين", "بعد ~4 أيام\nاستلام + الباقي"]
cw2 = 1.75
for i, c in enumerate(chain):
    x = W - M - (i + 1) * cw2 - i * 0.4
    box(s, x, 2.0, cw2, 1.55, BLUE_SOFT)
    t1, t2 = c.split("\n")
    text(s, x + 0.15, 2.2, cw2 - 0.3, 0.45, t1, size=15, color=BLUE, bold=True, align="c")
    text(s, x + 0.15, 2.7, cw2 - 0.3, 0.75, t2, size=13, color=TEXT2, align="c")
    if i < 3:
        arrow(s, x - 0.37, 2.62, 0.34, 0.3)
text(s, W - M - 8.2, 3.85, 8.2, 2.6,
     [[("البيع من المعرض و", {}), ("Instagram", {"bold": True}), ("، والفلوس cash وInstaPay وwallet.", {})],
      [("الأوردر دفعة كمية: نص السطور ", {}), ("10 قطع أو أكتر", {"bold": True}), ("، وربعها 40 قطعة أو أكتر.", {})],
      [("أكبر 20% من الفواتير = ", {}), ("58.6%", {"bold": True}), (" من المبيعات.", {})]],
     size=16, color=TEXT2, space=12)
kp = [("1,045,974", "جنيه مبيعات مفوترة في 6 أسابيع"), ("396", "فاتورة شغالة"), ("52%", "من المبيعات شنط"), ("51%", "من المبيعات على مندوبة واحدة")]
for i, (big, lab) in enumerate(kp):
    y = 2.0 + i * 1.12
    box(s, M, y, 3.6, 0.98, SOFT)
    text(s, M + 0.25, y, 1.75, 0.98, big, size=22, color=ROSE if i == 3 else INK, bold=True, anchor="m", align="l")
    text(s, M + 1.95, y, 1.45, 0.98, lab, size=12, color=TEXT2, anchor="m")

# ======================================================================= 67. can we trust the data + the trusted layer
s = new("السؤال الأول", "نقدر نثق في الداتا؟ لأ، فبنينا طبقة نثق فيها", 0,
        "أول اكتشاف: جدول الخزنة بيقول إن اللي دخل 3.2 مليون، والحقيقي 247 ألف. عرفنا الحقيقي من الـ audit log، لأنه مطابق 100% لكل الجداول التانية، والجدول ده لوحده مختلف. بعدها بنينا 4 طبقات: الخام زي ما هو، وstaging، وclean فيها التصليحات، وmart للتحليل. كل تصليح متسجل بقاعدته ودليله، ومفيش صف اتمسح. وتنضيف أسماء المنتجات اتعمل بموديل local جوه الكود، فمفيش داتا طلعت برّه الجهاز.")
cd = CategoryChartData()
cd.categories = ["جدول الخزنة", "الـ audit log (الحقيقي)"]
cd.add_series("جنيه", (3214982.42, 246897.5))
gf = s.shapes.add_chart(XL_CHART_TYPE.BAR_CLUSTERED, Inches(M), Inches(1.85), Inches(5.8), Inches(2.55), cd)
ch = gf.chart
ch.has_legend = False
ch.has_title = False
pl = ch.plots[0]
pl.gap_width = 60
pl.has_data_labels = True
pl.data_labels.number_format = "#,##0"
pl.data_labels.number_format_is_linked = False
pl.data_labels.position = XL_LABEL_POSITION.OUTSIDE_END
pl.data_labels.font.size = Pt(14)
pl.data_labels.font.bold = True
pl.data_labels.font.color.rgb = rgb(INK)
for idx, col in enumerate([ROSE, TEAL]):
    pt = pl.series[0].points[idx]
    pt.format.fill.solid()
    pt.format.fill.fore_color.rgb = rgb(col)
va = ch.value_axis
va.visible = False
va.has_major_gridlines = False
va.maximum_scale = 4000000
ca = ch.category_axis
ca.tick_labels.font.size = Pt(13)
ca.tick_labels.font.color.rgb = rgb(TEXT2)
ca.format.line.fill.background()
ca.reverse_order = True
text(s, M, 4.42, 5.8, 0.35, "إضافات الخزنة من 9 أكتوبر لـ 21 نوفمبر، محسوبة من الداتا", size=11, color=MUTED, align="l")
finds = [("الـ audit log = مصدر الحقيقة", "مطابق 100% لكل الجداول، وجدول الخزنة لوحده مختلف"),
         ("42 جدول، منهم 17 فاضيين", "مفيش مخزون ولا مشتريات متسجلة، فمنخترعش تحليل ليهم"),
         ("التليفونات متقنّعة، والتكلفة صفر = مجهولة", "0 من 335 عميل برقم حقيقي، والتكلفة الصفر متتحسبش صفر")]
for i, (a, b) in enumerate(finds):
    y = 1.9 + i * 0.86
    badge(s, W - M - 0.46, y + 0.04, 0.46, str(i + 1), fill=ROSE if i == 0 else BLUE, size=13)
    text(s, M + 6.3, y, W - M - (M + 6.3) - 0.65, 0.4, a, size=15, color=INK, bold=True)
    text(s, M + 6.3, y + 0.4, W - M - (M + 6.3) - 0.65, 0.4, b, size=12, color=TEXT2)
st = [("1,182", "تصليح وعلامة (1,090 + 92)، كل واحد بقاعدته ودليله، و0 صفوف اتمسحت", INK),
      ("779 → 732", "اسم منتج بعد التنضيف بموديل local، و0 دمج غلط في 30 زوج اختبار", INK),
      ("10/10", "رقم أساسي طابق لما الطبقة الموثوقة اتشغلت على PostgreSQL 16", TEAL)]
sw3 = (W - 2 * M - 2 * 0.3) / 3
for i, (big, lab, col) in enumerate(st):
    x = W - M - (i + 1) * sw3 - i * 0.3
    box(s, x, 4.9, sw3, 1.6, SOFT)
    text(s, x + 0.3, 5.05, sw3 - 0.6, 0.55, big, size=28, color=col, bold=True)
    text(s, x + 0.3, 5.68, sw3 - 0.6, 0.75, lab, size=13, color=TEXT2)

# ======================================================================= 8. the problems
s = new("المشاكل", "12 مشكلة اتأكدت بالأرقام، وده ترتيبها", 8,
        "اكتشفنا 12 مشكلة، وكل واحدة اتأكدت بأرقام. رتبناهم بالأثر في الثقة. أول حاجة الخزنة، لأنها لو غلط كل الأرقام التانية تتشك فيها.")
probs = [("الخزنة مش موثوقة", "P1 · P3 · P4", "الإضافات 13 ضعف الحقيقي، و89% من التعديلات من شخص واحد"),
         ("فلوس بتدخل من غير فاتورة", "P2", "142,830 جنيه = 13.7% من المبيعات، أغلبهم باقي أوردرات"),
         ("الربح والمنتجات والموردين مش معروفين", "P8 · P9 · P12", "568,716 مبيعات من غير تكلفة، وأسماء المنتجات مكتوبة بالإيد"),
         ("مديونية بتتأخر", "P5", "49 فاتورة = 122,227، منهم 54,925 عدّى عليهم أسبوعين"),
         ("طلب متقلّب واعتماد على مندوبة واحدة", "P11 · P10", "أيام بتوصل 3× اليوم العادي، وNour = 51% من المبيعات")]
for i, (a, tag, b) in enumerate(probs):
    y = 1.9 + i * 0.97
    box(s, M, y, W - 2 * M, 0.82, ROSE_SOFT if i < 2 else SOFT)
    badge(s, W - M - 0.72, y + 0.14, 0.54, str(i + 1), fill=ROSE if i < 2 else BLUE, size=15)
    text(s, W - M - 5.6, y, 4.7, 0.82, a, size=16, color=INK, bold=True, anchor="m")
    text(s, M + 1.6, y, 5.25, 0.82, b, size=14, color=TEXT2, anchor="m")
    text(s, M + 0.25, y, 1.3, 0.82, tag, size=12, color=MUTED, anchor="m", align="l")

# ======================================================================= 10. solutions
s = new("الحلول", "كل مشكلة ليها قرار في الداشبورد، وworkflow في n8n", 10,
        "كل مشكلة اتحولت لقايمة شغل في الداشبورد فيها زرار قرار، ومعاها workflow في n8n بينفّذ اللي محتاج فعل برّه. التذكير بيقرا قايمة التحصيل نفسها. الـ maker-checker بيوقف أي تعديل كبير لحد ما المالك يوافق من Telegram. والأخير فكرة محدش طلبها: الأوردر الأونلاين يبقى فاتورة بالعربون من أول دقيقة، لأن ده مصدر الـ 142,830.")
rows = [("المشكلة", "في الداشبورد (القرار)", "في n8n (الفعل)"),
        ("P5 المديونية", "قايمة تحصيل: اتحصّل · وعد بتاريخ · تذكير", "WF1 · كل يوم 10:00: يبعت التذكير ويعلّم إنه اتبعت"),
        ("P3 تعديلات الفلوس", "مراجعة المالك: موافق · مرفوض · استفسار", "WF2 · أي مسح، أو تعديل 1,000 جنيه أو أكتر، يستنى المالك"),
        ("P2 من غير فاتورة", "اربط بفاتورة · محتاج فاتورة · مش بيع", "WF5 · الأوردر الأونلاين يبقى فاتورة بالعربون"),
        ("P8 الربح", "اكتب التكلفة، والهامش يتحسب على طول", "WF3 · كل سبت: ملخص المالك، 5 أرقام + 3 أفعال"),
        ("P9 الأسماء", "نفس المنتج · مختلف (والتكلفة بتمشي معاه)", "—"),
        ("P11 الطلب", "خطة شراء الشنط بمدى ونسبة الألوان", "WF4 · كل ليلة 21:00: تنبيه لو اليوم شاذ")]
tbl = s.shapes.add_table(len(rows), 3, Inches(M), Inches(1.9), Inches(W - 2 * M), Inches(4.7)).table
tbl._tbl.tblPr.set("rtl", "1")
tbl._tbl.tblPr.set("bandRow", "0")
tbl._tbl.tblPr.set("firstRow", "1")
for c, wd in enumerate([2.3, 4.6, 5.233]):
    tbl.columns[c].width = Inches(wd)
for r, row in enumerate(rows):
    tbl.rows[r].height = Inches(0.62 if r else 0.55)
    for c, val in enumerate(row):
        cell = tbl.cell(r, c)
        cell.fill.solid()
        cell.fill.fore_color.rgb = rgb(DARK if r == 0 else (SOFT if r % 2 else WHITE))
        cell.margin_left = cell.margin_right = Inches(0.15)
        cell.vertical_anchor = MSO_ANCHOR.MIDDLE
        tf = cell.text_frame
        tf.word_wrap = True
        p = tf.paragraphs[0]
        p.alignment = PP_ALIGN.RIGHT
        p._p.get_or_add_pPr().set("rtl", "1")
        add_runs(p, val, 13, WHITE if r == 0 else (INK if c == 0 else TEXT2), bold=(r == 0 or c == 0))

# ======================================================================= 11. the dashboard
s = new("الداشبورد", "داشبورد واحدة: نشوف المشكلة ونقفلها من نفس المكان", 11,
        "داشبورد واحدة بالـ 5 Apps. فوق كل صفحة سويتش: المطلوب أو التحليل. الشريط اللي فوق فيه عدد البنود المفتوحة في كل صفحة. وكل دور بيدخل بـ PIN وبيشوف المتاح له بس. ولو اتفتحت كملف من غير سيرفر، بتبقى تحليل للقراية بس.")
pic = s.shapes.add_picture(str(SP / "dash_home.png"), Inches(M), Inches(1.95), Inches(7.4))
pic.line.color.rgb = rgb(LINE)
pic.line.width = Pt(1)
feats = [("5 Apps + جودة الداتا", "كل App من الـ brief صفحة، عربي وإنجليزي"),
         ("«المطلوب | التحليل»", "صفحة واحدة بتعرض واحد منهم، فمش طويلة"),
         ("رقم جنب كل صفحة", "عدد البنود المفتوحة، وبيقل مع كل قرار"),
         ("3 أدوار بـ PIN", "المالك · الأدمن · المندوب، كل دور المتاح له بس"),
         ("offline أو live", "ملف للقراية، أو من السيرفر بقوايم الشغل")]
for i, (a, b) in enumerate(feats):
    y = 1.95 + i * 0.93
    badge(s, W - M - 0.42, y + 0.05, 0.42, "✓", fill=TEAL, size=13)
    text(s, M + 7.75, y, W - M - (M + 7.75) - 0.6, 0.4, a, size=15, color=INK, bold=True)
    text(s, M + 7.75, y + 0.4, W - M - (M + 7.75) - 0.6, 0.45, b, size=12, color=TEXT2)

# ======================================================================= 12. closed loop
s = new("الحلقة المقفولة", "القرار بيتسجل، والرقم بينزل، والأتمتة بتنفّذ", 12,
        "ده أهم سلايد. المالك بياخد قرار من القايمة، القرار بيتسجل باسمه ووقته، العداد بينزل قدامه، والـ n8n بينفّذ اللي محتاج فعل برّه زي التذكير، وبيكتب إنه اتنفّذ. ودي أرقام من تجربة حقيقية على الداشبورد.")
flow = [("القايمة", "الأقدم والأكبر الأول"), ("قرار في الصف", "ضغطة واحدة"), ("يتسجل في ops", "مين + إمتى، من غير مسح"),
        ("العدّاد ينزل", "قدام المالك على طول"), ("n8n ينفّذ", "ويكتب إنه اتنفّذ")]
fw = (W - 2 * M - 4 * 0.45) / 5
for i, (a, b) in enumerate(flow):
    x = W - M - (i + 1) * fw - i * 0.45
    box(s, x, 1.95, fw, 1.45, ROSE_SOFT if i in (1, 3) else BLUE_SOFT)
    text(s, x + 0.1, 2.12, fw - 0.2, 0.45, a, size=16, color=ROSE if i in (1, 3) else BLUE, bold=True, align="c")
    text(s, x + 0.1, 2.6, fw - 0.2, 0.7, b, size=12, color=TEXT2, align="c")
    if i < 4:
        arrow(s, x - 0.4, 2.52, 0.34, 0.3)
text(s, M, 3.75, W - 2 * M, 0.4, "اتجرّب على الداشبورد بقرار من كل نوع (وبعدها قرارات التجربة اتمسحت)", size=14, color=MUTED)
tests = [("اتحصّل", "122,227", "112,227"), ("تكلفة شنطة", "46.1%", "49.1%"), ("مرفوض", "94", "93"), ("محتاج فاتورة", "142,830", "125,230")]
tw = (W - 2 * M - 3 * 0.3) / 4
for i, (a, b, c) in enumerate(tests):
    x = W - M - (i + 1) * tw - i * 0.3
    box(s, x, 4.3, tw, 2.1, SOFT)
    text(s, x + 0.25, 4.5, tw - 0.5, 0.4, a, size=15, color=TEXT2, bold=True)
    text(s, x + 0.25, 5.0, tw - 0.5, 0.45, "كان " + b, size=17, color=MUTED)
    text(s, x + 0.25, 5.5, tw - 0.5, 0.7, c, size=28, color=TEAL, bold=True)

# ======================================================================= 1415. verification + honest limits
s = new("التحقق والحدود", "كل رقم مهم اتحسب مرتين، ودي الحدود بصراحة", 0,
        "مفيش رقم اتقال قبل ما يتحقق منه: الأرقام الأساسية اتحسبت بـ Python وبـ SQL بمنطق مختلف، والطبقة الموثوقة اتراجعت لوحدها، واتشغلت على PostgreSQL، وكل رقم في الداشبورد اتراجع من مصدره. وكل رقم عليه tag. والحدود: التليفونات متقنّعة، ومفيش API، و6 أسابيع بس، والـ PIN للدور مش لكل شخص. والموديل الـ local اتكتب بـ numpy بدل Ollama، ومفيش ولا صف خرج من الجهاز.")
ver = [("18/18", "Python و SQL", "الأرقام الأساسية بكودين مختلفين"), ("22/22", "الطبقة الموثوقة", "الخزنة اتبنت تاني من سجل التصليحات، و0 صفوف ممسوحة"),
       ("10/10", "PostgreSQL 16", "الطبقة الموثوقة على الداتابيز الحقيقية"), ("24/24", "الداشبورد", "كل رقم معروض اتراجع من مصدره")]
vw = (W - 2 * M - 3 * 0.3) / 4
for i, (big, a, b) in enumerate(ver):
    x = W - M - (i + 1) * vw - i * 0.3
    box(s, x, 1.85, vw, 1.85, TEAL_SOFT)
    text(s, x + 0.25, 1.98, vw - 0.5, 0.6, big, size=30, color=TEAL, bold=True)
    text(s, x + 0.25, 2.65, vw - 0.5, 0.35, a, size=14, color=INK, bold=True)
    text(s, x + 0.25, 3.02, vw - 0.5, 0.6, b, size=12, color=TEXT2)
text(s, M, 3.88, W - 2 * M, 0.4,
     [[("كل رقم عليه tag: ", {"bold": True, "color": INK}), ("computed", {"bold": True, "color": TEAL}), (" اتحسب من الداتا · ", {}),
       ("scenario", {"bold": True, "color": "6F5BC8"}), (" افتراض مكتوب جنبه · ", {}), ("hypothesis", {"bold": True, "color": AMBER}), (" لسه العميل يأكده", {})]],
     size=14, color=TEXT2)
lims = [("التليفونات متقنّعة", "التذكير شغال، بس محتاج الأرقام الحقيقية من السيستم"),
        ("مفيش API للسيستم", "عمل الفاتورة أوتوماتيك مستني API"),
        ("6 أسابيع بس", "مفيش موسمية، فالتوقع مدى مش رقم"),
        ("PIN لكل دور", "بيفصل الشغل، بس مش حساب لكل شخص")]
lw = (W - 2 * M - 0.3) / 2
for i, (a, b) in enumerate(lims):
    r, c = divmod(i, 2)
    x = W - M - (c + 1) * lw - c * 0.3
    y = 4.45 + r * 1.05
    box(s, x, y, lw, 0.9, SOFT)
    text(s, x + lw - 0.3 - 2.1, y, 2.1, 0.9, a, size=15, color=INK, bold=True, anchor="m")
    text(s, x + 0.3, y, lw - 0.6 - 2.25, 0.9, b, size=13, color=TEXT2, anchor="m")

# ======================================================================= 16. closing
s = prs.slides.add_slide(BLANK)
bg(s, DARK)
text(s, M, 0.6, W - 2 * M, 0.4, "الخطوة الجاية", size=15, color="E59AB8", bold=True)
text(s, M, 1.0, W - 2 * M, 1.0, "المطلوب من المحل: 20 دقيقة و5 إجابات", size=36, color=WHITE, bold=True)
qs = ["أرقام التليفونات في الـ export متقنّعة عن قصد؟", "فيه API للسيستم يعمل فاتورة ودفعة؟", "1,000 جنيه حد مناسب لموافقة المالك على التعديل؟", "التنبيهات تروح فين ولمين؟", "«عميل تجريبي» (22,870 جنيه): فواتير تجربة ولا مبيعات؟"]
for i, q in enumerate(qs):
    y = 2.2 + i * 0.78
    badge(s, W - M - 0.55, y, 0.55, str(i + 1), fill=ROSE, size=15)
    text(s, W - M - 7.4, y, 6.7, 0.55, q, size=18, color=WHITE, anchor="m")
box(s, M, 2.2, 4.6, 2.75, DARK2)
text(s, M + 0.3, 2.4, 4.0, 0.45, "المرحلة الجاية", size=17, color="E59AB8", bold=True)
text(s, M + 0.3, 2.95, 4.0, 2.4, ["تقفيل الخزنة اليومي (P4)", "دفتر الموردين بدل الملاحظات (P12)", "فصل فلوس الشركاء (P6)", "زرار واتساب في التحصيل بعد الأرقام الحقيقية"],
     size=14, color="D9CFD8", space=10)
text(s, M, 6.3, W - 2 * M, 0.5, "أمير · HVIA · شكرًا", size=14, color="B3A6B2")
notes(s, "الختام: مش محتاجين غير 20 دقيقة من المحل نأكد فيهم 5 حاجات، وبعدها التشغيل الفعلي. والمرحلة الجاية فيها 3 حلول كمان جاهزين في الشكل نفسه.")

cp = prs.core_properties
cp.author = cp.last_modified_by = "Amir"
cp.title = "Amira Al Sebou: the story"
cp.comments = ""
prs.save(OUT)
print("saved", OUT, len(prs.slides), "slides")
