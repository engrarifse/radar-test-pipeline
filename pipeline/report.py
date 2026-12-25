"""One HTML page for the morning: what is red, what is unstable, what changes slowly."""
from html import escape

COLOUR = {"green": "#1a7f4b", "unstable": "#b26a00", "red": "#a3180f", "skipped": "#66737f"}
STYLE = """body{font:16px/1.5 system-ui,sans-serif;max-width:960px;margin:2rem auto;padding:0 1rem;color:#17212b;background:#fff}
table{border-collapse:collapse;width:100%;margin:.5rem 0 1.5rem}td,th{border-bottom:1px solid #d5dce2;padding:.35rem .6rem;text-align:left;vertical-align:top}
svg{max-width:100%;font:12px system-ui,sans-serif}.wide{overflow-x:auto}"""


def state(name):
    return f'<strong style="color:{COLOUR[name]}">{name}</strong>'


def chart(points, rule, changes=(), title="", width=860, height=190):
    """One metric over the nights, with the limit and the night of the change."""
    values, edge = [v for _, _, v in points], rule.get("limit", rule.get("least"))
    low, high = min(0 if "limit" in rule else min(values), edge, *values), max(edge, *values)
    pad = (high - low or 1) * 0.12
    low, high = low - (pad if "least" in rule else 0), high + pad

    def x(i):
        return 60 + i * (width - 90) / max(len(points) - 1, 1)

    def y(v):
        return height - 30 - (v - low) / (high - low) * (height - 50)

    out = [f'<line x1="60" x2="{width - 30}" y1="{y(edge):.1f}" y2="{y(edge):.1f}" stroke="#a3180f" stroke-dasharray="6 5"/>',
           f'<text x="52" y="{y(edge) + 4:.1f}" text-anchor="end" fill="#a3180f">{edge:g}</text>',
           f'<polyline fill="none" stroke="#1f5f8b" stroke-width="2" points="{" ".join(f"{x(i):.1f},{y(v):.1f}" for i, v in enumerate(values))}"/>']
    for i, (night, version, v) in enumerate(points):
        out.append(f'<circle cx="{x(i):.1f}" cy="{y(v):.1f}" r="4" fill="#1f5f8b"><title>night {night}, version {escape(version)}: {v:g}</title></circle>')
    for change in changes:
        i = [n for n, _, _ in points].index(change.night)
        at = (x(i) + x(i - 1)) / 2
        out.append(f'<line x1="{at:.1f}" x2="{at:.1f}" y1="16" y2="{height - 30}" stroke="#b26a00" stroke-width="2"/>'
                   f'<text x="{at - 6:.1f}" y="26" text-anchor="end" fill="#b26a00">new since night {change.night}</text>')
    out.append(f'<text x="60" y="{height - 8}">night {points[0][0]}</text><text x="{width - 30}" y="{height - 8}" text-anchor="end">night {points[-1][0]}</text>'
               f'<text x="60" y="12" font-weight="700">{escape(title)}</text>')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" font-family="sans-serif" font-size="12" '
            f'role="img" aria-label="{escape(title)}"><rect width="100%" height="100%" fill="#fff"/>{"".join(out)}</svg>')


def html(night, series, found, rules):
    rows, out = [], [f'<!DOCTYPE html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Radar tests, night {night["id"]}</title>'
                     f'<style>{STYLE}</style><h1>Radar tests, night {night["id"]}: {state(night["state"])}</h1><p>{escape(night["time"])}, radar software {escape(night["version"])}</p>']
    worse = [c for c in found if c.worse]
    if worse:
        out.append("<h2>Values that got worse</h2><ul>")
        out += [f"<li>{c.metric}: from {c.before:g} to {c.after:g} since night {c.night}. Compare version {escape(c.before_version)} with {escape(c.version)}.</li>" for c in worse]
        out.append("</ul>")
    out.append("<h2>Jobs</h2><div class='wide'><table><tr><th>Job</th><th>State</th><th>Tests</th><th>Time</th><th>Remark</th></tr>")
    for job in night["jobs"]:
        good = sum(t["state"] == "passed" for t in job["tests"])
        bad = "<br>".join(escape(f"{t['name'].split('.')[-1]}: {t['message']}") for t in job["tests"] if t["state"] == "failed")
        out.append(f"<tr><td>{escape(job['job'])}</td><td>{state(job['state'])}</td><td>{good} of {len(job['tests'])}</td><td>{job['seconds']:g} s</td><td>{escape(job['reason'])}{'<br>' if bad and job['reason'] else ''}{bad}</td></tr>")
        rows += job["metrics"].items()
    out.append("</table></div><h2>Requirements</h2><div class='wide'><table><tr><th>Requirement</th><th>Text</th><th>Measured</th><th>Result</th></tr>")
    measured = dict(rows)
    for name, rule in rules.items():
        value = measured.get(rule["metric"])
        met = value is not None and (value <= rule["limit"] if "limit" in rule else value >= rule["least"])
        out.append(f"<tr><td>{name}</td><td>{escape(rule['text'])}</td><td>{'-' if value is None else f'{value:g}'}</td><td>{'not tested' if value is None else state('green' if met else 'red')}</td></tr>")
    out.append("</table></div><h2>The last nights</h2>")
    for name, rule in rules.items():
        if len(series.get(rule["metric"], [])) > 1:
            out.append(chart(series[rule["metric"]], rule, [c for c in found if c.metric == rule["metric"]], f"{name} {rule['metric']}"))
    return "\n".join(out) + "</html>"
