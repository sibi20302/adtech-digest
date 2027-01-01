"""Turns a digest into an email.

Mail apps ignore most modern CSS and Gmail cuts off messages over about 102 KB, so
this uses tables, inline styles and bars made of table cells. It loads no images.
"""
import html as html_lib
import math
from datetime import datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))
GMAIL_LIMIT = 100_000
FONT = "font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;"
INK, BODY, MUTED, LINE, PAPER, PAGE, NAVY = "#14213d", "#3b4557", "#667085", "#e4e7ec", "#ffffff", "#eef1f5", "#14213d"

TOPIC_COLORS = {
    "CTV": "#6d28d9", "Apps": "#0e7490", "Web": "#1d4ed8", "Supply Chain": "#9a4a06", "Retail Media": "#b91c1c",
    "Publisher": "#047857", "Demand": "#be185d", "Data Platforms": "#4338ca", "Curation": "#8a5a00",
    "ML Initiatives in Adtech": "#0f766e", "Market Research": "#1e40af",
}
TOPIC_NAMES = {"Market Research": "Product launch", "ML Initiatives in Adtech": "Machine learning"}


def esc(value) -> str:
    """Model output goes into HTML, so escape it."""
    return html_lib.escape(str(value if value is not None else ""), quote=True)


def color_of(a: dict) -> str:
    return TOPIC_COLORS.get(a["topic"], "#374151")


def topic_name(a: dict) -> str:
    return TOPIC_NAMES.get(a["topic"], a["topic"])


def when(text: str) -> str:
    """'2027-01-01 18:20' becomes '1 Jan, 18:20'. Anything else is shown as it is."""
    try:
        t = datetime.strptime(text, "%Y-%m-%d %H:%M")
    except (TypeError, ValueError):
        return "" if text == "unknown" else str(text or "")
    return f"{t.day} {t:%b, %H:%M}"


def paragraphs(a: dict) -> list:
    return [p.strip() for p in str(a["summary"]).split("\n\n") if p.strip()]


def reading_minutes(digest: dict) -> int:
    words = sum(len(f"{a['summary']} {a['why_it_matters']} {a.get('context', '')}".split()) for a in digest["articles"])
    return max(1, math.ceil(words / 220))


def table(inner: str, style: str = "", attrs: str = "") -> str:
    return (f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" {attrs} '
            f'style="border-collapse:separate;{style}">{inner}</table>')


def label(text: str, color: str = MUTED, margin: str = "0 0 8px") -> str:
    return f'<p style="margin:{margin};font-size:12px;font-weight:700;color:{color};">{esc(text)}</p>'


def bar_rows(rows: list, color: str) -> str:
    """rows = [(label, number, text shown)]. The longest bar fills its track; all start at zero."""
    top = max(v for _, v, _ in rows) or 1
    out = []
    for name, value, shown in rows:
        pct = max(1, round(100 * value / top))
        rest = f'<td width="{100 - pct}%" style="font-size:0;line-height:0;">&nbsp;</td>' if pct < 100 else ""
        bar = table(f'<tr><td width="{pct}%" bgcolor="{color}" style="background:{color};height:12px;border-radius:0 3px 3px 0;'
                    f'font-size:0;line-height:0;">&nbsp;</td>{rest}</tr>')
        out.append(f'<tr><td width="34%" style="padding:5px 10px 5px 0;font-size:13px;line-height:1.3;color:{BODY};">{esc(name)}</td>'
                   f'<td style="padding:5px 0;">{bar}</td>'
                   f'<td width="16%" align="right" style="padding:5px 0 5px 10px;font-size:13px;font-weight:700;color:{INK};white-space:nowrap;">{esc(shown)}</td></tr>')
    return table("".join(out))


def stat_tiles(stats: list, color: str) -> str:
    if not stats:
        return ""
    width = 100 // len(stats)
    cells = "".join(
        f'<td width="{width}%" valign="top" style="padding:14px 12px 14px 14px;{"border-left:1px solid " + LINE + ";" if i else ""}">'
        f'<p style="margin:0 0 4px;font-size:21px;line-height:1.15;font-weight:700;color:{color};">{esc(s["value"])}</p>'
        f'<p style="margin:0;font-size:12px;line-height:1.4;color:{BODY};">{esc(s["label"])}</p></td>'
        for i, s in enumerate(stats))
    return table(f"<tr>{cells}</tr>", f"background:#f7f9fb;border:1px solid {LINE};border-radius:8px;margin:0 0 18px;")


