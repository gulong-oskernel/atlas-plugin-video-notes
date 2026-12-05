"""Render <work>/doc.md to a standalone local HTML page (images stay as files next to it).

    python render.py <doc.md> [<out.html>]          default: same name, .html

Handles what the scenario templates use: # / ## / ### headings, > quotes, - bullets, 1. numbered items,
**bold**, `code`, paragraphs and 【图：path】 placeholders (rendered as <img>). Light and dark mode.
"""
import html
import os
import re
import sys

CSS = """:root{--bg:#fff;--fg:#1f2328;--mut:#59636e;--line:#d1d9e0;--code:#f6f8fa}
@media (prefers-color-scheme:dark){:root{--bg:#0d1117;--fg:#e6edf3;--mut:#9198a1;--line:#3d444d;--code:#151b23}}
body{background:var(--bg);color:var(--fg);font:16px/1.75 -apple-system,"Segoe UI","Microsoft YaHei",sans-serif;
max-width:820px;margin:0 auto;padding:24px 16px 80px}
h1{font-size:28px;line-height:1.3}h2{font-size:21px;margin-top:2em;border-bottom:1px solid var(--line)}
h3{font-size:17px}blockquote{margin:0;padding:4px 14px;border-left:3px solid var(--line);color:var(--mut)}
code{background:var(--code);padding:1px 5px;border-radius:4px;font-size:.92em}
img{max-width:100%;border-radius:8px;border:1px solid var(--line);margin:8px 0 16px;display:block}"""


def inline(s):
    s = html.escape(s)
    s = re.sub(r"`([^`]+)`", r"<code>\1</code>", s)
    return re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", s)


def main():
    src = sys.argv[1]
    dst = sys.argv[2] if len(sys.argv) > 2 else os.path.splitext(src)[0] + ".html"
    out, lst, title = [], None, "doc"
    for line in open(src, encoding="utf-8").read().splitlines():
        m_ul, m_ol = re.match(r"^\s*- (.*)", line), re.match(r"^\s*\d+\. (.*)", line)
        kind = "ul" if m_ul else "ol" if m_ol else None
        if lst and kind != lst:
            out.append("</%s>" % lst)
            lst = None
        if kind:
            if not lst:
                out.append("<%s>" % kind)
                lst = kind
            out.append("<li>%s</li>" % inline((m_ul or m_ol).group(1)))
            continue
        s = line.strip()
        if not s:
            continue
        m = re.match(r"^【图：(.+?)】$", s)
        if m:
            out.append('<img src="%s" alt="">' % html.escape(m.group(1)))
        elif s.startswith("#"):
            n = len(s) - len(s.lstrip("#"))
            text = s[n:].strip()
            if n == 1:
                title = text
            out.append("<h%d>%s</h%d>" % (n, inline(text), n))
        elif s.startswith(">"):
            out.append("<blockquote>%s</blockquote>" % inline(s[1:].strip()))
        else:
            out.append("<p>%s</p>" % inline(s))
    if lst:
        out.append("</%s>" % lst)
    page = ('<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1"><title>%s</title><style>%s</style>'
            "</head><body>\n%s\n</body></html>\n" % (html.escape(title), CSS, "\n".join(out)))
    with open(dst, "w", encoding="utf-8", newline="\n") as f:
        f.write(page)
    print(dst)


if __name__ == "__main__":
    main()
