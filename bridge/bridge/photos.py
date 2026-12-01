"""Private, bounded photo-frame storage; no external fetches or original metadata."""
import asyncio
import base64
import hashlib
import io
import math
import os
import sqlite3
from pathlib import Path
from PIL import Image, ImageOps

MAX_PHOTOS = 24
MAX_UPLOAD = 2 * 1024 * 1024


def prepare(raw, mode):
    if mode not in ('fill', 'fit') or not raw or len(raw) > MAX_UPLOAD:
        raise ValueError('Use a JPEG, PNG or WebP under 2 MB')
    try:
        with Image.open(io.BytesIO(raw)) as source:
            if source.format not in ('JPEG', 'PNG', 'WEBP') or source.width * source.height > 12_000_000:
                raise ValueError('Unsupported or oversized photograph')
            source.seek(0)
            image = ImageOps.exif_transpose(source).convert('RGB')
            if mode == 'fill':
                image = ImageOps.fit(image, (360, 360), method=Image.Resampling.LANCZOS)
            else:
                scale=356/math.hypot(image.width,image.height)
                image=image.resize((max(1,int(image.width*scale)),max(1,int(image.height*scale))),Image.Resampling.LANCZOS)
                canvas = Image.new('RGB', (360, 360), (0, 0, 0))
                canvas.paste(image, ((360-image.width)//2, (360-image.height)//2))
                image = canvas
            image.info.clear()
            out = io.BytesIO()
            image.save(out, 'PNG')  # New image: no EXIF, GPS or original filename.
            pixels = bytearray(259200)
            for i, (r, g, b) in enumerate(image.getdata()):
                v = ((r >> 3) << 11) | ((g >> 2) << 5) | (b >> 3)
                pixels[i*2:i*2+2] = v.to_bytes(2, 'little')
            return bytes(pixels), out.getvalue()
    except (OSError, Image.DecompressionBombError, Image.DecompressionBombWarning) as error:
        raise ValueError('Invalid photograph') from error


class Photos:
    def __init__(self, path):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        os.chmod(path, 0o600)
        self.db.row_factory = sqlite3.Row
        self.db.executescript('''CREATE TABLE IF NOT EXISTS photos(
          id TEXT PRIMARY KEY, name TEXT NOT NULL, mode TEXT NOT NULL,
          position INTEGER NOT NULL, pixels BLOB NOT NULL, preview BLOB NOT NULL);
          CREATE TABLE IF NOT EXISTS photo_options(id INTEGER PRIMARY KEY, enabled INTEGER NOT NULL);
          INSERT OR IGNORE INTO photo_options VALUES(1,1);''')
        self.db.commit()

    def snapshot(self, admin=False):
        rows = self.db.execute('SELECT id,name,mode FROM photos ORDER BY position,id').fetchall()
        return {'enabled': bool(self.db.execute('SELECT enabled FROM photo_options WHERE id=1').fetchone()[0]),
                'photos': [dict(row) if admin else {'id': row['id']} for row in rows], 'maximum': MAX_PHOTOS}

    def asset(self, identifier, preview=False):
        if not isinstance(identifier, str) or len(identifier) != 64 or any(c not in '0123456789abcdef' for c in identifier):
            return None
        row = self.db.execute('SELECT '+('preview' if preview else 'pixels')+' FROM photos WHERE id=?', (identifier,)).fetchone()
        return bytes(row[0]) if row else None

    async def upload(self, value):
        if not isinstance(value, dict) or set(value) != {'name', 'image', 'mode'}:
            raise ValueError('Invalid photograph request')
        name, encoded, mode = value['name'], value['image'], value['mode']
        if not isinstance(name, str) or not 1 <= len(name) <= 80 or any(c < ' ' or c == '\x7f' for c in name):
            raise ValueError('Use a photo name of 1 to 80 characters')
        if not isinstance(encoded, str) or len(encoded) > MAX_UPLOAD * 4 // 3 + 4:
            raise ValueError('Photograph too large')
        try:
            raw = base64.b64decode(encoded, validate=True)
        except (ValueError, TypeError) as error:
            raise ValueError('Invalid image encoding') from error
        if len(self.snapshot()['photos']) >= MAX_PHOTOS:
            raise ValueError('The frame holds up to 24 photographs')
        pixels, preview = await asyncio.to_thread(prepare, raw, mode)
        identifier = hashlib.sha256(pixels).hexdigest()
        # Recheck after asynchronous decoding, before committing a new row.
        existing = self.db.execute('SELECT 1 FROM photos WHERE id=?', (identifier,)).fetchone()
        if not existing and len(self.snapshot()['photos']) >= MAX_PHOTOS:
            raise ValueError('The frame holds up to 24 photographs')
        position = self.db.execute('SELECT COALESCE(MAX(position),-1)+1 FROM photos').fetchone()[0]
        self.db.execute('INSERT OR REPLACE INTO photos VALUES(?,?,?,?,?,?)',
                        (identifier, name, mode, position, pixels, preview))
        self.db.commit()
        return {'status': 'saved', 'id': identifier}

    def change(self, action, value):
        if action == 'photo_enabled' and type(value) is bool:
            self.db.execute('UPDATE photo_options SET enabled=? WHERE id=1', (int(value),))
        elif action == 'photo_remove' and isinstance(value, str) and self.asset(value) is not None:
            self.db.execute('DELETE FROM photos WHERE id=?', (value,))
        else:
            raise ValueError('Invalid photo-frame setting')
        self.db.commit()
        return {'status': 'saved'}

    def close(self):
        self.db.close()
