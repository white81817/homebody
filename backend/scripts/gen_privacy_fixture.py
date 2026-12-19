"""Generate fixtures/gps_exif.jpg: a room photo stand-in carrying identifying metadata.

EXIF GPS (Taipei 101), camera make/model/serial, owner name, timestamps, an
XMP packet with a location and a name, a JPEG comment and an ICC profile. The
privacy tests prove none of it survives upload (stored file, provider frames).

    .venv/bin/python scripts/gen_privacy_fixture.py
"""

from __future__ import annotations

import io
from pathlib import Path

from PIL import Image, ImageCms, ImageDraw

OUT = Path(__file__).resolve().parents[1] / "fixtures" / "gps_exif.jpg"
SECRETS = ("HB-SECRET-OWNER", "HB-SECRET-SERIAL", "HB-SECRET-XMP", "HB-SECRET-COMMENT")
XMP = (
    b'<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
    b'<rdf:Description xmlns:exif="http://ns.adobe.com/exif/1.0/" xmlns:dc="http://purl.org/dc/elements/1.1/"'
    b' exif:GPSLatitude="25,2.0N" exif:GPSLongitude="121,33.9E" dc:creator="HB-SECRET-XMP"/>'
    b"</rdf:RDF></x:xmpmeta>"
)


def build() -> bytes:
    img = Image.new("RGB", (480, 360), (225, 220, 210))
    d = ImageDraw.Draw(img)
    d.rectangle((60, 80, 420, 300), outline=(80, 70, 60), width=6)
    d.rectangle((300, 150, 360, 300), fill=(150, 110, 70))
    exif = Image.Exif()
    exif[0x010F] = "HB-Make"  # Make
    exif[0x0110] = "HB-Model"  # Model
    exif[0x013B] = "HB-SECRET-OWNER"  # Artist
    exif[0x0132] = "2026:12:17 10:00:00"  # DateTime
    exif[0x0112] = 1  # Orientation
    gps = exif.get_ifd(0x8825)
    gps.update({1: "N", 2: (25.0, 2.0, 0.0), 3: "E", 4: (121.0, 33.0, 54.0), 5: 0, 6: 508.0})
    ex = exif.get_ifd(0x8769)
    ex.update({0xA431: "HB-SECRET-SERIAL", 0x9003: "2026:12:17 10:00:00"})  # BodySerialNumber
    icc = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=90, exif=exif, icc_profile=icc, xmp=XMP, comment=b"HB-SECRET-COMMENT")
    return buf.getvalue()


if __name__ == "__main__":
    OUT.write_bytes(build())
    print(f"wrote {OUT}")
