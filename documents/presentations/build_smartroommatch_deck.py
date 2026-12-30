from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.dml import MSO_THEME_COLOR
from pptx.enum.text import MSO_AUTO_SIZE
from pptx.enum.dml import MSO_LINE
from pptx.oxml.xmlchemy import OxmlElement
from pptx.oxml.ns import qn
from pathlib import Path

HERE = Path(__file__).resolve().parent          # smartroomfit/documents/presentations
PROJECT = HERE.parents[1]                       # smartroomfit/
OUT = HERE / "SmartRoomMatch_Investor_Pitch.pptx"
DIAGRAMS = PROJECT / "documents" / "diagrams"
ASSETS = PROJECT / "frontend" / "assets"

W, H = 13.333, 7.5
NAVY = RGBColor(12, 24, 43)
INK = RGBColor(24, 35, 51)
MUTED = RGBColor(92, 108, 126)
TEAL = RGBColor(18, 166, 166)
MINT = RGBColor(222, 247, 241)
CORAL = RGBColor(244, 115, 93)
GOLD = RGBColor(244, 181, 73)
PALE = RGBColor(246, 249, 251)
WHITE = RGBColor(255, 255, 255)
LINE = RGBColor(220, 229, 235)
GREEN = RGBColor(39, 160, 105)

prs = Presentation()
prs.slide_width = Inches(W)
prs.slide_height = Inches(H)
blank = prs.slide_layouts[6]

def set_bg(slide, color=WHITE):
    fill = slide.background.fill
    fill.solid()
    fill.fore_color.rgb = color

def rect(slide, x, y, w, h, fill, radius=False, line=None):
    shape = slide.shapes.add_shape(
        MSO_SHAPE.ROUNDED_RECTANGLE if radius else MSO_SHAPE.RECTANGLE,
        Inches(x), Inches(y), Inches(w), Inches(h)
    )
    shape.fill.solid()
    shape.fill.fore_color.rgb = fill
    shape.line.color.rgb = line or fill
    if radius:
        shape.adjustments[0] = 0.08
    return shape

def line(slide, x1, y1, x2, y2, color=LINE, width=1.2):
    shape = slide.shapes.add_connector(1, Inches(x1), Inches(y1), Inches(x2), Inches(y2))
    shape.line.color.rgb = color
    shape.line.width = Pt(width)
    return shape

def text(slide, value, x, y, w, h, size=16, color=INK, bold=False,
         font="Aptos", align=PP_ALIGN.LEFT, valign=MSO_ANCHOR.TOP,
         margin=0.04, italic=False):
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = box.text_frame
    tf.clear()
    tf.word_wrap = True
    tf.margin_left = Inches(margin)
    tf.margin_right = Inches(margin)
    tf.margin_top = Inches(margin)
    tf.margin_bottom = Inches(margin)
    tf.vertical_anchor = valign
    p = tf.paragraphs[0]
    p.alignment = align
    run = p.add_run()
    run.text = value
    run.font.name = font
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.italic = italic
    run.font.color.rgb = color
    return box

def bullet_list(slide, items, x, y, w, h, size=14, color=INK, gap=0.28):
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = box.text_frame
    tf.clear()
    tf.word_wrap = True
    tf.margin_left = Inches(0.06)
    tf.margin_right = Inches(0.04)
    for i, item in enumerate(items):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.text = item
        p.level = 0
        p.font.name = "Aptos"
        p.font.size = Pt(size)
        p.font.color.rgb = color
        p.space_after = Pt(gap * 12)
        p.bullet = True
    return box

def title(slide, kicker, heading, sub=None, dark=False):
    c = WHITE if dark else INK
    mc = RGBColor(170, 212, 211) if dark else TEAL
    text(slide, kicker.upper(), 0.65, 0.38, 4.5, 0.28, 10, mc, True)
    text(slide, heading, 0.65, 0.72, 12.0, 0.62, 27, c, True)
    if sub:
        text(slide, sub, 0.68, 1.36, 11.6, 0.36, 11, WHITE if dark else MUTED)

def footer(slide, n, dark=False):
    c = RGBColor(180, 198, 208) if dark else MUTED
    line(slide, 0.65, 7.08, 12.67, 7.08, RGBColor(62, 83, 101) if dark else LINE, 0.7)
    text(slide, "SMARTROOMMATCH  /  INVESTOR BRIEF", 0.68, 7.14, 4, 0.16, 8, c, True)
    text(slide, f"{n:02d}", 12.08, 7.12, 0.55, 0.18, 9, c, True, align=PP_ALIGN.RIGHT)

def add_image(slide, path, x, y, w, h):
    if Path(path).exists():
        return slide.shapes.add_picture(str(path), Inches(x), Inches(y), Inches(w), Inches(h))
    return None

def pill(slide, label, x, y, w, fill=MINT, color=TEAL):
    rect(slide, x, y, w, 0.34, fill, True, fill)
    text(slide, label.upper(), x, y + 0.04, w, 0.22, 8, color, True, align=PP_ALIGN.CENTER)

