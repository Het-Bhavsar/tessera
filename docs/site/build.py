# SPDX-License-Identifier: Apache-2.0
"""Builds docs/site/index.html: template.html with die.jpg, engines.jpg and three.js inlined, so
the page is one file that works offline. die.jpg / engines.jpg come from docs/figures/make_layout.py's render() and cell_map()
on a CI run (resized to 1600 and 1024 px)."""
import base64
from pathlib import Path
here = Path(__file__).parent
b64 = lambda f: base64.b64encode((here / f).read_bytes()).decode()
html = (here / "template.html").read_text()
html = html.replace("%%DIE%%", b64("die.jpg")).replace("%%FLOOR%%", b64("engines.jpg"))
# three.js r128 (MIT licence, header kept) inlined so the page also works offline
cdn = '<script src="https://cdnjs.cloudflare.com/ajax/libs/three.js/r128/three.min.js"></script>'
html = html.replace(cdn, "<script>" + (here / "three.min.js").read_text() + "</script>")
(here / "index.html").write_text(html)
print("wrote", here / "index.html", f"{len(html) / 1e6:.2f} MB")
