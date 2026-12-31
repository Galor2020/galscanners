"""יוצר אייקונים (PNG) ו-manifest לאפליקציה בתיקיית repo. ספריה סטנדרטית בלבד."""
import json, os, struct, zlib

OUT = os.path.dirname(os.path.abspath(__file__))


def png(size, path):
    bg, bar, line = (15, 20, 32), (34, 197, 94), (59, 130, 246)
    bars = [(0.18, 0.55), (0.34, 0.40), (0.50, 0.62), (0.66, 0.30)]  # (x, top) יחסי
    rows = []
    for y in range(size):
        row = bytearray([0])
        fy = y / size
        for x in range(size):
            fx = x / size
            c = bg
            for bx, top in bars:
                if bx <= fx <= bx + 0.12 and top <= fy <= 0.82:
                    c = bar
            ly = 0.70 - (fx - 0.12) * 0.55  # קו מגמה
            if 0.12 <= fx <= 0.88 and abs(fy - ly) < 0.022:
                c = line
            row += bytes(c)
        rows.append(bytes(row))
    raw = zlib.compress(b"".join(rows), 9)
    chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
                + chunk(b"IDAT", raw) + chunk(b"IEND", b""))


png(192, os.path.join(OUT, "icon-192.png"))
png(512, os.path.join(OUT, "icon-512.png"))
manifest = {"name": "סורק מניות", "short_name": "סורק", "start_url": "./", "scope": "./", "display": "standalone",
            "background_color": "#0f1420", "theme_color": "#0f1420", "dir": "rtl", "lang": "he",
            "icons": [{"src": "icon-192.png", "sizes": "192x192", "type": "image/png"},
                      {"src": "icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any maskable"}]}
with open(os.path.join(OUT, "manifest.json"), "w", encoding="utf-8") as f:
    json.dump(manifest, f, ensure_ascii=False, indent=1)
print("icons + manifest created")

