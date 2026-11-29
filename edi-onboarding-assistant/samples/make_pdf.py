"""Render a .txt spec into a simple text PDF (needs reportlab) so you can test PDF extraction."""
import sys
from pathlib import Path

from reportlab.lib.pagesizes import LETTER
from reportlab.pdfgen import canvas

src = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).with_name("acme_850_spec.txt"))
out = src.with_suffix(".pdf")
c = canvas.Canvas(str(out), pagesize=LETTER)
y = 750
c.setFont("Courier", 8)
for line in src.read_text().splitlines():
    if y < 40:
        c.showPage()
        c.setFont("Courier", 8)
        y = 750
    c.drawString(40, y, line[:110])
    y -= 11
c.save()
print("wrote", out)
