"""python svgpng.py in.svg out.png   (run from the repo root with /tmp/gtenv/bin/python): renders an SVG to a PNG you can look at with Read."""
import sys
sys.path.insert(0, ".")
from pathlib import Path
from app.pictures import encode_png, render
px = render(sys.argv[1], 480)
if px is None: sys.exit("cannot draw " + sys.argv[1])
Path(sys.argv[2]).write_bytes(encode_png(px)); print("ok", sys.argv[2])
