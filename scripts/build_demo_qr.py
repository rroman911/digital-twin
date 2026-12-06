"""Build slide/print assets for an existing public Digital Twin demo URL.

Requires ReportLab and Pillow only on the machine preparing the presentation.
No network call is made; separately check the public URL on a real phone.
"""
import argparse
import ipaddress
import re
from pathlib import Path
from urllib.parse import urlsplit

from PIL import Image, ImageDraw
from reportlab.graphics.barcode import qrencoder


def parse_demo_url(url):
    p = urlsplit(url)
    domain = p.hostname or ""
    if (p.scheme != "https" or not re.fullmatch(r"[a-z0-9][a-z0-9.-]+\.[a-z][a-z0-9-]+", domain)
            or p.netloc != domain or p.path != "/demo/" or p.fragment or p.query
            or domain.endswith((".local",".test",".invalid",".localhost"))
            or domain in {"example.com","example.org","example.net"}):
        raise ValueError("Укажите подтверждённый публичный адрес вида https://ваш-домен/demo/. Не используйте localhost, тестовый домен, query или фрагмент.")
    try:
        ipaddress.ip_address(domain)
    except ValueError:
        pass
    else:
        raise ValueError("Укажите имя публичного домена, не IP-адрес.")
    return url


def generate(url, destination):
    url = parse_demo_url(url)
    destination.mkdir(parents=True,exist_ok=True)
    code = qrencoder.QRCode(None,qrencoder.QRErrorCorrectLevel.Q)
    code.addData(qrencoder.QR8bitByte(url))
    code.make()
    n = code.getModuleCount()
    border, cell = 4, 24
    width = n+2*border
    pic = Image.new("RGB",(width*cell,width*cell),"white")
    canvas = ImageDraw.Draw(pic)
    path = []
    for r in range(n):
        for c in range(n):
            if code.isDark(r,c):
                x,y=c+border,r+border
                path.append(f"M{x} {y}h1v1h-1z")
                canvas.rectangle((x*cell,y*cell,(x+1)*cell-1,(y+1)*cell-1),fill="black")
    pic.save(destination/"Digital_Twin_QR.png")
    svg=(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {width}" '
         f'shape-rendering="crispEdges"><rect width="{width}" height="{width}" fill="white"/>'
         f'<path fill="black" d="{"".join(path)}"/></svg>\n')
    (destination/"Digital_Twin_QR.svg").write_text(svg,encoding="utf-8")
    (destination/"Digital_Twin_ссылка.txt").write_text(url+"\n",encoding="utf-8")


if __name__=="__main__":
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("url")
    args.add_argument("--out",type=Path,default=Path("qr"))
    opts = args.parse_args()
    try:
        generate(opts.url,opts.out)
    except ValueError as exc:
        args.error(str(exc))
