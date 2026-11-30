"""Build an editable PowerPoint version of the deck.

Run from the project root:
    uv run --with python-pptx python presentation/build_pptx.py

Layout is designed on a 1920x1080 px grid (the web deck's canvas) and
converted to slide units; 1 px = 0.5 pt. Speaker notes are taken from the
<aside> of each slide file in presentation/project/slides/.
"""

from __future__ import annotations

import html
import re
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.oxml.ns import qn
from pptx.util import Emu, Pt

HERE = Path(__file__).resolve().parent
SLIDES_DIR = HERE / "project" / "slides"
OUT = HERE / "Etihad Rail - One-Page Passenger Booking (Concept).pptx"

PX = 6350  # EMU per px on a 1920-wide, 13.333 in slide
FONT = "Arial"

INK, PAPER, MIST, CARD = "1E1C1A", "F6F2EA", "ECE5D8", "FFFDF8"
ACCENT, TINT, BODY, SOFT = "A6192E", "F3DCDF", "57514A", "CFC6B8"
LINE, ON_ACCENT, SKY, RULE_DARK = "DDD3C2", "FFF7F2", "F08A97", "3A3532"
FOOTER = "Concept prototype · Not affiliated with Etihad Rail"


def rgb(hex_: str) -> RGBColor:
    return RGBColor.from_string(hex_)


def px(v: float) -> Emu:
    return Emu(int(v * PX))


# ---------- drawing helpers ----------

def background(slide, color: str) -> None:
    fill = slide.background.fill
    fill.solid()
    fill.fore_color.rgb = rgb(color)


def box(slide, x, y, w, h, fill=None, line=None, shape=MSO_SHAPE.RECTANGLE, radius=None):
    s = slide.shapes.add_shape(shape, px(x), px(y), px(w), px(h))
    if fill:
        s.fill.solid()
        s.fill.fore_color.rgb = rgb(fill)
    else:
        s.fill.background()
    if line:
        s.line.color.rgb = rgb(line)
        s.line.width = Pt(0.75)
    else:
        s.line.fill.background()
    if radius is not None and shape == MSO_SHAPE.ROUNDED_RECTANGLE:
        s.adjustments[0] = radius
    s.shadow.inherit = False
    s.text_frame.text = ""
    return s


def text(slide, x, y, w, h, content, size=30, color=BODY, bold=False, align=PP_ALIGN.LEFT,
         anchor=MSO_ANCHOR.TOP, spacing=None, line_spacing=1.15):
    """content: a string, or a list of paragraphs (str or list of (text, overrides) runs)."""
    tb = slide.shapes.add_textbox(px(x), px(y), px(w), px(h))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    for side in ("margin_left", "margin_right", "margin_top", "margin_bottom"):
        setattr(tf, side, 0)
    paras = content if isinstance(content, list) else [content]
    for i, para in enumerate(paras):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        p.line_spacing = line_spacing
        runs = para if isinstance(para, list) else [(para, {})]
        for run_text, over in runs:
            r = p.add_run()
            r.text = run_text
            f = r.font
            f.name = FONT
            f.size = Pt(over.get("size", size) / 2)
            f.bold = over.get("bold", bold)
            f.color.rgb = rgb(over.get("color", color))
            if spacing:
                r._r.get_or_add_rPr().set("spc", str(spacing))
    return tb


def eyebrow(slide, label, color=ACCENT, y=128):
    text(slide, 128, y, 1664, 40, label.upper(), size=24, color=color, bold=True, spacing=300)


def title(slide, words, color=INK, y=172):
    text(slide, 128, y, 1664, 90, words, size=64, color=color, bold=True)


def footer(slide, n, color=BODY):
    text(slide, 128, 990, 1200, 34, FOOTER, size=24, color=color)
    text(slide, 1592, 990, 200, 34, str(n), size=24, color=color, align=PP_ALIGN.RIGHT)


