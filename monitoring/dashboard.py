"""Self-contained offline view, no network, no transcript data."""

import json
from datetime import datetime
from html import escape

PAGE = """<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="refresh" content="300">
<title>OpenViking · 记忆质量</title>
<style>
body{background:#f2f5f6;color:#142e38;font:15px/1.65 system-ui;margin:0}
main{max-width:1040px;margin:auto;padding:32px 4%}
header{font-weight:700;letter-spacing:2px;color:#14786a}
h1{font-size:32px;margin:8px 0}h2{margin:32px 0 8px;font-size:20px}
section{background:white;border-radius:13px;overflow:auto;margin:12px 0;border:1px solid #dae5e6}
table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums;white-space:nowrap}
td,th{padding:10px 16px;text-align:right;border-bottom:1px solid #eff2f3}
th{background:#e1ecee}td:first-child,th:first-child{text-align:left}
tr:hover{background:#f4fbf8}p{color:#526972;margin:5px 0}
aside{padding:14px 16px;background:#fff2da;border-radius:10px;margin:15px 0;color:#795010}
.good{background:#ddf3e8;color:#146c50}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(145px,1fr));gap:9px}
article{padding:15px;background:#173e46;color:#c0e0e3;border-radius:11px}
strong{display:block;color:#fff;font-size:19px;margin-top:6px}
summary{cursor:pointer}summary:hover{color:#14786a}
</style><main><header>OPENVIKING　/　LOCAL OBSERVATORY</header>"""


def trend(db, now):
    daily = {}
    for ts, raw in db.execute(
        "SELECT ts,data FROM snapshots WHERE ts>=? ORDER BY ts DESC", (now - 7 * 86400,)
    ):
        day = datetime.fromtimestamp(ts).strftime("%m-%d")
        samples, failed, peak = daily.get(day, (0, 0, 0))
        data = json.loads(raw)
        late = sum(x["late"] for x in data.get("rows", {}).values())
        daily[day] = (
            samples + 1,
            failed + int(not data.get("healthy")),
            max(peak, late),
        )
    return [
        "## 近 7 天运行趋势",
        "|日期|采样次数|服务或采集失败|超时会话峰值|",
        "|---|---|---|---|",
        *(f"|{day}|{n}|{f}|{peak}|" for day, (n, f, peak) in daily.items()),
    ]


def page(db, now, report):
    out = [PAGE]
    block = ""
    for line in [*report.splitlines(), *trend(db, now), ""]:
        if not line:
            continue
        kind = (
            "table" if line.startswith("|") else "grid" if line.startswith("- ") else ""
        )
        if kind != block:
            if block:
                out.append("</table></section>" if block == "table" else "</div>")
            if kind:
                out.append(
                    "<section><table>" if kind == "table" else '<div class="grid">'
                )
            first = True
            block = kind
        if kind == "table":
            if line.startswith("|---"):
                continue
            tag = "th" if first else "td"
            out.append(
                "<tr>"
                + "".join(
                    f"<{tag}>{escape(v)}</{tag}>" for v in line.strip("|").split("|")
                )
                + "</tr>"
            )
            first = False
        elif kind == "grid":
            name, value = line[2:].split(" ", 1)
            out.append(
                f"<article>{escape(name)}<strong>{escape(value)}</strong></article>"
            )
        elif line.startswith("#"):
            tag = "h2" if line.startswith("##") else "h1"
            out.append(f"<{tag}>{escape(line.lstrip('# '))}</{tag}>")
        elif line.startswith("**"):
            color = "good" if "暂无运行异常" in line else ""
            out.append(
                f'<aside class="{color}">{escape(line.replace("**", ""))}</aside>'
            )
        else:
            out.append("<p>" + escape(line) + "</p>")
    return "".join(out) + "</table></section></main></html>"