def metric(slide, value, label, x, y, w, color=TEAL):
    text(slide, value, x, y, w, 0.42, 23, color, True)
    text(slide, label, x, y + 0.43, w, 0.42, 10, MUTED)

def card(slide, x, y, w, h, heading, body, accent=TEAL, fill=PALE):
    rect(slide, x, y, w, h, fill, True, fill)
    rect(slide, x, y, 0.07, h, accent, True, accent)
    text(slide, heading, x + 0.22, y + 0.18, w - 0.4, 0.28, 13, INK, True)
    text(slide, body, x + 0.22, y + 0.55, w - 0.42, h - 0.65, 10.5, MUTED)

def add_notes(slide, notes):
    notes_slide = slide.notes_slide
    tf = notes_slide.notes_text_frame
    tf.text = notes

def new_slide(bg=WHITE):
    s = prs.slides.add_slide(blank)
    set_bg(s, bg)
    return s

# 1 Cover
s = new_slide(NAVY)
add_image(s, ASSETS / "hero" / "room-after.jpg", 7.72, 0, 5.61, 7.5)
rect(s, 7.72, 0, 5.61, 7.5, NAVY)
add_image(s, ASSETS / "hero" / "room-after.jpg", 7.72, 0, 5.61, 7.5)
overlay = rect(s, 7.72, 0, 5.61, 7.5, NAVY)
overlay.fill.transparency = 28
text(s, "SMARTROOMMATCH", 0.78, 0.72, 5.8, 0.32, 13, RGBColor(145, 225, 215), True)
text(s, "Buy furniture\nwith confidence.", 0.76, 1.65, 6.7, 1.5, 39, WHITE, True)
text(s, "An augmented-reality integrated e-commerce platform that turns a room photo into a more confident furniture decision.", 0.8, 3.48, 5.65, 0.86, 17, RGBColor(215, 229, 235))
pill(s, "Investor / Incubation Committee", 0.8, 5.06, 2.45, TEAL, WHITE)
text(s, "Final Year Project venture concept  |  Islamabad", 0.8, 5.62, 5.9, 0.3, 11, RGBColor(178, 197, 207))
text(s, "From browse → visualize → enquire → buy", 0.8, 6.44, 5.4, 0.3, 12, GOLD, True)
add_notes(s, "Opening: SmartRoomMatch reduces uncertainty at the point where furniture e-commerce loses the sale—when customers cannot picture the item in their own room.")

# 2 Executive summary / scorecard
s = new_slide()
title(s, "01 / Executive summary", "A decision layer for high-consideration furniture purchases", "Built to answer the scorecard: product clarity, customer need, market logic, operational readiness, and credible finance.")
rect(s, 0.68, 1.95, 4.15, 4.55, NAVY, True, NAVY)
text(s, "THE INVESTMENT CASE", 0.98, 2.25, 2.8, 0.25, 10, RGBColor(160, 219, 211), True)
text(s, "Furniture is visual.\nThe purchase journey should be too.", 0.98, 2.78, 3.3, 1.05, 24, WHITE, True)
text(s, "SmartRoomMatch combines room-image understanding, catalogue metadata, and visual previews to reduce mismatch risk before checkout.", 0.98, 4.16, 3.25, 0.93, 12, RGBColor(215, 229, 235))
text(s, "Stage-gated launch; guidance, not guaranteed measurement.", 0.98, 5.78, 3.25, 0.3, 10, GOLD, True)
metric(s, "60", "maximum scorecard points", 5.3, 2.12, 1.6)
metric(s, "48", "minimum total for induction", 7.18, 2.12, 1.8, CORAL)
metric(s, "10/15", "minimum in each quadrant", 9.35, 2.12, 2.1, GOLD)
text(s, "Scorecard coverage", 5.3, 3.05, 2.4, 0.3, 14, INK, True)
rows = [
    ("Marketing", "Customer, market, competition, acquisition", 15, TEAL),
    ("Operations", "Execution, risk, 6-month deliverables", 15, CORAL),
    ("Finances", "Assumptions, cash flow, funding, income", 15, GOLD),
    ("Management", "Roles, resilience, HR, operating plan", 15, GREEN),
]
for i, (a, b, points, col) in enumerate(rows):
    yy = 3.52 + i * 0.62
    rect(s, 5.3, yy, 0.12, 0.38, col, True, col)
    text(s, a, 5.56, yy + 0.03, 1.3, 0.24, 11, INK, True)
    text(s, b, 6.9, yy + 0.03, 4.6, 0.24, 10, MUTED)
    text(s, "15", 11.78, yy + 0.03, 0.45, 0.24, 11, col, True, align=PP_ALIGN.RIGHT)
footer(s, 2)

