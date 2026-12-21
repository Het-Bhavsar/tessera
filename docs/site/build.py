# SPDX-License-Identifier: Apache-2.0
"""Builds docs/site/index.html: template.html with die.jpg, engines.jpg, the typefaces and three.js
inlined, so the page is one file that works offline. die.jpg / engines.jpg are made by
make_images.py from a CI layout run (currently d15e68f)."""
import base64
from pathlib import Path
here = Path(__file__).parent
b64 = lambda f: base64.b64encode((here / f).read_bytes()).decode()
html = (here / "template.html").read_text()
html = html.replace("%%DIE%%", b64("die.jpg")).replace("%%FLOOR%%", b64("engines.jpg"))
# typefaces, embedded so the page is still one file: Archivo (variable width) and IBM Plex Mono,
# both under the SIL Open Font License 1.1 (fonts/OFL.txt), latin subsets from the Fontsource builds
for key, f in (("ARCHIVO", "archivo-latin-wdth-normal.woff2"), ("PLEX400", "ibm-plex-mono-latin-400-normal.woff2"),
               ("PLEX500", "ibm-plex-mono-latin-500-normal.woff2")):
    html = html.replace(f"%%{key}%%", b64("fonts/" + f))
# three.js r128 (MIT licence, header kept) inlined so the page also works offline
cdn = '<script src="https://cdnjs.cloudflare.com/ajax/libs/three.js/r128/three.min.js"></script>'
html = html.replace(cdn, "<script>" + (here / "three.min.js").read_text() + "</script>")
(here / "index.html").write_text(html)
print("wrote", here / "index.html", f"{len(html) / 1e6:.2f} MB")