def card(slide, x, y, w, h, fill=CARD, line=LINE):
    return box(slide, x, y, w, h, fill=fill, line=line, shape=MSO_SHAPE.ROUNDED_RECTANGLE, radius=0.06)


def dot(slide, x, y, label, size=56):
    s = box(slide, x, y, size, size, fill=ACCENT, shape=MSO_SHAPE.OVAL)
    tf = s.text_frame
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    r = p.add_run()
    r.text = label
    r.font.name, r.font.size, r.font.bold = FONT, Pt(15), True
    r.font.color.rgb = rgb(PAPER)


def arrow(slide, x1, y1, x2, y2, color=ACCENT, width=2.25):
    c = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, px(x1), px(y1), px(x2), px(y2))
    c.line.color.rgb = rgb(color)
    c.line.width = Pt(width)
    tail = c.line._get_or_add_ln().makeelement(qn("a:tailEnd"), {"type": "triangle"})
    c.line._get_or_add_ln().append(tail)


def table(slide, x, y, w, rows, widths, size=30, head_fill=MIST, body_fill=None, bold_first_col=False):
    shape = slide.shapes.add_table(len(rows), len(rows[0]), px(x), px(y), px(w), px(60 * len(rows)))
    tbl = shape.table
    tbl.first_row = True
    tbl.horz_banding = False
    for i, frac in enumerate(widths):
        tbl.columns[i].width = px(w * frac)
    for r, row in enumerate(rows):
        for c, value in enumerate(row):
            cell = tbl.cell(r, c)
            cell.fill.solid()
            cell.fill.fore_color.rgb = rgb(head_fill if r == 0 else (body_fill or CARD))
            cell.margin_left = cell.margin_right = px(16)
            cell.margin_top = cell.margin_bottom = px(12)
            cell.text = ""
            p = cell.text_frame.paragraphs[0]
            run = p.add_run()
            run.text = value
            run.font.name, run.font.size = FONT, Pt(size / 2)
            run.font.bold = r == 0 or (bold_first_col and c == 0)
            run.font.color.rgb = rgb(ACCENT if (c == 0 and not bold_first_col and r > 0) else INK)
    return tbl


# ---------- speaker notes from the web deck ----------

def notes_for(slide_id: str) -> str:
    raw = (SLIDES_DIR / f"{slide_id}.html").read_text(encoding="utf-8")
    m = re.search(r"<aside>(.*?)</aside>", raw, re.S)
    return html.unescape(m.group(1)).strip() if m else ""


# ---------- slides ----------

def s_cover(s):
    background(s, INK)
    box(s, 128, 330, 120, 8, fill=ACCENT)
    eyebrow(s, "Etihad Rail · Solution proposal", color=SKY, y=380)
    text(s, 128, 430, 1664, 140, "One-page passenger booking", size=112, color=PAPER, bold=True)
    text(s, 128, 600, 1240, 120,
         "Search, seats by class and an instant confirmation in one simple flow, "
         "for the UAE’s national railway network.", size=40, color=SOFT, line_spacing=1.3)
    text(s, 128, 950, 520, 34, "Prepared by Hasain Sab", size=24, color=SOFT)
    text(s, 700, 950, 520, 34, "30 November 2026", size=24, color=SOFT, align=PP_ALIGN.CENTER)
    text(s, 1092, 950, 700, 34, FOOTER, size=24, color=SOFT, align=PP_ALIGN.RIGHT)


def s_agenda(s):
    background(s, PAPER)
    eyebrow(s, "Agenda · 25 minutes")
    title(s, "What I’ll cover today")
    rows = [("01", "Context and assumptions", "2 min"), ("02", "The solution", "3 min"),
            ("03", "How it works", "6 min"), ("04", "Live demo", "5 min"),
            ("05", "Quality and design decisions", "3 min"), ("06", "Path to production and Q&A", "4 min")]
    y = 310
    for num, item, mins in rows:
        box(s, 128, y, 1664, 1.5, fill=LINE)
        text(s, 128, y + 24, 110, 44, num, size=30, color=ACCENT, bold=True)
        text(s, 248, y + 24, 1300, 44, item, size=30, color=INK, bold=True)
        text(s, 1592, y + 28, 200, 40, mins, size=24, color=BODY, align=PP_ALIGN.RIGHT)
        y += 92
    box(s, 128, y, 1664, 1.5, fill=LINE)