# 3 Problem
s = new_slide(PALE)
title(s, "02 / Problem", "Furniture e-commerce breaks at the moment of fit", "The customer can see the product, but cannot confidently see the outcome.")
add_image(s, ASSETS / "images" / "rooms" / "hero-living-room.jpg", 0.7, 2.0, 5.1, 4.25)
rect(s, 0.7, 5.35, 5.1, 0.9, NAVY, True, NAVY)
text(s, "The question behind every cart:", 0.95, 5.56, 2.9, 0.22, 11, RGBColor(170, 212, 211), True)
text(s, "“Will this actually work in my room?”", 0.95, 5.86, 4.3, 0.25, 16, WHITE, True)
card(s, 6.3, 2.0, 2.85, 1.35, "Visual uncertainty", "A product image is isolated from the customer’s room, style and constraints.", CORAL)
card(s, 9.4, 2.0, 2.85, 1.35, "Fit anxiety", "A single 2D photo cannot guarantee exact dimensions or 3D reconstruction.", GOLD)
card(s, 6.3, 3.65, 2.85, 1.35, "Choice overload", "Customers compare by price and photos, not contextual suitability.", TEAL)
card(s, 9.4, 3.65, 2.85, 1.35, "Return friction", "Mismatch creates disappointment, support costs and avoidable reverse logistics.", GREEN)
text(s, "Business consequence", 6.35, 5.55, 2.3, 0.25, 12, INK, True)
text(s, "The platform that reduces uncertainty can earn more qualified enquiries, higher conversion intent and better post-purchase confidence.", 6.35, 5.88, 5.6, 0.6, 14, INK, True)
footer(s, 3)

# 4 Solution
s = new_slide()
title(s, "03 / Solution", "SmartRoomMatch makes the room the starting point", "A practical, web-first experience: understand the room, shortlist suitable products, and preview before deciding.")
add_image(s, ASSETS / "images" / "about" / "zone-fit.jpg", 8.62, 1.82, 3.93, 4.68)
rect(s, 8.62, 5.65, 3.93, 0.85, NAVY, True, NAVY)
text(s, "Preview is guidance—not a measurement guarantee.", 8.9, 5.91, 3.35, 0.3, 11, WHITE, True, align=PP_ALIGN.CENTER)
steps = [
    ("01", "Upload", "Room photo with lightweight validation"),
    ("02", "Understand", "Objects, zones and room context"),
    ("03", "Match", "Category + dimensions + context"),
    ("04", "Preview", "Visualise selected furniture"),
    ("05", "Act", "Enquire, save or purchase"),
]
for i, (num, head, body) in enumerate(steps):
    yy = 1.92 + i * 0.86
    rect(s, 0.82, yy, 0.56, 0.56, TEAL if i < 4 else CORAL, True, TEAL if i < 4 else CORAL)
    text(s, num, 0.82, yy + 0.12, 0.56, 0.22, 11, WHITE, True, align=PP_ALIGN.CENTER)
    text(s, head, 1.65, yy + 0.02, 2.2, 0.25, 14, INK, True)
    text(s, body, 1.65, yy + 0.31, 5.7, 0.25, 11, MUTED)
    if i < 4:
        line(s, 1.1, yy + 0.58, 1.1, yy + 0.86, RGBColor(150, 210, 206), 1.4)
text(s, "Outcome", 5.85, 5.72, 1.2, 0.22, 11, TEAL, True)
text(s, "A shorter path from inspiration to a credible buying decision.", 5.85, 6.02, 2.5, 0.55, 17, INK, True)
footer(s, 4)

# 5 Journey
s = new_slide(PALE)
title(s, "04 / Product journey", "One connected journey from image to intent", "Each step produces a customer-facing value signal and a measurable product event.")
stages = [
    ("01", "Upload room", "Drag-and-drop photo\n+ quality checks", TEAL),
    ("02", "Analyse scene", "Computer vision +\nroom description", CORAL),
    ("03", "Find zones", "Potential placement\nareas, with confidence", GOLD),
    ("04", "Recommend", "Catalog filters:\ncategory, style, size", GREEN),
    ("05", "Preview", "Composited visual\nwith disclaimer", TEAL),
    ("06", "Convert", "Enquiry, save,\ncheckout handoff", CORAL),
]
for i, (num, head, body, col) in enumerate(stages):
    x = 0.7 + i * 2.08
    rect(s, x, 2.22, 1.72, 2.42, WHITE, True, LINE)
    rect(s, x, 2.22, 1.72, 0.12, col, True, col)
    text(s, num, x + 0.18, 2.55, 0.42, 0.3, 18, col, True)
    text(s, head, x + 0.18, 3.08, 1.35, 0.36, 13, INK, True)
    text(s, body, x + 0.18, 3.7, 1.33, 0.65, 10, MUTED)
    if i < 5:
        text(s, "→", x + 1.78, 3.18, 0.3, 0.3, 18, MUTED, True, align=PP_ALIGN.CENTER)
text(s, "Product principle", 0.82, 5.35, 1.5, 0.22, 11, TEAL, True)
text(s, "Every recommendation is explainable: it is based on visible context, catalogue metadata and user-selected preferences—not a black-box promise of perfect fit.", 0.82, 5.67, 11.7, 0.52, 16, INK, True)
footer(s, 5)