def chart(a: dict) -> str:
    c = a.get("chart")
    if not c:
        return ""
    unit = str(c.get("unit") or "")
    rows = []
    for b in c["bars"]:
        number = f"{b['value']:,g}" if isinstance(b["value"], int) or b["value"] < 1e6 else f"{b['value']:,.0f}"
        shown = f"{unit}{number}" if unit in ("$", "€", "£", "₹") else f"{number}%" if unit == "%" else number
        rows.append((b["label"], b["value"], shown))
    title = str(c.get("title") or "By the numbers")
    if unit and unit not in ("$", "€", "£", "₹", "%"):
        title += f" ({unit})"
    return f'<div style="margin:0 0 18px;">{label(title, INK)}{bar_rows(rows, color_of(a))}</div>'


def source_links(a: dict) -> str:
    links = ", ".join(f'<a href="{esc(s["url"])}" style="color:{color_of(a)};text-decoration:underline;">{esc(s["name"])}</a>'
                      for s in a["sources"])
    return f'<p style="margin:0;font-size:13px;line-height:1.6;color:{MUTED};">Sources: {links}</p>'


def story(i: int, a: dict) -> str:
    color = color_of(a)
    body = "".join(f'<p style="margin:0 0 14px;font-size:15px;line-height:1.65;color:{BODY};">{esc(p)}</p>' for p in paragraphs(a))
    context = (f'{label("Background", INK, "4px 0 6px")}<p style="margin:0 0 16px;font-size:15px;line-height:1.65;color:{BODY};">{esc(a["context"])}</p>'
               if a.get("context") else "")
    points = "".join(f'<li style="margin:0 0 6px;font-size:14px;line-height:1.55;color:{BODY};">{esc(t)}</li>' for t in a["key_takeaways"])
    watch = (f'<p style="margin:10px 0 0;font-size:14px;line-height:1.6;color:{BODY};"><strong style="color:{INK};">Watch next:</strong> {esc(a["watch_next"])}</p>'
             if a.get("watch_next") else "")
    return table(f"""<tr><td height="4" bgcolor="{color}" style="background:{color};height:4px;font-size:0;line-height:0;border-radius:10px 10px 0 0;">&nbsp;</td></tr>
<tr><td class="pad" style="padding:22px 26px 24px;">
<p style="margin:0 0 8px;font-size:13px;color:{MUTED};"><strong style="color:{color};">{esc(topic_name(a))}</strong> &middot; {esc(a["source"])}{" &middot; " + esc(when(a["published"])) if when(a["published"]) else ""}</p>
<h2 style="margin:0 0 10px;font-size:21px;line-height:1.3;color:{INK};"><a name="s{i}"></a>{i}. {esc(a["title"])}</h2>
<p style="margin:0 0 18px;font-size:16px;line-height:1.5;color:{INK};">{esc(a["in_short"])}</p>
{stat_tiles(a.get("stats") or [], color)}{body}{chart(a)}{context}
{label("Takeaways", INK, "4px 0 8px")}<ul style="margin:0 0 18px;padding-left:20px;">{points}</ul>
{table(f'<tr><td style="padding:14px 16px;background:#f7f9fb;border-radius:8px;"><p style="margin:0;font-size:14px;line-height:1.6;color:{BODY};"><strong style="color:{INK};">Why it matters:</strong> {esc(a["why_it_matters"])}</p>{watch}</td></tr>', "margin:0 0 16px;")}
{source_links(a)}
</td></tr>""", f"background:{PAPER};border:1px solid {LINE};border-radius:10px;margin:0 0 20px;", f'bgcolor="{PAPER}"')


def glance(digest: dict) -> str:
    rows = "".join(f'<tr><td width="26" valign="top" style="padding:9px 0;font-size:15px;font-weight:700;color:{color_of(a)};">{i}</td>'
                   f'<td style="padding:9px 0;font-size:14px;line-height:1.5;color:{BODY};{"border-top:1px solid " + LINE + ";" if i > 1 else ""}">'
                   f'<strong style="color:{INK};">{esc(a["title"])}</strong><br>{esc(a["in_short"])}</td></tr>'
                   for i, a in enumerate(digest["articles"], 1))
    return label("Today in two minutes", INK, "0 0 6px") + table(rows)


