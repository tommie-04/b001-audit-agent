"""Synthetic text, ruled table and scanned page regression."""
from tempfile import TemporaryDirectory
from pathlib import Path
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import Table, TableStyle
from reportlab.lib.colors import black
from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.utils import ImageReader
from support_pdf import extract

with TemporaryDirectory() as tmp:
    path = Path(tmp)/"fixture.pdf"
    c = Canvas(str(path))
    c.drawString(50,760,"Example product category requirements")
    table = Table([["Category","Evidence"],["Lamp","Invoice"]], colWidths=[120,120])
    table.setStyle(TableStyle([("GRID",(0,0),(-1,-1),1,black)]))
    table.wrapOn(c,300,100)
    table.drawOn(c,50,665)
    c.showPage()
    image = Image.new("RGB",(1000,300),"white")
    ImageDraw.Draw(image).text((30,90),"Certification required",fill="black",font=ImageFont.load_default(size=62))
    c.drawImage(ImageReader(image),50,600,width=480,height=144)
    c.save()
    blocks = list(extract(path,"local-data/bin/vision"))
    assert [v for k,v in blocks if k=="page"] == ["1","2"]
    assert any(k=="text" and "requirements" in v for k,v in blocks)
    assert any(k=="row" and "Evidence" in v and "Invoice" in v for k,v in blocks)
    assert any(k=="ocr" and "certification" in v.lower() for k,v in blocks)
    print("PDF text, table, scan OK")