# 6 value proposition
s = new_slide()
title(s, "05 / Value proposition", "Three stakeholders. One confidence loop.", "The product creates value for shoppers, furniture partners and the platform.")
cards = [
    (0.78, "For shoppers", "Decide with more context", ["See furniture in a room context", "Compare dimensions and alternatives", "Move from uncertainty to enquiry"], TEAL),
    (4.48, "For retailers", "Convert interest into qualified demand", ["Contextual product discovery", "Insight into room-led preferences", "Lower friction before assisted selling"], CORAL),
    (8.18, "For SmartRoomMatch", "Build a compounding data asset", ["Room → product interaction signals", "Reusable recommendation primitives", "Partner-ready commerce layer"], GOLD),
]
for x, head, sub, bullets, col in cards:
    rect(s, x, 2.0, 3.45, 3.95, PALE, True, PALE)
    rect(s, x, 2.0, 3.45, 0.14, col, True, col)
    text(s, head, x + 0.28, 2.42, 2.8, 0.3, 15, INK, True)
    text(s, sub, x + 0.28, 2.9, 2.75, 0.52, 18, col, True)
    bullet_list(s, bullets, x + 0.28, 3.72, 2.75, 1.65, 11, MUTED, 0.18)
text(s, "North-star promise", 0.82, 6.26, 1.6, 0.22, 11, TEAL, True)
text(s, "Help people buy the right furniture for the room they already have.", 2.55, 6.22, 8.2, 0.3, 17, INK, True)
footer(s, 6)

# 7 market
s = new_slide(PALE)
title(s, "06 / Market opportunity", "Start narrow: digitally active furniture shoppers in Pakistan", "Sizing is an investor planning model—not a claim of audited market data. Validate through partner and conversion data in the first 90 days.")
metric(s, "Rs 42bn", "illustrative Pakistan online furniture GMV pool", 0.85, 1.95, 2.8, TEAL)
metric(s, "Rs 8.4bn", "serviceable digitally active segment (20%)", 3.85, 1.95, 3.0, CORAL)
metric(s, "Rs 84m", "3-year obtainable GMV target (1% of SAM)", 7.0, 1.95, 3.2, GOLD)
text(s, "Illustrative sizing logic", 0.86, 3.02, 2.3, 0.25, 13, INK, True)
line(s, 1.25, 4.4, 10.9, 4.4, LINE, 1.5)
points = [
    ("TAM", "Online furniture GMV pool", "Rs 42bn", 1.3, TEAL),
    ("SAM", "Digital-first shoppers + partner inventory", "Rs 8.4bn", 4.4, CORAL),
    ("SOM", "Initial city / category wedge", "Rs 84m", 8.0, GOLD),
]
for label, desc, value, x, col in points:
    rect(s, x, 3.72, 1.05, 1.05, col, True, col)
    text(s, label, x, 4.08, 1.05, 0.25, 14, WHITE, True, align=PP_ALIGN.CENTER)
    text(s, value, x - 0.1, 5.0, 1.25, 0.3, 16, col, True, align=PP_ALIGN.CENTER)
    text(s, desc, x - 0.5, 5.42, 2.0, 0.46, 10, MUTED, align=PP_ALIGN.CENTER)
text(s, "Beachhead segments", 0.86, 6.18, 1.7, 0.22, 11, TEAL, True)
text(s, "Urban renters  •  first-home buyers  •  interior-conscious families  •  independent furniture retailers", 2.48, 6.14, 9.8, 0.3, 13, INK, True)
footer(s, 7)

# 8 competitors
s = new_slide()
title(s, "07 / Competitive positioning", "Own the space between catalogue and room context", "The wedge is not “more furniture listings”; it is higher-confidence discovery.")
text(s, "High room-context intelligence", 0.7, 1.82, 2.0, 0.25, 10, MUTED, True)
text(s, "Low", 1.0, 6.2, 0.4, 0.2, 9, MUTED)
text(s, "High", 11.8, 6.2, 0.4, 0.2, 9, MUTED, align=PP_ALIGN.RIGHT)
line(s, 1.25, 5.95, 12.0, 5.95, LINE, 1)
line(s, 1.25, 2.1, 1.25, 5.95, LINE, 1)
for label, x, y, col in [("Classifieds\n/ marketplaces", 2.2, 5.3, MUTED), ("Furniture\nretailers", 4.3, 4.55, CORAL), ("Inspiration /\nsocial", 6.3, 3.75, GOLD), ("AR visualisers", 8.6, 3.0, TEAL), ("SmartRoomMatch", 10.65, 2.45, GREEN)]:
    rect(s, x, y, 1.0, 0.48, col, True, col)
    text(s, label, x - 0.35, y + 0.6, 1.7, 0.55, 9, INK if col != NAVY else WHITE, True, align=PP_ALIGN.CENTER)
text(s, "Strategic differentiation", 0.7, 1.82, 2.0, 0.25, 10, TEAL, True)
card(s, 7.12, 5.06, 5.45, 1.1, "Why we can win", "A guided workflow that links room context to catalogue metadata, while setting honest expectations around fit.", GREEN, MINT)
footer(s, 8)

