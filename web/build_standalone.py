"""Pack the viewer into one HTML file that opens without a server.

    python web/build_standalone.py   -> output/blackhole_interaktif.html
"""
import json
from pathlib import Path

WEB = Path(__file__).resolve().parent
ROOT = WEB.parent


def read(name):
    return (WEB / name).read_text(encoding="utf-8")


def swap(text, old, new):
    assert text.count(old) == 1, old
    return text.replace(old, new)


def literal(value):
    return json.dumps(value).replace("</", "<\\/")


app = read("app.js")
app = swap(app, 'import { traceRay, validate } from "./reference.js";\n', "")
for start, value in (("const cfg = await fetch(", json.loads((ROOT / "config.json").read_text(encoding="utf-8"))),
                     ("const fragSrc = await fetch(", read("blackhole.frag"))):
    line = next(x for x in app.splitlines() if x.startswith(start))
    app = swap(app, line, line.split("=")[0] + "= " + literal(value) + ";")
# Separate scope for the reference tracer: both files define short names.
ref = "const { traceRay, validate } = (() => {\n" + read("reference.js").replace("export function", "function") \
      + "\nreturn { traceRay, validate };\n})();\n"
html = swap(read("index.html"), '<script type="module" src="app.js"></script>',
            '<script type="module">\n' + ref + app + "\n</script>")
out = ROOT / "output" / "blackhole_interaktif.html"
out.write_text(html, encoding="utf-8")
print(out.name, out.stat().st_size, "bytes; network calls left:", html.count("fetch("))