def three_cards(s, items, y=310, h=380):
    w = (1664 - 64) / 3
    for i, (head, desc) in enumerate(items):
        x = 128 + i * (w + 32)
        card(s, x, y, w, h)
        box(s, x + 40, y + 40, 56, 6, fill=ACCENT)
        text(s, x + 40, y + 72, w - 80, 80, head, size=30, color=INK, bold=True)
        text(s, x + 40, y + 160, w - 80, h - 190, desc, size=24, color=BODY, line_spacing=1.3)


def s_context(s):
    background(s, MIST)
    eyebrow(s, "01 · Context and assumptions")
    title(s, "A national network needs simple booking")
    three_cards(s, [
        ("A network across the UAE", "Passenger rail is reported to link 11 cities, from Ghuwaifat in the west to Fujairah on the east coast."),
        ("Travellers on the move", "Commuters and visitors book on their phones, in English or Arabic, and expect it to take a minute."),
        ("No room for errors", "On busy routes like Abu Dhabi–Dubai, many people book the same train at once. A seat must never be sold twice."),
    ])
    text(s, 128, 740, 1500, 50, "Assumption: stations, timetables and fares in this prototype are illustrative mock data.", size=30, color=BODY)


def s_solution(s):
    background(s, PAPER)
    eyebrow(s, "02 · The solution")
    title(s, "One page, five simple steps")
    steps = [("Search", "Route and travel date"), ("Choose", "Times, fares and seats left"),
             ("Seats", "Seat map by coach and class"), ("Passengers", "Names, ages and email"),
             ("Confirm", "Instant PNR, total in AED")]
    w = (1664 - 4 * 24) / 5
    for i, (head, desc) in enumerate(steps):
        x = 128 + i * (w + 24)
        card(s, x, 310, w, 270)
        text(s, x + 32, 340, w - 64, 70, str(i + 1), size=64, color=ACCENT, bold=True)
        text(s, x + 32, 430, w - 64, 44, head, size=30, color=INK, bold=True)
        text(s, x + 32, 480, w - 64, 80, desc, size=24, color=BODY)
    text(s, 128, 650, 1400, 100,
         "Everything stays on one screen. A live trip summary shows each seat’s class and price, "
         "and any problem is fixed in place, never on a new page.", size=30, color=BODY, line_spacing=1.3)