# 9 business model
s = new_slide(PALE)
title(s, "08 / Business model", "Monetise intent before scaling inventory risk", "Start with a low-fixed-cost marketplace / lead-generation model; add premium tooling after usage proves value.")
models = [
    ("1", "Partner lead fee", "Commission on qualified enquiry or completed order.", TEAL),
    ("2", "Sponsored placement", "Retailer-paid visibility in relevant room contexts.", CORAL),
    ("3", "Premium fit report", "Optional paid report with room notes and shortlist.", GOLD),
    ("4", "B2B insight layer", "Aggregated demand signals for partner catalogues.", GREEN),
]
for i, (num, head, body, col) in enumerate(models):
    x = 0.78 + (i % 2) * 6.2
    y = 2.0 + (i // 2) * 1.72
    rect(s, x, y, 5.55, 1.25, WHITE, True, LINE)
    rect(s, x + 0.2, y + 0.25, 0.72, 0.72, col, True, col)
    text(s, num, x + 0.2, y + 0.47, 0.72, 0.24, 15, WHITE, True, align=PP_ALIGN.CENTER)
    text(s, head, x + 1.18, y + 0.24, 3.9, 0.25, 14, INK, True)
    text(s, body, x + 1.18, y + 0.59, 4.0, 0.4, 10.5, MUTED)
text(s, "Unit-economics guardrails", 0.82, 5.78, 2.1, 0.22, 11, TEAL, True)
text(s, "Target blended contribution: 25%+  |  Partner CAC payback: < 6 months  |  No inventory ownership at launch", 3.05, 5.74, 9.3, 0.3, 14, INK, True)
footer(s, 9)

# 10 GTM
s = new_slide()
title(s, "09 / Go-to-market", "Earn trust in one city, one room type, one partner cohort at a time", "A proof-led launch is more credible than a broad consumer blitz.")
funnel = [
    ("Acquire", "Short-form room makeovers\ncampus + creator pilots", TEAL),
    ("Activate", "Free room upload\n+ 3-product shortlist", CORAL),
    ("Convert", "Retail partner enquiry\nor assisted checkout", GOLD),
    ("Retain", "Saved rooms, alerts,\nreferral and repeat spaces", GREEN),
]
for i, (head, body, col) in enumerate(funnel):
    x = 0.78 + i * 3.05
    rect(s, x, 2.15, 2.55, 2.25, col, True, col)
    text(s, head.upper(), x + 0.2, 2.55, 2.1, 0.22, 10, WHITE, True)
    text(s, body, x + 0.2, 3.1, 2.1, 0.8, 18, WHITE, True)
    if i < 3:
        text(s, "→", x + 2.67, 3.1, 0.35, 0.3, 20, MUTED, True, align=PP_ALIGN.CENTER)
text(s, "90-day experiments", 0.82, 5.05, 1.8, 0.22, 11, TEAL, True)
experiments = ["2 retailer pilots", "3 creator / campus partnerships", "100 moderated room uploads", "Measure upload → shortlist → enquiry"]
for i, e in enumerate(experiments):
    x = 0.82 + i * 3.02
    rect(s, x, 5.42, 2.65, 0.64, PALE, True, PALE)
    text(s, e, x + 0.13, 5.61, 2.38, 0.24, 10.5, INK, True, align=PP_ALIGN.CENTER)
footer(s, 10)

# 11 operations & technology
s = new_slide(PALE)
title(s, "10 / Operating model & technology", "A modular stack that can ship a trustworthy MVP", "Leverage existing catalogue, open-source computer vision, and human-in-the-loop quality checks.")
add_image(s, DIAGRAMS / "system_architecture_v2.png", 6.85, 1.78, 5.75, 4.12)
text(s, "Operating loop", 0.78, 1.95, 1.7, 0.25, 13, INK, True)
ops = [
    ("Catalog", "Normalize dimensions, categories, media and availability."),
    ("Compute", "Preprocess image; detect objects / segments; infer room context."),
    ("Compose", "Render selected furniture as a visual preview with confidence cues."),
    ("Quality", "Log errors, review low-confidence outputs and improve rules."),
]
for i, (head, body) in enumerate(ops):
    yy = 2.42 + i * 0.78
    rect(s, 0.8, yy, 0.12, 0.46, [TEAL, CORAL, GOLD, GREEN][i], True, [TEAL, CORAL, GOLD, GREEN][i])
    text(s, head, 1.12, yy + 0.02, 1.0, 0.22, 12, INK, True)
    text(s, body, 2.25, yy + 0.02, 3.95, 0.42, 10.5, MUTED)
text(s, "Guardrail", 0.82, 5.84, 0.9, 0.22, 11, CORAL, True)
text(s, "2D input → guidance only. Do not promise exact dimensions, empty-space detection, or full 3D reconstruction from one photo.", 1.82, 5.79, 4.75, 0.52, 12, INK, True)
footer(s, 11)

# 12 roadmap
s = new_slide()
title(s, "11 / Six-month roadmap", "A measurable path from prototype to investable pilot", "Each month has a deliverable, a decision gate, and an evidence target.")
months = [
    ("M1", "Instrument", "Baseline analytics\ncatalogue audit", TEAL),
    ("M2", "Stabilise", "Upload → analysis\nquality gate", CORAL),
    ("M3", "Pilot", "2 retailer partners\nmoderated users", GOLD),
    ("M4", "Convert", "Enquiry flow\npricing tests", GREEN),
    ("M5", "Learn", "Retention +\nrecommendation tuning", TEAL),
    ("M6", "Prove", "Investor dashboard\nscale / pause decision", CORAL),
]
for i, (m, head, body, col) in enumerate(months):
    x = 0.76 + i * 2.07
    rect(s, x, 2.2, 1.75, 2.75, WHITE, True, LINE)
    rect(s, x, 2.2, 1.75, 0.62, col, True, col)
    text(s, m, x, 2.39, 1.75, 0.22, 14, WHITE, True, align=PP_ALIGN.CENTER)
    text(s, head, x + 0.16, 3.1, 1.4, 0.3, 13, INK, True)
    text(s, body, x + 0.16, 3.65, 1.35, 0.62, 10, MUTED)
    if i < 5:
        text(s, "→", x + 1.78, 3.32, 0.28, 0.25, 18, MUTED, True, align=PP_ALIGN.CENTER)
text(s, "Decision gates", 0.82, 5.46, 1.45, 0.22, 11, TEAL, True)
text(s, "M2: quality acceptable  •  M4: demand converts  •  M6: repeatable acquisition economics", 2.45, 5.42, 9.9, 0.3, 14, INK, True)
footer(s, 12)

# 13 team
s = new_slide(PALE)
title(s, "12 / Team & management capability", "Small team, explicit ownership, visible delivery rhythm", "The operating model makes the six-month plan achievable without hiding critical dependencies.")
roles = [
    ("Product / BA", "Customer discovery\nbacklog + scorecard", TEAL),
    ("Full-stack lead", "FastAPI, data,\ncommerce workflows", CORAL),
    ("CV / AI lead", "Detection, segmentation,\npreview confidence", GOLD),
    ("Growth / partnerships", "Retailers, creators,\nactivation experiments", GREEN),
]
for i, (head, body, col) in enumerate(roles):
    x = 0.78 + i * 3.06
    rect(s, x, 2.15, 2.55, 1.85, col, True, col)
    text(s, head, x + 0.2, 2.54, 2.1, 0.32, 14, WHITE, True)
    text(s, body, x + 0.2, 3.16, 2.1, 0.52, 11, WHITE)
text(s, "Management cadence", 0.82, 4.65, 1.8, 0.22, 11, TEAL, True)
cadence = ["Weekly demo", "Bi-weekly risk review", "Monthly KPI / cash review", "Partner feedback loop"]
for i, item in enumerate(cadence):
    x = 0.82 + i * 3.02
    rect(s, x, 5.05, 2.65, 0.7, WHITE, True, LINE)
    text(s, item, x + 0.1, 5.28, 2.45, 0.22, 11, INK, True, align=PP_ALIGN.CENTER)
footer(s, 13)

# 14 risk
s = new_slide()
title(s, "13 / Risk management", "Earn trust by naming what the model cannot guarantee", "The risk plan is designed to protect customers, partners and capital.")
risks = [
    ("Fit accuracy", "2D photo limits exact measurement", "Show confidence + disclaimer; optional manual dimensions", CORAL),
    ("AI cost / latency", "Vision calls can be variable", "Cache, resize, rate-limit and use staged inference", GOLD),
    ("Cold-start supply", "Thin catalogue weakens relevance", "Launch with curated partner inventory", TEAL),
    ("Adoption", "Upload is more effort than browse", "Instant shortlist; creator demos; save room flow", GREEN),
    ("Privacy", "Room images are sensitive", "Consent, retention policy, deletion controls", CORAL),
]
for i, (head, risk, mitigation, col) in enumerate(risks):
    y = 1.95 + i * 0.9
    rect(s, 0.78, y, 1.8, 0.64, col, True, col)
    text(s, head, 0.94, y + 0.19, 1.45, 0.22, 11, WHITE, True, align=PP_ALIGN.CENTER)
    text(s, risk, 2.9, y + 0.12, 3.35, 0.35, 11, INK, True)
    text(s, mitigation, 6.7, y + 0.12, 5.4, 0.35, 11, MUTED)
    line(s, 2.75, y + 0.64, 12.1, y + 0.64, LINE, 0.7)
footer(s, 14)

# 15 financial assumptions
s = new_slide(PALE)
title(s, "14 / Financial model", "Transparent assumptions before optimistic projections", "Planning case for a six-month pilot; replace with observed partner and conversion data at each gate.")
assumptions = [
    ("Revenue", "Partner lead fee / commission; no inventory ownership"),
    ("Average order value", "Rs 65,000 planning case"),
    ("Blended take rate", "8% of converted GMV"),
    ("Paid acquisition", "Rs 1,200 per qualified lead, tested not assumed"),
    ("Fixed operating cost", "Rs 0.55m / month at pilot team scale"),
    ("Funding horizon", "6 months + 20% contingency"),
]
for i, (head, body) in enumerate(assumptions):
    x = 0.82 + (i % 2) * 6.15
    y = 1.95 + (i // 2) * 1.18
    rect(s, x, y, 5.55, 0.84, WHITE, True, LINE)
    text(s, head, x + 0.22, y + 0.16, 1.7, 0.22, 11, TEAL, True)
    text(s, body, x + 2.02, y + 0.16, 3.2, 0.42, 11, INK, True)
text(s, "Interpretation", 0.82, 5.9, 1.1, 0.22, 11, CORAL, True)
text(s, "The goal of seed money is not to fund scale before proof; it is to buy six months of evidence on demand, quality and partner economics.", 2.12, 5.84, 9.9, 0.5, 15, INK, True)
footer(s, 15)

# 16 projections
s = new_slide()
title(s, "15 / Revenue & expense projection", "Base case: invest in learning first, then let conversion carry the model", "Illustrative six-month pilot projection in PKR; the dashboard should show actuals versus plan monthly.")
months_short = ["M1", "M2", "M3", "M4", "M5", "M6"]
rev = [0.00, 0.08, 0.20, 0.40, 0.70, 1.05]
exp = [0.55, 0.58, 0.60, 0.62, 0.65, 0.68]
maxv = 1.2
text(s, "PKR millions", 0.8, 1.9, 1.2, 0.22, 10, MUTED, True)
for i, m in enumerate(months_short):
    x = 1.35 + i * 1.73
    text(s, m, x, 5.98, 0.8, 0.22, 10, MUTED, True, align=PP_ALIGN.CENTER)
    line(s, x + 0.4, 2.2, x + 0.4, 5.65, LINE, 0.7)
    rh = rev[i] / maxv * 3.25
    eh = exp[i] / maxv * 3.25
    rect(s, x + 0.05, 5.65 - rh, 0.48, rh, TEAL, True, TEAL)
    rect(s, x + 0.62, 5.65 - eh, 0.48, eh, CORAL, True, CORAL)
    text(s, f"{rev[i]:.2f}", x, 5.65 - rh - 0.28, 0.58, 0.2, 9, TEAL, True, align=PP_ALIGN.CENTER)
text(s, "Revenue", 11.4, 2.35, 0.9, 0.2, 10, TEAL, True)
rect(s, 10.95, 2.37, 0.25, 0.12, TEAL, True, TEAL)
text(s, "Expense", 11.4, 2.75, 0.9, 0.2, 10, CORAL, True)
rect(s, 10.95, 2.77, 0.25, 0.12, CORAL, True, CORAL)
text(s, "Base case totals", 0.82, 6.42, 1.5, 0.22, 11, TEAL, True)
metric(s, "Rs 2.43m", "pilot revenue", 2.45, 6.27, 1.8, TEAL)
metric(s, "Rs 3.68m", "pilot operating expense", 5.0, 6.27, 2.2, CORAL)
metric(s, "Rs -1.25m", "operating gap before funding", 8.1, 6.27, 2.4, GOLD)
footer(s, 16)

# 17 funding
s = new_slide(PALE)
title(s, "16 / Funding requirement", "Request: Rs 1.50m seed to reach the six-month proof point", "A focused ask tied to deliverables, not a vague runway request.")
rect(s, 0.8, 2.0, 3.4, 3.65, NAVY, True, NAVY)
text(s, "SEED ASK", 1.12, 2.45, 1.6, 0.24, 10, RGBColor(160, 219, 211), True)
text(s, "Rs 1.50m", 1.12, 3.0, 2.8, 0.65, 35, WHITE, True)
text(s, "to validate demand,\nquality and partner economics", 1.12, 4.0, 2.55, 0.75, 16, RGBColor(215, 229, 235), True)
text(s, "Use of funds", 4.85, 2.08, 1.4, 0.25, 13, INK, True)
funds = [
    ("Product & engineering", 0.60, TEAL),
    ("AI / infrastructure", 0.25, CORAL),
    ("Partner pilots & growth", 0.25, GOLD),
    ("Legal, privacy & contingency", 0.20, GREEN),
    ("User research & QA", 0.20, MUTED),
]
for i, (head, value, col) in enumerate(funds):
    y = 2.62 + i * 0.58
    text(s, head, 4.88, y, 2.7, 0.22, 11, INK, True)
    rect(s, 7.9, y + 0.03, value / 0.6 * 3.25, 0.26, col, True, col)
    text(s, f"Rs {value:.2f}m", 11.5, y, 0.8, 0.22, 11, col, True, align=PP_ALIGN.RIGHT)
text(s, "Release condition", 4.88, 5.72, 1.35, 0.22, 11, TEAL, True)
text(s, "Continue after M3 only if pilot users complete the journey and partners confirm qualified demand.", 6.35, 5.68, 5.55, 0.38, 12, INK, True)
footer(s, 17)

# 18 KPIs
s = new_slide()
title(s, "17 / KPI dashboard", "Measure customer confidence, not vanity traffic", "The first dashboard makes the scorecard measurable and the investment decision reversible.")
kpis = [
    ("Activation", "Upload → shortlist", "≥ 45%", TEAL),
    ("Quality", "Preview success rate", "≥ 85%", CORAL),
    ("Intent", "Shortlist → enquiry", "≥ 12%", GOLD),
    ("Supply", "Active partner SKUs", "≥ 500", GREEN),
    ("Efficiency", "Cost / qualified lead", "≤ Rs 1,200", TEAL),
    ("Retention", "Saved room revisit", "≥ 20%", CORAL),
]
for i, (head, label, target, col) in enumerate(kpis):
    x = 0.78 + (i % 3) * 4.13
    y = 2.0 + (i // 3) * 1.82
    rect(s, x, y, 3.5, 1.35, PALE, True, PALE)
    rect(s, x, y, 0.1, 1.35, col, True, col)
    text(s, head, x + 0.28, y + 0.22, 2.5, 0.22, 11, col, True)
    text(s, label, x + 0.28, y + 0.54, 2.65, 0.25, 13, INK, True)
    text(s, target, x + 0.28, y + 0.91, 2.65, 0.25, 15, INK, True)
text(s, "Instrumentation from day one: upload, analysis, recommendation, preview, enquiry, partner response, repeat visit.", 0.82, 5.94, 11.2, 0.42, 14, INK, True)
footer(s, 18)

# 19 close
s = new_slide(NAVY)
title(s, "18 / Investment opportunity", "The next furniture platform is not just a catalogue", "It is a confidence engine for the room people already live in.", dark=True)
text(s, "SmartRoomMatch is investable because the plan is staged:", 0.82, 2.1, 5.8, 0.3, 17, WHITE, True)
close_points = [
    ("Clear pain", "Furniture decisions are visual, expensive and uncertainty-heavy."),
    ("Practical wedge", "Room-aware discovery can ship before full 3D reconstruction."),
    ("Responsible claims", "Fit is guidance; confidence is earned through evidence."),
    ("Defined proof", "Rs 1.50m funds six months of measurable validation."),
]
for i, (head, body) in enumerate(close_points):
    y = 2.72 + i * 0.72
    text(s, "0" + str(i + 1), 0.85, y, 0.4, 0.25, 12, GOLD, True)
    text(s, head, 1.45, y, 1.3, 0.25, 13, RGBColor(160, 219, 211), True)
    text(s, body, 2.95, y, 6.2, 0.29, 12, RGBColor(215, 229, 235))
rect(s, 9.65, 2.05, 2.55, 2.92, TEAL, True, TEAL)
text(s, "THE ASK", 10.02, 2.45, 1.8, 0.22, 10, WHITE, True, align=PP_ALIGN.CENTER)
text(s, "Rs 1.50m", 9.95, 3.05, 1.95, 0.52, 29, WHITE, True, align=PP_ALIGN.CENTER)
text(s, "for the six-month\nproof point", 10.0, 3.86, 1.85, 0.55, 15, WHITE, True, align=PP_ALIGN.CENTER)
text(s, "Let’s make furniture shopping feel as tangible online as it is in the room.", 0.82, 6.1, 8.3, 0.42, 19, GOLD, True)
footer(s, 19, True)

# 20 appendix scorecard map
s = new_slide(PALE)
title(s, "Appendix / Scorecard coverage", "Every scorecard quadrant has a visible answer in this deck", "Prepared against the attached Induction – Business Plan Score Card (60 points; 48 total and 10 per quadrant threshold).")
quad = [
    ("FINANCES", "Slides 14–16", "Assumptions • cash flow • income potential • funding ask • use of seed", GOLD),
    ("MANAGEMENT", "Slides 11–12", "Roles • delivery cadence • HR ownership • six-month achievable plan", GREEN),
    ("OPERATIONS", "Slides 10–13", "Operating model • risks • contingency • logical persuasive sequence", CORAL),
    ("MARKETING", "Slides 2–9", "Product • target market • customer needs • competition • GTM strategy", TEAL),
]
for i, (head, slides, body, col) in enumerate(quad):
    x = 0.82 + (i % 2) * 6.15
    y = 2.0 + (i // 2) * 1.85
    rect(s, x, y, 5.55, 1.35, WHITE, True, LINE)
    rect(s, x, y, 0.1, 1.35, col, True, col)
    text(s, head, x + 0.3, y + 0.22, 2.2, 0.22, 12, col, True)
    text(s, slides, x + 3.85, y + 0.22, 1.25, 0.22, 10, MUTED, True, align=PP_ALIGN.RIGHT)
    text(s, body, x + 0.3, y + 0.63, 4.85, 0.42, 11, INK, True)
text(s, "Investor takeaway", 0.82, 6.0, 1.55, 0.22, 11, TEAL, True)
text(s, "The proposal is ambitious enough to matter, but staged enough to test before scaling.", 2.55, 5.96, 9.1, 0.3, 15, INK, True)
footer(s, 20)

for i, slide in enumerate(prs.slides, 1):
    slide.slide_number = i

prs.save(OUT)
print(OUT)