def mentions(digest: dict) -> str:
    rows = digest.get("mentions") or []
    if len(rows) < 3:
        return ""
    title = f"Who's in the news: stories naming each company, out of {digest['scanned']}"
    return (f'<div style="margin:22px 0 0;padding:20px 0 0;border-top:1px solid {LINE};">{label(title, INK)}'
            f'{bar_rows([(n, c, str(c)) for n, c in rows], "#1d4ed8")}</div>')


def render_html(digest: dict, now: datetime | None = None) -> str:
    now = now or datetime.now(IST)
    arts = digest["articles"]
    n_sources = len({s["url"] for a in arts for s in a["sources"]})
    line = f"{len(arts)} stories &middot; {n_sources} sources &middot; {reading_minutes(digest)} min read"
    # Hidden text that the inbox shows after the subject
    preview = " | ".join(a["in_short"] for a in arts[:2])[:150]
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="light"><meta name="supported-color-schemes" content="light"><title>Ad Tech Daily</title>
<style>@media (max-width:480px){{.pad{{padding-left:18px!important;padding-right:18px!important}}.out{{padding:12px 8px!important}}}}</style></head>
<body style="margin:0;padding:0;background:{PAGE};{FONT}">
<div style="display:none;max-height:0;overflow:hidden;">{esc(preview)}</div>
{table(f'''<tr><td class="out" align="center" style="padding:24px 12px;">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="max-width:660px;text-align:left;{FONT}"><tr><td>
{table(f"""<tr><td class="pad" bgcolor="{NAVY}" style="background:{NAVY};padding:26px 26px 24px;border-radius:10px 10px 0 0;">
<p style="margin:0 0 12px;font-size:14px;color:#c7d0e0;"><strong style="color:#ffffff;">Ad Tech Daily</strong> &middot; {now.strftime("%A, %d %B %Y")}</p>
<h1 style="margin:0 0 12px;font-size:26px;line-height:1.25;color:#ffffff;">{esc(digest["digest_headline"])}</h1>
<p style="margin:0;font-size:13px;color:#c7d0e0;">{line}</p></td></tr>
<tr><td class="pad" bgcolor="{PAPER}" style="background:{PAPER};padding:20px 26px 24px;border-radius:0 0 10px 10px;">{glance(digest)}{mentions(digest)}</td></tr>""", "margin:0 0 20px;")}
{"".join(story(i, a) for i, a in enumerate(arts, 1))}
<p style="margin:4px 12px 0;font-size:12px;line-height:1.6;color:{MUTED};text-align:center;">Written by AI from the linked sources. Highlighted figures and charts are matched to the exact words of a source. The analysis is not, so check before you quote it.</p>
</td></tr></table></td></tr>''', f"background:{PAGE};", f'bgcolor="{PAGE}"')}
</body></html>"""


def render_plaintext(digest: dict, now: datetime | None = None) -> str:
    now = now or datetime.now(IST)
    lines = [f"AD TECH DAILY, {now.strftime('%d %b %Y')}", digest["digest_headline"], ""]
    for i, a in enumerate(digest["articles"], 1):
        lines += [f"{i}. [{topic_name(a)}] {a['title']}", a["in_short"], ""]
        lines += [f"  {s['value']}: {s['label']}" for s in a.get("stats") or []]
        if a.get("chart"):
            lines += [f"  {b['label']}: {b['value']:g} {a['chart'].get('unit') or ''}".rstrip() for b in a["chart"]["bars"]]
        lines += ["", a["summary"], ""]
        if a.get("context"):
            lines += [f"Background: {a['context']}", ""]
        lines += [f"  * {t}" for t in a["key_takeaways"]]
        lines += [f"Why it matters: {a['why_it_matters']}"]
        if a.get("watch_next"):
            lines += [f"Watch next: {a['watch_next']}"]
        lines += [f"Source: {s['name']} {s['url']}" for s in a["sources"]] + [""]
    return "\n".join(lines)