def s_features(s):
    background(s, MIST)
    eyebrow(s, "02 · The solution")
    title(s, "Everything a traveller needs, nothing extra")
    items = [("Search", "10 UAE stations, named in English and Arabic"),
             ("Compare trains", "Times, duration, fares from AED and seats left"),
             ("Seats by class", "First, Business or Economy, up to six seats"),
             ("Instant confirmation", "A PNR the moment seats are secured"),
             ("Manage booking", "Look up or cancel with PNR and email"),
             ("Any device", "Works on phone and desktop, in light or dark mode")]
    w, h = (1664 - 64) / 3, 250
    for i, (head, desc) in enumerate(items):
        x, y = 128 + (i % 3) * (w + 32), 310 + (i // 3) * (h + 32)
        card(s, x, y, w, h)
        box(s, x + 40, y + 40, 56, 6, fill=ACCENT)
        text(s, x + 40, y + 70, w - 80, 44, head, size=30, color=INK, bold=True)
        text(s, x + 40, y + 125, w - 80, 100, desc, size=24, color=BODY, line_spacing=1.3)


def s_architecture(s):
    background(s, PAPER)
    eyebrow(s, "03 · How it works")
    title(s, "A simple, proven three-tier design")
    tiers = [("Frontend", "React page", ["Search, seats and checkout", "Runs in any modern browser", "Fast build with Vite"]),
             ("Backend", "FastAPI service", ["Checks every request", "Applies the booking rules", "Self-documenting API"]),
             ("Data", "SQLite database", ["Stations, trains, bookings", "One booking per seat, enforced", "PostgreSQL-ready for scale"])]
    w, gap, y, h = 490, 97, 310, 330
    for i, (label, head, bullets) in enumerate(tiers):
        x = 128 + i * (w + gap)
        card(s, x, y, w, h)
        text(s, x + 40, y + 40, w - 80, 36, label.upper(), size=24, color=ACCENT, bold=True, spacing=300)
        text(s, x + 40, y + 86, w - 80, 56, head, size=40, color=INK, bold=True)
        text(s, x + 40, y + 160, w - 80, 150, [f"•  {b}" for b in bullets], size=24, color=BODY, line_spacing=1.35)
        if i < 2:
            arrow(s, x + w + 12, y + h / 2, x + w + gap - 12, y + h / 2)
    text(s, 128, 700, 1664, 40, "Python 3 · FastAPI · Pydantic · SQLite   |   React 18 · Vite · plain CSS", size=24, color=BODY)


def s_safety(s):
    background(s, MIST)
    eyebrow(s, "03 · How it works")
    title(s, "No seat is ever sold twice")
    layers = [("Locked check", "Each booking holds the database while it checks and saves its seats, so two bookings can’t overlap."),
              ("Database rule", "The database itself refuses a second active booking for the same seat, train and day."),
              ("Clear message", "If someone gets there first, the traveller sees which seat was lost and picks another, on the same page.")]
    y = 310
    for i, (head, desc) in enumerate(layers):
        dot(s, 128, y, str(i + 1))
        text(s, 212, y + 6, 840, 44, head, size=30, color=INK, bold=True)
        text(s, 212, y + 52, 840, 80, desc, size=24, color=BODY, line_spacing=1.3)
        y += 150
    x0, y0 = 1152, 310
    card(s, x0, y0, 640, 470, fill=INK, line=None)
    text(s, x0 + 48, y0 + 48, 544, 36, "AUTOMATED STRESS TEST", size=24, color=SKY, bold=True, spacing=300)
    text(s, x0 + 48, y0 + 100, 220, 120, "20", size=112, color=PAPER, bold=True, line_spacing=1.0)
    text(s, x0 + 48, y0 + 225, 230, 110, "customers try to book one seat at the same instant", size=24, color=SOFT)
    arrow(s, x0 + 290, y0 + 160, x0 + 350, y0 + 160, color=SKY)
    text(s, x0 + 380, y0 + 100, 200, 120, "1", size=112, color=PAPER, bold=True, line_spacing=1.0)
    text(s, x0 + 380, y0 + 225, 210, 60, "booking confirmed", size=24, color=SOFT)
    box(s, x0 + 48, y0 + 340, 544, 1.5, fill=RULE_DARK)
    text(s, x0 + 48, y0 + 360, 544, 50, "The other 19 are told the seat is taken and choose again.", size=24, color=SOFT)


def s_api(s):
    background(s, PAPER)
    eyebrow(s, "03 · How it works")
    title(s, "Six clear API endpoints")
    table(s, 128, 300, 1664, [
        ["Method", "Endpoint", "Purpose"],
        ["GET", "/api/stations", "List stations (English and Arabic)"],
        ["GET", "/api/trains/search", "Find trains by route and date"],
        ["GET", "/api/trains/{id}/seats", "Seat map with class prices"],
        ["POST", "/api/bookings", "Book seats and get a PNR"],
        ["GET", "/api/bookings/{pnr}", "Look up a booking"],
        ["POST", "/api/bookings/{pnr}/cancel", "Cancel and release seats"],
    ], [0.12, 0.46, 0.42], size=30)
    text(s, 128, 800, 1400, 90, "Interactive documentation is generated automatically, so the team can explore and try every endpoint in a browser.",
         size=30, color=BODY, line_spacing=1.3)


def s_demo(s):
    background(s, ACCENT)
    eyebrow(s, "04 · Live demo · 5 minutes", color=ON_ACCENT)
    text(s, 128, 180, 1664, 140, "Let’s book a seat.", size=112, color=PAPER, bold=True)
    steps = ["Search Abu Dhabi to Dubai for tomorrow",
             "Choose the 06:30 Intercity: one Business seat and one Economy seat",
             "Enter passenger details, confirm and receive a PNR",
             "Try to book a taken seat and see the conflict handled",
             "Look up the booking and cancel it to release the seats"]
    text(s, 128, 380, 1664, 480, [f"{i + 1}.  {t}" for i, t in enumerate(steps)], size=30, color=ON_ACCENT, line_spacing=1.7)


def s_quality(s):
    background(s, PAPER)
    eyebrow(s, "05 · Quality and design decisions")
    title(s, "Tested and checked before you see it")
    stats = [("7", "Automated tests", "Booking, lookup, cancellation, input checks, class pricing, Arabic names and simultaneous bookings for one seat."),
             ("6", "Server-side rules", "Valid email, real seats, one to six passengers, no duplicate seats, no past dates, 120-day window."),
             ("2", "Screen sizes checked", "The full booking flow was walked through in a desktop browser and at phone width, in light and dark mode.")]
    w, h = (1664 - 64) / 3, 400
    for i, (num, head, desc) in enumerate(stats):
        x = 128 + i * (w + 32)
        card(s, x, 310, w, h)
        text(s, x + 40, 340, w - 80, 120, num, size=112, color=ACCENT, bold=True, line_spacing=1.0)
        text(s, x + 40, 470, w - 80, 44, head, size=30, color=INK, bold=True)
        text(s, x + 40, 525, w - 80, 170, desc, size=24, color=BODY, line_spacing=1.3)


def s_tradeoffs(s):
    background(s, MIST)
    eyebrow(s, "05 · Quality and design decisions")
    title(s, "Design decisions and trade-offs")
    table(s, 128, 300, 1664, [
        ["Decision", "Why", "What changes at scale"],
        ["SQLite, locked writes, unique seat index", "Zero setup; the database itself enforces one booking per seat", "PostgreSQL with row locks, keeping the same unique index"],
        ["Class set by coach, price stored per seat", "Simple rule; past bookings keep the price paid", "A fares table for promotions and dynamic pricing"],
        ["PNR and email, no accounts", "Fastest usable flow; a PNR alone can’t open a booking", "UAE Pass sign-in and a “My trips” page"],
        ["No seat hold at checkout", "Simpler model; clashes get a clear message", "A short seat hold, such as 10 minutes, with expiry"],
        ["One page, progressive steps", "Fewer drop-offs; the summary is always visible", "Careful design as add-ons are introduced"],
    ], [0.30, 0.35, 0.35], size=24, head_fill=CARD, body_fill=PAPER, bold_first_col=True)


def s_roadmap(s):
    background(s, PAPER)
    eyebrow(s, "06 · Path to production")
    title(s, "How I’d take it to production")
    phases = [("Phase 1", "Prototype", "Complete", ["One-page booking app", "Classes, AED and Arabic names", "Tests and API docs"]),
              ("Phase 2", "Pilot", "Next", ["Online payments", "E-tickets by email and SMS", "Full Arabic interface"]),
              ("Phase 3", "Scale", "Then", ["PostgreSQL database", "Seat hold at checkout", "Monitoring and alerts"]),
              ("Phase 4", "Launch", "Later", ["UAE Pass sign-in", "Security and load testing", "Go-live and support"])]
    w, h = (1664 - 72) / 4, 380
    for i, (label, head, status, bullets) in enumerate(phases):
        x = 128 + i * (w + 24)
        card(s, x, 310, w, h)
        box(s, x, 310, w, 8, fill=ACCENT if i == 0 else LINE)
        text(s, x + 32, 350, w - 64, 36, label.upper(), size=24, color=ACCENT, bold=True, spacing=300)
        text(s, x + 32, 392, w - 64, 44, head, size=30, color=INK, bold=True)
        pill = box(s, x + 32, 446, 150, 40, fill=ACCENT if i == 0 else MIST, shape=MSO_SHAPE.ROUNDED_RECTANGLE, radius=0.5)
        ptf = pill.text_frame
        ptf.margin_top = ptf.margin_bottom = 0
        ptf.vertical_anchor = MSO_ANCHOR.MIDDLE
        pr = ptf.paragraphs[0]
        pr.alignment = PP_ALIGN.CENTER
        run = pr.add_run()
        run.text = status
        run.font.name, run.font.size, run.font.bold = FONT, Pt(12), True
        run.font.color.rgb = rgb(PAPER if i == 0 else INK)
        text(s, x + 32, 510, w - 64, 170, [f"•  {b}" for b in bullets], size=24, color=BODY, line_spacing=1.35)


def s_close(s):
    background(s, INK)
    eyebrow(s, "Summary", color=SKY)
    title(s, "Three things to take away", color=PAPER)
    items = ["One page from search to a confirmed seat, in any class",
             "No seat is ever sold twice, and the tests prove it",
             "Ready to grow: payments, Arabic interface, UAE Pass"]
    y = 310
    for i, item in enumerate(items):
        dot(s, 128, y, str(i + 1))
        text(s, 212, y + 6, 1500, 50, item, size=30, color=PAPER)
        y += 90
    box(s, 128, 640, 1664, 1.5, fill=RULE_DARK)
    text(s, 128, 690, 900, 60, "Thank you. Questions?", size=40, color=PAPER, bold=True)
    text(s, 1092, 700, 700, 40, "Hasain Sab", size=24, color=SOFT, align=PP_ALIGN.RIGHT)


SLIDES = [
    ("cover", s_cover, None), ("agenda", s_agenda, BODY), ("challenge", s_context, BODY),
    ("solution", s_solution, BODY), ("features", s_features, BODY), ("architecture", s_architecture, BODY),
    ("safety", s_safety, BODY), ("api", s_api, BODY), ("demo", s_demo, ON_ACCENT),
    ("quality", s_quality, BODY), ("scope", s_tradeoffs, BODY), ("roadmap", s_roadmap, BODY),
    ("close", s_close, SOFT),
]


def register_notes_master(prs) -> None:
    """List the notes master in presentation.xml.

    python-pptx creates the notes master and links it, but doesn't add the
    <p:notesMasterIdLst> entry. PowerPoint tolerates that; Keynote rejects the
    whole file as invalid.
    """
    pres = prs.part._element
    if pres.find(qn("p:notesMasterIdLst")) is not None:
        return
    r_id = prs.part.relate_to(prs.notes_master.part, RT.NOTES_MASTER)
    lst = pres.makeelement(qn("p:notesMasterIdLst"), {})
    lst.append(lst.makeelement(qn("p:notesMasterId"), {qn("r:id"): r_id}))
    pres.find(qn("p:sldMasterIdLst")).addnext(lst)


def main() -> None:
    prs = Presentation()
    prs.slide_width, prs.slide_height = px(1920), px(1080)
    prs.core_properties.title = "Etihad Rail: One-Page Passenger Booking (Concept)"
    prs.core_properties.subject = FOOTER
    blank = prs.slide_layouts[6]
    for n, (slide_id, build, footer_color) in enumerate(SLIDES, start=1):
        slide = prs.slides.add_slide(blank)
        build(slide)
        if footer_color:
            footer(slide, n, footer_color)
        slide.notes_slide.notes_text_frame.text = notes_for(slide_id)
    register_notes_master(prs)
    prs.save(OUT)
    print(f"Saved {OUT} ({len(prs.slides)} slides)")


if __name__ == "__main__":
    main()
