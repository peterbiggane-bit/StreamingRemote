# STEP1162A_SLIM_FAVORITES
# STEP1158_FREELY_CHARCOAL
"""StreamingRemote V5 — Cinematic Qt prototype. Existing channel IDs and EPG remain read-only."""
import json, sys, re, threading, urllib.request, urllib.error, math, random, hashlib
from pathlib import Path
from voice_controller import VoiceController
from datetime import datetime

try:
    from PySide6.QtCore import Qt, QTimer, Signal, QObject, QSize
    from PySide6.QtGui import QColor, QPainter, QLinearGradient, QPen, QFont, QPixmap, QPainterPath, QRadialGradient
    from PySide6.QtWidgets import (QApplication, QWidget, QVBoxLayout, QHBoxLayout, QLabel,
        QPushButton, QLineEdit, QScrollArea, QFrame, QGraphicsDropShadowEffect, QSizePolicy)
except ImportError:
    print('PySide6 is not installed. Run: python -m pip install PySide6')
    raise SystemExit(1)

HERE=Path(__file__).resolve().parent
DATA=HERE.parent if not (HERE/'youtube_tv_channels.json').exists() else HERE
if not (DATA/'youtube_tv_channels.json').exists():
    print('Place the V5 folder inside your V4 directory, alongside the two JSON files.')
    raise SystemExit(1)
with (DATA/'youtube_tv_channels.json').open(encoding='utf-8-sig') as f:
    db=json.load(f)
with (HERE/'youtube_tv_epg_7day.json').open(encoding='utf-8-sig') as f:
    guide=json.load(f)
ids={c['name'].strip().casefold():c['ids'][0] for c in db['value'] if c.get('ids')}
channels=guide['channels']

# V7c: verified MPT EPG station IDs mapped to their distinct tuning IDs.
# These mappings do not modify the master channel database.
MPT_FEED_IDS = {
    'UCnScaf78e3cp-fS7SghUEsA': 'GJUD3TjKBoM',  # MPT PBS Kids
    'UClbcLfVpLGEEr_r1-lTKg7g': 'eLKVQ9QfHYo',  # MPT Main
}
def identify_mpt_feed(program_title, now_ms):
    """Return a unique MPT station ID, or None if uncertain."""
    if not isinstance(program_title, str) or not program_title.strip():
        return None

    title = program_title.strip().casefold()
    matches = []

    for station_id in MPT_FEED_IDS:
        entry = next(
            (c for c in channels if c.get('stationId') == station_id),
            None
        )
        if entry is None:
            continue

        for program in entry.get('programs', []):
            if (
                program.get('startTimeMs', 0) <= now_ms
                < program.get('endTimeMs', 0)
                and str(program.get('title', '')).strip().casefold() == title
            ):
                matches.append(station_id)
                break

    return matches[0] if len(matches) == 1 else None


from channel_metadata_adapter import ChannelMetadataAdapter
ART=DATA/'channel_artwork'
CHANNEL_METADATA=ChannelMetadataAdapter(ART, DATA/'channel_metadata_manifest.json')
BG='#101114'; PANEL='#181A1E'; CYAN='#40DDF4'; TEXT='#F0F1F3'; MUTED='#A9AFB8'

def qlabel(text,size=11,color=TEXT,bold=False):
    w=QLabel(text); w.setStyleSheet(f'color:{color}; background:transparent;')
    font=QFont('Segoe UI',size);font.setBold(bold);w.setFont(font)
    return w

def glow(widget,color='#1265A1',blur=25):
    e=QGraphicsDropShadowEffect(widget);e.setBlurRadius(blur);e.setOffset(0,0);e.setColor(QColor(color));widget.setGraphicsEffect(e)

class Poster(QWidget):
    def __init__(self,title,channel,width=84):
        super().__init__();self.title=title;self.channel=channel;self.setFixedSize(width,72)
        self.img=None
        # V7b: prefer verified, locally cached XMLTV artwork.
        cache_key=re.sub(r'[^a-z0-9]','',title.casefold())
        cached=HERE/'artwork_cache'/(cache_key+'.jpg')
        if cached.exists():
            pix=QPixmap(str(cached))
            if not pix.isNull():
                self.img=pix

        # Preserve original local-artwork fallback.
        if self.img is None:
            folder=DATA/'program_artwork'
            safe=re.sub(r'[^a-z0-9]+','_',title.lower()).strip('_')
            for ext in ('png','jpg','jpeg','webp'):
                p=folder/(safe+'.'+ext)
                if p.exists():
                    pix=QPixmap(str(p))
                    if not pix.isNull():
                        self.img=pix
                        break
    def paintEvent(self,event):
        p=QPainter(self);p.setRenderHint(QPainter.Antialiasing)
        path=QPainterPath();path.addRoundedRect(self.rect().adjusted(1,1,-1,-1),9,9);p.setClipPath(path)
        grad=QLinearGradient(0,0,self.width(),self.height());
        colors=[('#152B53','#4A1F65'),('#173D45','#173165'),('#432A46','#132A4B'),('#293C63','#5A284A')]
        a,b=colors[sum(map(ord,self.channel))%len(colors)]
        grad.setColorAt(0,QColor(a));grad.setColorAt(1,QColor(b));p.fillRect(self.rect(),grad)
        if self.img and not self.img.isNull():
            p.drawPixmap(self.rect(),self.img.scaled(self.size(),Qt.KeepAspectRatioByExpanding,Qt.SmoothTransformation))
        else:
            p.setPen(QColor('#79E9FF'));p.setFont(QFont('Segoe UI Symbol',27,QFont.Bold))
            p.drawText(self.rect().adjusted(0,-15,0,0),Qt.AlignCenter,'✦')
            p.setPen(QColor('#F4F7FF'));p.setFont(QFont('Segoe UI',8,QFont.Bold))
            text=self.channel[:12].upper()
            p.drawText(self.rect().adjusted(4,53,-4,-5),Qt.AlignHCenter|Qt.TextWordWrap,text)
        p.end()


class CinematicHero(QFrame):
    """V7i borderless cinematic program preview with optional local artwork."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.artwork = None
        self.setFixedHeight(140)
        self.setStyleSheet(
            "QFrame{background:transparent;border:none;}"
            "QLabel{border:none;background:transparent;}"
        )

        # STEP1141_AUTOMATIC_ARTWORK_TIMER
        self._artwork_title = ""
        self._artwork_last_signature = None
        self._artwork_refresh_timer = QTimer(self)
        self._artwork_refresh_timer.setInterval(5000)
        self._artwork_refresh_timer.timeout.connect(
            self._refresh_selected_artwork
        )
        self._artwork_refresh_timer.start()

    def set_artwork(self, title):

        self._artwork_title = str(title)
        self._artwork_last_signature = None
        key = re.sub(r"[^a-z0-9]", "", str(title).casefold())
        path = HERE / "artwork_cache" / (key + ".jpg")
        self.artwork = None

        if path.is_file():
            pix = QPixmap(str(path))
            if not pix.isNull():
                self.artwork = pix

        self.update()

    def set_live_artwork(self, image_bytes):
        pix = QPixmap()
        if pix.loadFromData(image_bytes, "PNG"):
            self.artwork = pix
            self.update()
            return True
        return False

    def paintEvent(self, event):
        # STEP1145_CINEMATIC_COMPOSITION: proportional art, layered portrait, soft fade.
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        rect = self.rect()
        base = QColor("#0B1018")
        painter.fillRect(rect, base)
        pix = self.artwork
        if pix is not None and not pix.isNull() and self.width() > 0 and self.height() > 0:
            from PySide6.QtCore import QRect
            w, h = self.width(), self.height()
            panel = QRect(int(w * 0.46), 0, w - int(w * 0.46), h)
            painter.save()
            painter.setClipRect(panel)
            # Cinematic background: aspect-safe center crop, darkened behind foreground.
            sw, sh = pix.width(), pix.height()
            target_ratio = panel.width() / max(1, panel.height())
            source_ratio = sw / max(1, sh)
            if source_ratio > target_ratio:
                cw = max(1, min(sw, int(sh * target_ratio)))
                sx = (sw - cw) // 2
                source_rect = QRect(sx, 0, cw, sh)
            else:
                ch = max(1, min(sh, int(sw / target_ratio)))
                sy = (sh - ch) // 2
                source_rect = QRect(0, sy, sw, ch)
            painter.drawPixmap(panel, pix, source_rect)
            painter.fillRect(panel, QColor(5, 11, 19, 145))
            # Portrait foreground: preserve full poster and original aspect ratio.
            if source_ratio < 0.95:
                poster_height = h - 8
                poster_width = max(1, int(poster_height * source_ratio))
                max_poster_width = max(1, int(panel.width() * 0.46))
                if poster_width > max_poster_width:
                    poster_width = max_poster_width
                    poster_height = max(1, int(poster_width / source_ratio))
                poster = QRect(w - poster_width - 22, (h - poster_height) // 2,
                               poster_width, poster_height)
                painter.fillRect(poster.adjusted(-3, -3, 3, 3), QColor(3, 8, 14, 170))
                painter.drawPixmap(poster, pix, pix.rect())
            painter.restore()
            # Blend imagery toward the metadata on the left, without stretching art.
            fade = QLinearGradient(w * 0.38, 0, w * 0.77, 0)
            fade.setColorAt(0.0, QColor(11, 16, 24, 255))
            fade.setColorAt(0.55, QColor(11, 16, 24, 175))
            fade.setColorAt(1.0, QColor(11, 16, 24, 0))
            painter.fillRect(rect, fade)
        painter.end()

    # STEP1140_LIVE_ARTWORK_REFRESH
    def refresh_cached_artwork(self, title):
        key = re.sub(r"[^a-z0-9]", "", str(title).casefold())
        if not key:
            return False

        path = HERE / "artwork_cache" / (key + ".jpg")
        if not path.is_file():
            return False

        pix = QPixmap(str(path))
        if pix.isNull():
            return False

        self.artwork = pix
        self.update()
        return True

    def _refresh_selected_artwork(self):
        title = getattr(self, "_artwork_title", "")
        if not title:
            return

        key = re.sub(r"[^a-z0-9]", "", str(title).casefold())
        path = HERE / "artwork_cache" / (key + ".jpg")

        if not path.is_file():
            return

        stat = path.stat()
        signature = (str(path), stat.st_mtime_ns, stat.st_size)

        if signature == getattr(self, "_artwork_last_signature", None):
            return

        if self.refresh_cached_artwork(title):
            self._artwork_last_signature = signature




def populate_cinematic_preview(layout, program, channel_name):
    """Fill the preview with metadata from the loaded EPG."""
    heading = qlabel('SELECTED PROGRAM  /  GUIDE PREVIEW', 10, '#40DDF4', True)
    layout.addWidget(heading)

    if not program:
        layout.addWidget(qlabel(channel_name or 'LIVE TV', 23, '#FFFFFF', True))
        layout.addWidget(
            qlabel('No program information available.', 11, '#B5C3D1')
        )
        layout.addStretch()
        return

    title = str(program.get('title') or 'Live Television')
    start = int(program.get('startTimeMs', 0))
    end = int(program.get('endTimeMs', start + 1))

    start_text = datetime.fromtimestamp(
        start / 1000
    ).strftime('%I:%M %p').lstrip('0')

    end_text = datetime.fromtimestamp(
        end / 1000
    ).strftime('%I:%M %p').lstrip('0')

    layout.addSpacing(10)
    layout.addWidget(qlabel(title, 23, '#FFFFFF', True))
    layout.addWidget(
        qlabel(f'{channel_name}  |  {start_text} - {end_text}', 11, '#B9C5D1')
    )

    description = (
        program.get('description')
        or program.get('shortDescription')
        or program.get('synopsis')
        or ''
    )

    if description:
        description_label = qlabel(str(description), 11, '#E2E7EC')
        description_label.setWordWrap(True)
        description_label.setMaximumWidth(620)
        layout.addSpacing(5)
        layout.addWidget(description_label)

    layout.addStretch()

class ChannelTile(QFrame):
    clicked=Signal(str)
    def __init__(self,name):
        super().__init__();self.name=name;self.setFixedSize(215,56)
        self.setStyleSheet('QFrame{background:#1B1E22;border:1px solid #363A40;border-radius:12px;} QFrame:hover{border:2px solid #43E7FF;background:#292D33;} QLabel{border:none;background:transparent;}')
        lay=QHBoxLayout(self);lay.setContentsMargins(7,5,7,5);lay.setSpacing(8)
        self.logo_image=QLabel()
        self.logo_image.setFixedSize(42,42)
        self.logo_image.setAlignment(Qt.AlignCenter)
        self.refresh_logo()
        lay.addWidget(self.logo_image)
        words=QVBoxLayout();words.setSpacing(5)
        label=qlabel(name,9,TEXT,True);label.setWordWrap(False);label.setToolTip(name);label.setText(label.fontMetrics().elidedText(name, Qt.ElideRight, 130));words.addWidget(label)
        words.addWidget(qlabel('●  WATCH' if name.casefold() in ids else 'GUIDE ONLY',8,'#5DF1B8' if name.casefold() in ids else MUTED,True))
        lay.addLayout(words,1)
        self.setCursor(Qt.PointingHandCursor)
    def refresh_logo(self):
        image = self.logo_image
        image.clear()
        image.setStyleSheet('')
        logo = CHANNEL_METADATA.logo_path(self.name)

        if logo:
            pix = QPixmap(str(logo))
            if not pix.isNull():
                image.setPixmap(
                    pix.scaled(40, 40, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                )
                return True

        name = self.name
        image.setText(
            ''.join(x[0] for x in name.split()[:3]).upper()
            if ' ' in name else name[:4].upper()
        )
        image.setStyleSheet(
            'color:#65E8FF;background:#172D50;'
            'border:1px solid #317AA0;border-radius:10px;'
            'font-weight:800;font-size:15px;'
        )
        return False

    def mouseReleaseEvent(self,e):
        if e.button()==Qt.LeftButton:self.clicked.emit(self.name)
        super().mouseReleaseEvent(e)

EPG_PIXELS_PER_MINUTE = 5
EPG_ROW_HEIGHT = 56
def epg_time_origin(now_ms):
    half_hour_ms = 30 * 60 * 1000
    return (now_ms // half_hour_ms) * half_hour_ms

def epg_time_offset(start_ms, origin_ms):
    return max(0, int((start_ms - origin_ms) / 60000 * EPG_PIXELS_PER_MINUTE))

def build_aligned_program_strip(channel, origin_ms, on_select=None):
    """Construct a compact program row aligned to a shared clock."""
    strip = QWidget()
    strip.setFixedHeight(EPG_ROW_HEIGHT)

    layout = QHBoxLayout(strip)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(0)

    name = channel.get('channel', '')
    programs = sorted(
        (
            p for p in channel.get('programs', [])
            if p.get('endTimeMs', 0) > origin_ms
            and p.get('startTimeMs', 0) < origin_ms + 8 * 3600000
        ),
        key=lambda p: p['startTimeMs']
    )

    cursor = origin_ms
    now_ms = int(datetime.now().timestamp() * 1000)
    count = 0

    for program in programs:
        start_ms = max(origin_ms, int(program['startTimeMs']))
        end_ms = min(origin_ms + 8 * 3600000, int(program['endTimeMs']))

        if end_ms <= start_ms:
            continue

        if start_ms > cursor:
            gap_width = epg_time_offset(start_ms, cursor)
            gap = QWidget()
            gap.setFixedWidth(gap_width)
            layout.addWidget(gap)

        effective_start = max(start_ms, cursor)
        if end_ms <= effective_start:
            continue

        live = (
            program['startTimeMs'] <= now_ms
            < program['endTimeMs']
        )

        cell = ProgramCard(program, name, live)
        cell.station_id = channel.get('stationId')
        if hasattr(channel, 'get'):
            pass
        if on_select is not None:
            cell.clicked.connect(on_select)

        duration_minutes = (end_ms - effective_start) / 60000
        cell.setFixedWidth(max(1, round(duration_minutes * EPG_PIXELS_PER_MINUTE)))
        layout.addWidget(cell)

        cursor = end_ms
        count += 1

    if cursor < origin_ms + 8 * 3600000:
        gap = QWidget()
        gap.setFixedWidth(epg_time_offset(origin_ms + 8 * 3600000, cursor))
        layout.addWidget(gap)

    return strip, count

def build_epg_ruler(origin_ms):
    ruler = QWidget()
    ruler.setFixedHeight(28)

    layout = QHBoxLayout(ruler)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(0)

    for index in range(16):
        tick_ms = origin_ms + index * 30 * 60000
        label = qlabel(
            datetime.fromtimestamp(tick_ms / 1000).strftime('%I:%M %p').lstrip('0'),
            9, '#AFC4D6', True
        )
        label.setFixedWidth(150)
        layout.addWidget(label)

    return ruler
class ProgramCard(QFrame):
    clicked = Signal(object, str, object)

    """V7i compact duration-proportional television guide cell."""
    def __init__(self, program, channel, live=False):
        super().__init__()
        self.program_data = program
        self.channel_name = channel
        self.station_id = None
        self.is_selected = False
        self.is_live = bool(live)
        self.setCursor(Qt.PointingHandCursor)
        title = str(program.get('title') or 'Program')
        start_ms = int(program.get('startTimeMs', 0))
        end_ms = int(program.get('endTimeMs', start_ms + 1800000))
        duration_minutes = max(1, (end_ms - start_ms) / 60000)
        width = max(65, min(1200, int(duration_minutes * 5)))

        self.setFixedSize(width, 56)
        border = '#34383F' if live else '#303339'
        background = '#24272C' if live else '#1C1F23'

        self.setStyleSheet(
            f'QFrame{{background:{background};'
            f'border:1px solid {border};border-radius:5px;}}'
            'QLabel{border:none;background:transparent;}'
        )

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 6, 7, 5)
        layout.setSpacing(2)

        label = qlabel(title, 10, '#FFFFFF', live)
        label.setWordWrap(False)
        label.setToolTip(title)
        layout.addWidget(label)

        start_text = datetime.fromtimestamp(
            start_ms / 1000
        ).strftime('%I:%M %p').lstrip('0')

        sub = qlabel(
            ('LIVE  ·  ' if live else '') + start_text,
            8,
            '#66F4C3' if live else '#A9B7C5',
            live
        )
        layout.addWidget(sub)
        layout.addStretch()

    def set_selected(self, selected):
        self.is_selected = bool(selected)
        border = '#40DDF4' if selected else (
            '#34383F' if self.is_live else '#303339'
        )
        background = '#303039' if selected else (
            '#24272C' if self.is_live else '#1C1F23'
        )
        self.setStyleSheet(
            f'QFrame{{background:{background};'
            f'border:2px solid {border};border-radius:5px;}}'
            'QLabel{border:none;background:transparent;}'
        )

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.clicked.emit(
                self.program_data,
                self.channel_name,
                self.station_id
            )
        super().mouseReleaseEvent(event)

class Bridge(QObject):
    status=Signal(str)
    tv_playback=Signal(object)
    universal_playback = Signal(object)
    live_artwork = Signal(object)


class AtmosphericBackdrop(QWidget):
    """Lightweight, decorative animated circuit/particle layer behind the functional UI."""
    def __init__(self,parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents,True)
        self.phase=0.0
        self.animated=True
        self.timer=QTimer(self)
        self.timer.timeout.connect(self.advance)
        self.timer.start(80)
        rng=random.Random(404)
        self.stars=[(rng.random(),rng.random(),rng.uniform(0.6,2.0),rng.random()*6.28) for _ in range(105)]
    def advance(self):
        if self.animated and self.isVisible():
            self.phase+=0.018
            self.update()
    def paintEvent(self,event):
        p=QPainter(self);p.setRenderHint(QPainter.Antialiasing)
        w=self.width();h=self.height()
        if w<1 or h<1:return
        gradient=QLinearGradient(0,0,w,h)
        gradient.setColorAt(0,QColor('#101114'))
        gradient.setColorAt(.52,QColor('#15171B'))
        gradient.setColorAt(1,QColor('#1B1D21'))
        p.fillRect(self.rect(),gradient)
        # Broad, low-contrast ambient illumination
        for x,y,r,col in [(w*.18,h*.28,w*.5,QColor(75,80,90,12)),
                          (w*.82,h*.7,w*.43,QColor(85,90,100,10)),
                          (w*.7,h*.1,w*.35,QColor(90,95,105,8))]:
            rad=QRadialGradient(x,y,max(1,r));rad.setColorAt(0,col)
            fade=QColor(col);fade.setAlpha(0);rad.setColorAt(1,fade)
            p.fillRect(self.rect(),rad)
        # Perspective digital horizon grid
        horizon=int(h*.30)
        p.setPen(QPen(QColor(90,95,105,10),1))
        for k in range(18):
            yy=horizon+int((h-horizon)*(k/17)**1.9)
            p.drawLine(0,yy,w,yy)
        for k in range(-12,25):
            xx=int(w*.5+k*w/15)
            p.drawLine(int(w*.5),horizon,xx,h)
        # Tiny luminous network nodes
        for xx,yy,rad,seed in self.stars:
            a=35+int(26*(1+math.sin(self.phase*1.7+seed))/2) if self.animated else 43
            p.setPen(Qt.NoPen);p.setBrush(QColor(110,115,125,min(a,15)))
            p.drawEllipse(int(xx*w),int(yy*h),rad,rad)
        # Circuit traces, deliberately sparse to preserve readability
        for k in range(8):
            y=int(h*(.11+k*.105));x=int(w*(.02+(k%3)*.08))
            p.setPen(QPen(QColor(100,105,115,12),1))
            p.drawLine(x,y,x+int(w*.10),y)
            p.drawLine(x+int(w*.10),y,x+int(w*.12),y+15)
            p.setPen(Qt.NoPen);p.setBrush(QColor(110,115,125,25))
            p.drawEllipse(x-2,y-2,4,4)
        p.end()

class Main(QWidget):
    def __init__(self):
        super().__init__();self.bridge=Bridge();self.bridge.status.connect(self.set_status)
        self.setWindowTitle('STREAMINGREMOTE // V7j FREELY-INSPIRED HANDHELD')
        self.backdrop=AtmosphericBackdrop(self)
        self.backdrop.lower()
        self.resize(1280,720);self.setMinimumSize(1280,720)
        self.setStyleSheet('QWidget{color:#F5F8FF;font-family:Segoe UI;} QLineEdit{background:#091827;border:1px solid #26485C;border-radius:9px;padding:9px;color:white;} QPushButton{background:#102337;border:1px solid #28516B;border-radius:9px;padding:10px 16px;font-weight:700;color:#E7F7FF;} QPushButton:hover{background:#163D58;border-color:#00D9F5;} QScrollArea{border:0;background:transparent;} QScrollArea > QWidget > QWidget{background:transparent;} QScrollBar{background:#0B1426;}')
        main=QVBoxLayout(self);main.setContentsMargins(12,8,12,8);main.setSpacing(5)
        hdr=QHBoxLayout();titles=QVBoxLayout();titles.setSpacing(0)
        titles.addWidget(qlabel('◈  STREAMING / REMOTE  •  NEXT GENERATION',11,CYAN,True))
        titles.addWidget(qlabel('LIVE TV    /    CINEMATIC GUIDE',17,TEXT,True));hdr.addLayout(titles)
        hdr.addStretch()
        tv_header = QVBoxLayout()
        tv_header.setSpacing(1)
        tv_header.setAlignment(Qt.AlignRight)
        tv_header.addWidget(qlabel(f'●  {len(ids)} TUNABLE  •  {len(channels)} GUIDE ROWS',10,'#60F2C1',True), 0, Qt.AlignRight)
        self.tv_now_label = qlabel('ON YOUR TV NOW  •  CONNECTING...', 10, CYAN, True)
        self.tv_now_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.tv_now_label.setMinimumWidth(240)
        self.tv_now_label.setToolTip('Actual Google TV playback, independent of guide selection')
        tv_header.addWidget(self.tv_now_label, 0, Qt.AlignRight)
        self.universal_now_label = qlabel(
            'STREAMING NOW  -  CONNECTING...', 10, '#60F2C1', True
        )
        self.universal_now_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.universal_now_label.setMinimumWidth(240)
        self.universal_now_label.setToolTip(
            'Universal streaming playback from independent companion on port 8768'
        )
        tv_header.addWidget(self.universal_now_label, 0, Qt.AlignRight)
        hdr.addLayout(tv_header)
        main.addLayout(hdr)
        # STEP1165_INTEGRATED_NAV
        nav = QHBoxLayout()
        nav.setSpacing(6)

        nav_style = (
            'QPushButton{background:transparent;border:none;'
            'border-radius:6px;padding:7px 12px;'
            'font-size:12px;font-weight:700;color:#A9AFB8;}'
            'QPushButton:hover{background:#292C31;color:#FFFFFF;}'
        )

        active_style = (
            'QPushButton{background:#363A40;border:none;'
            'border-radius:6px;padding:7px 12px;'
            'font-size:12px;font-weight:800;color:#FFFFFF;}'
        )

        guide_tab = QPushButton('TV GUIDE')
        guide_tab.setStyleSheet(active_style)
        guide_tab.clicked.connect(self.now)
        nav.addWidget(guide_tab)

        favorites_tab = QPushButton('FAVORITES')
        favorites_tab.setStyleSheet(nav_style)
        favorites_tab.clicked.connect(
            lambda: self.apps_row_container.setVisible(True)
        )
        nav.addWidget(favorites_tab)

        apps_tab = QPushButton('APPS')
        apps_tab.setStyleSheet(nav_style)
        apps_tab.clicked.connect(
            lambda: self.apps_row_container.setVisible(True)
        )
        nav.addWidget(apps_tab)

        nav.addStretch()

        self.search = QLineEdit()
        self.search.setPlaceholderText('Search channels...')
        self.search.setFixedWidth(190)
        self.search.returnPressed.connect(self.find)
        nav.addWidget(self.search)

        find_button = QPushButton('SEARCH')
        find_button.setStyleSheet(nav_style)
        find_button.clicked.connect(self.find)
        nav.addWidget(find_button)

        settings_button = QPushButton('SETTINGS')
        settings_button.setStyleSheet(nav_style)
        nav.addWidget(settings_button)

        main.addLayout(nav)

        guide_tools = QHBoxLayout()
        guide_tools.setSpacing(4)

        for title, fn in [
            ('LIVE NOW', self.now),
            ('EARLIER', lambda: self.guide_scroll.horizontalScrollBar().setValue(
                self.guide_scroll.horizontalScrollBar().value() - 310)),
            ('LATER', lambda: self.guide_scroll.horizontalScrollBar().setValue(
                self.guide_scroll.horizontalScrollBar().value() + 310)),
        ]:
            button = QPushButton(title)
            button.setStyleSheet(nav_style)
            button.clicked.connect(fn)
            guide_tools.addWidget(button)

        guide_tools.addStretch()
        main.addLayout(guide_tools)

        settings_panel = QWidget()
        settings_layout = QHBoxLayout(settings_panel)
        settings_layout.setContentsMargins(4, 3, 4, 3)

        self.host = QLineEdit('192.168.50.29')
        self.host.setFixedWidth(170)
        self.host.setToolTip('Google TV IP address')
        settings_layout.addWidget(qlabel('TV IP', 10, MUTED, True))
        settings_layout.addWidget(self.host)

        test_button = QPushButton('TEST TV')
        test_button.clicked.connect(self.test_tv)
        settings_layout.addWidget(test_button)

        self.motion_button = QPushButton('MOTION: ON')
        self.motion_button.clicked.connect(self.toggle_motion)
        settings_layout.addWidget(self.motion_button)
        settings_layout.addStretch()

        settings_panel.hide()
        settings_button.clicked.connect(
            lambda: settings_panel.setVisible(not settings_panel.isVisible())
        )
        main.addWidget(settings_panel)
        # V7h premium streaming-app launcher.
        launcher_frame = QFrame()
        launcher_frame.setObjectName('premiumLauncher')
        launcher_frame.setStyleSheet(
            'QFrame#premiumLauncher{'
            'background:transparent;'
            'border:none;'
            'border-radius:0px;}'
        )

        launcher_layout = QVBoxLayout(launcher_frame)
        launcher_layout.setContentsMargins(0, 1, 0, 1)
        launcher_layout.setSpacing(1)

        launcher_header = QHBoxLayout()
        launcher_header.addWidget(
            qlabel('FAVORITES', 9, '#9FA5AD', True)
        )
        launcher_header.addStretch()
        self.apps_toggle = QPushButton('HIDE APPS  ▲')
        self.apps_toggle.setObjectName('appsCollapseToggle')
        self.apps_toggle.setToolTip('Show or hide streaming-app shortcuts')
        self.apps_toggle.setStyleSheet(
            'QPushButton{background:transparent;border:none;'
            'border-radius:7px;padding:2px 10px;color:#40DDF4;'
            'font-size:10px;font-weight:800;}'
            'QPushButton:hover{background:#163D58;}'
        )
        launcher_header.addWidget(self.apps_toggle)
        launcher_layout.addLayout(launcher_header)

        launcher_row = QHBoxLayout()
        launcher_row.setSpacing(4)

        app_specs = [
            ('YouTube TV', 'youtubetv', '#FF394E'),
            ('YouTube', 'youtube', '#FF3048'),
            ('NETFLIX', 'netflix', '#E50914'),
            ('Disney+', 'disneyplus', '#4E8EFF'),
            ('prime video', 'primevideo', '#20BDF2'),
            ('hulu', 'hulu', '#1CE783'),
        ]

        for label, app_id, accent in app_specs:
            button = QPushButton(label)
            button.setObjectName('app_' + app_id)

            # Optional locally stored authentic brand artwork.
            # Text remains the fallback until a logo is installed.
            logo_path = HERE / 'streaming_app_assets' / (app_id + '.png')
            if logo_path.is_file():
                logo_pixmap = QPixmap(str(logo_path))
                if not logo_pixmap.isNull():
                    from PySide6.QtGui import QIcon
                    button.setIcon(QIcon(logo_pixmap))
                    button.setIconSize(QSize(74, 23))
                    button.setText('')
            button.setMinimumHeight(30)
            button.setSizePolicy(
                QSizePolicy.Expanding, QSizePolicy.Fixed
            )
            button.setToolTip('Launch ' + label + ' on Google TV')
            button.setStyleSheet(
                'QPushButton{'
                'background:#202226;'
                'border:1px solid #303238;'
                'border-bottom:1px solid ' + accent + ';'
                'border-radius:6px;'
                'padding:4px 5px;'
                'font-size:13px;'
                'font-weight:800;'
                'color:#FFFFFF;}'
                'QPushButton:hover{'
                'background:#303238;'
                'border:1px solid ' + accent + ';'
                'border-bottom:1px solid ' + accent + ';}'
                'QPushButton:pressed{background:#383C43;}'
            )
            button.clicked.connect(
                lambda checked=False, app=app_id:
                    self.launch_streaming_app(app)
            )
            launcher_row.addWidget(button, 1)

        self.apps_row_container = QWidget()
        self.apps_row_container.setObjectName('appsRowContainer')
        self.apps_row_container.setLayout(launcher_row)
        launcher_layout.addWidget(self.apps_row_container)

        def toggle_apps():
            expanded = not self.apps_row_container.isVisible()
            self.apps_row_container.setVisible(expanded)
            self.apps_toggle.setText(
                'HIDE APPS  ▲' if expanded else 'SHOW APPS  ▼'
            )
            launcher_frame.updateGeometry()
            self.updateGeometry()
            print(
                '[APPS TOGGLE] expanded={} | launcher_height={} | epg_height={}'.format(
                    expanded,
                    launcher_frame.height(),
                    self.outer.viewport().height() if hasattr(self, 'outer') else 'pending'
                ),
                flush=True
            )

        self.apps_toggle.clicked.connect(toggle_apps)
        main.addWidget(launcher_frame)
        # V7a cinematic featured-program banner
        featured = None
        featured_channel = None
        featured_now = int(datetime.now().timestamp() * 1000)

        for entry in channels:
            for program in entry.get('programs', []):
                if program.get('startTimeMs', 0) <= featured_now < program.get('endTimeMs', 0):
                    featured = program
                    featured_channel = entry.get('channel', 'LIVE TV')
                    break
            if featured:
                break

        self.featured_channel_name = featured_channel
        self.featured_station_id = next(
            (c.get('stationId') for c in channels
             if c.get('channel') == featured_channel),
            None
        )

        hero = CinematicHero()
        self.hero = hero
        if featured:
            hero.set_artwork(featured.get('title', ''))

        self.hero_layout = QVBoxLayout(hero)
        self.hero_layout.setContentsMargins(16, 8, 16, 7)
        self.hero_layout.setSpacing(5)
        hero_layout = self.hero_layout

        populate_cinematic_preview(
            hero_layout, featured, featured_channel or 'LIVE TV'
        )
        main.addWidget(hero)
        bar=QHBoxLayout();bar.addWidget(qlabel('CHANNEL',10,CYAN,True));bar.addSpacing(130);bar.addWidget(qlabel('ON AIR  /  UPCOMING PROGRAMS',10,CYAN,True));bar.addStretch();main.addLayout(bar)
        self.remote_toggle = QPushButton('SHOW REMOTE')
        self.remote_toggle.setToolTip('Show or hide Google TV remote controls')
        self.remote_toggle.setStyleSheet(
            'QPushButton{background:#25282D;color:#40DDF4;'
            'border:1px solid #41454D;border-radius:8px;'
            'padding:5px 12px;font-size:12px;font-weight:800;}'
            'QPushButton:hover{background:#34383F;}'
        )
        main.addWidget(self.remote_toggle)

        content_area=QHBoxLayout()
        content_area.setSpacing(14)
        main.addLayout(content_area,1)

        # One vertical scroll controls both columns. Timeline is horizontally scrollable.
        self.outer=QScrollArea()
        self.outer.setWidgetResizable(True)
        self.outer.setMinimumHeight(220)
        content_area.addWidget(self.outer,1)
        outer_body=QWidget();self.outer.setWidget(outer_body)
        outer_layout=QHBoxLayout(outer_body);outer_layout.setContentsMargins(0,0,0,0);outer_layout.setSpacing(10)
        left=QWidget();left.setFixedWidth(224);left_l=QVBoxLayout(left);left_l.setContentsMargins(0,0,0,0);left_l.setSpacing(5)
        self.guide_scroll=QScrollArea();self.guide_scroll.setWidgetResizable(False);self.guide_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded);self.guide_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        timeline_body=QWidget();timeline_l=QVBoxLayout(timeline_body);timeline_l.setContentsMargins(0,0,0,0);timeline_l.setSpacing(5)
        self.left_l=left_l
        self.timeline_l=timeline_l
        self.timeline_body=timeline_body
        self.rows=[]
        from PySide6.QtGui import QShortcut, QKeySequence
        self.logo_refresh_shortcut = QShortcut(QKeySequence('Ctrl+Shift+L'), self)
        self.logo_refresh_shortcut.activated.connect(self.refresh_channel_metadata)
        nowms=int(datetime.now().timestamp()*1000)
        self.epg_origin_ms = epg_time_origin(nowms)
        timeline_l.addWidget(build_epg_ruler(self.epg_origin_ms))
        left_l.addSpacing(28)

        for c in channels:
            name=c['channel']
            tile=ChannelTile(name)
            tile.clicked.connect(
                lambda selected_name, station_id=c.get('stationId'):
                self.tune(selected_name, station_id)
            )
            left_l.addWidget(tile)

            strip, _ = build_aligned_program_strip(c, self.epg_origin_ms, self.select_program)
            timeline_l.addWidget(strip)
            self.rows.append((name,tile))
        left_l.addStretch();timeline_l.addStretch()
        timeline_body.adjustSize();timeline_body.setFixedSize(timeline_body.sizeHint())
        self.guide_scroll.setWidget(timeline_body)
        outer_layout.addWidget(left);outer_layout.addWidget(self.guide_scroll,1)
        # Fixed desktop remote controls below the scrolling guide.
        sidebar=QFrame()
        sidebar.setObjectName('premiumRemote')
        sidebar.setFixedWidth(288)
        sidebar.setStyleSheet(
            'QFrame#premiumRemote{'
            'background:#191B20;'
            'border:1px solid #383C43;'
            'border-radius:18px;}'
            'QFrame#premiumRemote QPushButton{'
            'background:#25282E;'
            'color:#F5FAFF;'
            'border:1px solid #444951;'
            'border-radius:9px;'
            'padding:7px 5px;'
            'font-size:12px;'
            'font-weight:800;'
            'min-height:22px;}'
            'QFrame#premiumRemote QPushButton:hover{'
            'background:#343A43;'
            'color:#FFFFFF;'
            'border:1px solid #00D9F5;}'
            'QFrame#premiumRemote QPushButton:pressed{'
            'background:#39424A;}'
            'QFrame#premiumRemote QPushButton#powerButton{'
            'background:#3B1729;'
            'color:#FFB6C2;'
            'border:1px solid #E64C70;}'
            'QFrame#premiumRemote QPushButton#powerButton:hover{'
            'background:#69243C;'
            'color:#FFFFFF;}'
        )
        remote_panel=QVBoxLayout()
        remote_panel.setContentsMargins(13,13,13,13)
        remote_panel.setSpacing(8)

        def native_button(label, key, width=84):
            button=QPushButton(label)
            button.setMinimumWidth(width)
            button.setToolTip('Native Google TV command: ' + key)
            button.clicked.connect(
                lambda checked=False, k=key: self.send_native_key(k)
            )
            return button

        # V7h compact remote layout.
        remote_panel.setSpacing(6)

        top_row = QHBoxLayout()
        top_row.setSpacing(5)

        power_button = native_button('POWER', 'POWER', 76)
        power_button.setObjectName('powerButton')
        top_row.addWidget(power_button)

        self.voice_button = QPushButton('GEMINI')
        self.voice_button.setToolTip('Speak to Google TV')
        self.voice_button.clicked.connect(self.activate_voice)
        top_row.addWidget(self.voice_button)
        remote_panel.addLayout(top_row)

        volume_row = QHBoxLayout()
        volume_row.setSpacing(5)
        volume_row.addWidget(native_button('VOL -', 'VOLUME_DOWN', 65))
        volume_row.addWidget(native_button('MUTE', 'VOLUME_MUTE', 65))
        volume_row.addWidget(native_button('VOL +', 'VOLUME_UP', 65))
        remote_panel.addLayout(volume_row)

        dpad = QVBoxLayout()
        dpad.setSpacing(4)

        up_row = QHBoxLayout()
        up_row.addStretch()
        up_row.addWidget(native_button('UP', 'DPAD_UP', 72))
        up_row.addStretch()
        dpad.addLayout(up_row)

        middle_row = QHBoxLayout()
        middle_row.setSpacing(4)
        middle_row.addWidget(native_button('LEFT', 'DPAD_LEFT', 72))
        middle_row.addWidget(native_button('OK', 'DPAD_CENTER', 72))
        middle_row.addWidget(native_button('RIGHT', 'DPAD_RIGHT', 72))
        dpad.addLayout(middle_row)

        down_row = QHBoxLayout()
        down_row.addStretch()
        down_row.addWidget(native_button('DOWN', 'DPAD_DOWN', 72))
        down_row.addStretch()
        dpad.addLayout(down_row)

        remote_panel.addLayout(dpad)

        navigation_row = QHBoxLayout()
        navigation_row.setSpacing(5)
        navigation_row.addWidget(native_button('HOME', 'HOME', 76))
        navigation_row.addWidget(native_button('BACK', 'BACK', 76))
        remote_panel.addLayout(navigation_row)

        channel_row = QHBoxLayout()
        channel_row.setSpacing(5)
        channel_row.addWidget(native_button('CH -', 'CHANNEL_DOWN', 76))
        channel_row.addWidget(native_button('CH +', 'CHANNEL_UP', 76))
        remote_panel.addLayout(channel_row)

        remote_panel.addStretch(1)
        # Streaming apps have moved into the premium launcher above the guide.

        sidebar.setLayout(remote_panel)
        self.remote_sidebar = sidebar
        content_area.addWidget(sidebar)
        sidebar.hide()

        def toggle_remote():
            show = not self.remote_sidebar.isVisible()
            self.remote_sidebar.setVisible(show)
            self.remote_toggle.setText(
                'HIDE REMOTE' if show else 'SHOW REMOTE'
            )
            print('[REMOTE TOGGLE] visible={}'.format(show), flush=True)

        self.remote_toggle.clicked.connect(toggle_remote)

        self.voice_indicator=QLabel('')
        self.voice_indicator.setAlignment(Qt.AlignCenter)
        self.voice_indicator.setFixedHeight(38)
        self.voice_indicator.setStyleSheet(
            'color:#65EFFF;font-size:15px;font-weight:700;'
            'background:rgba(10,35,65,175);'
            'border:1px solid #236C91;border-radius:14px;'
        )
        self.voice_indicator.hide()
        main.addWidget(self.voice_indicator)

        self.voice_phase=''
        self.voice_frame=0
        self.voice_timer=QTimer(self)
        self.voice_timer.timeout.connect(self.animate_voice)

        self.status=qlabel('● READY  •  SET TV IP, THEN TEST TV',10,CYAN,True);main.addWidget(self.status)
        main.addWidget(qlabel('V7h PREMIUM - Native Google TV controls - Direct tuning retained',9,MUTED))
        self.backdrop.setGeometry(self.rect())
        self.backdrop.lower()
        QTimer.singleShot(150,self.now)
        self.voice_controller=VoiceController(
            host=self.host.text().strip(),
            credentials_folder=HERE.parent/'V5_Remote_Pairing',
            status_callback=self.bridge.status.emit,
        )
        QTimer.singleShot(500,self.voice_controller.start)

        self.epg_path = DATA / 'youtube_tv_epg_7day.json'
        self.epg_signature = self.epg_path.stat().st_mtime_ns
        self.last_user_activity = datetime.now().timestamp()
        self.epg_timer = QTimer(self)
        self.epg_timer.timeout.connect(self.check_epg_reload)
        self.epg_timer.start(30000)

        self.tv_playback_busy = False
        self.bridge.tv_playback.connect(self.update_tv_now_label)
        self.tv_playback_timer = QTimer(self)
        self.tv_playback_timer.timeout.connect(self.poll_tv_playback)
        self.tv_playback_timer.start(5000)
        QTimer.singleShot(1000, self.poll_tv_playback)
        self.universal_playback_busy = False
        self.bridge.universal_playback.connect(self.update_universal_now_label)
        self.universal_playback_timer = QTimer(self)
        self.universal_playback_timer.timeout.connect(self.poll_universal_playback)
        self.universal_playback_timer.start(5000)
        QTimer.singleShot(1500, self.poll_universal_playback)

        # Experimental artwork companion; tuning remains on port 8767.
        self.live_artwork_busy = False
        self.live_artwork_hash = None
        self.live_artwork_enabled = True
        self.bridge.live_artwork.connect(self.receive_live_artwork)
        self.live_artwork_timer = QTimer(self)
        self.live_artwork_timer.timeout.connect(self.poll_live_artwork)
        self.live_artwork_timer.start(3000)
        QTimer.singleShot(2000, self.poll_live_artwork)

    def poll_live_artwork(self):
        if self.live_artwork_busy:
            return
        host = self.host.text().strip()
        if not re.fullmatch(r"[a-zA-Z0-9.:-]+", host):
            return
        self.live_artwork_busy = True

        def worker():
            result = None
            try:
                with urllib.request.urlopen(
                    f"http://{host}:8777/artwork", timeout=3
                ) as response:
                    if response.status == 200:
                        data = response.read(3000000)
                        if data.startswith(b"\x89PNG\r\n\x1a\n"):
                            result = data
            except Exception:
                pass
            self.bridge.live_artwork.emit(result)

        threading.Thread(target=worker, daemon=True).start()

    def receive_live_artwork(self, data):
        self.live_artwork_busy = False
        if not data or not self.live_artwork_enabled:
            return
        digest = hashlib.sha256(data).hexdigest()
        if digest == self.live_artwork_hash:
            return
        if self.hero.set_live_artwork(data):
            self.live_artwork_hash = digest

    def poll_tv_playback(self):
        if self.tv_playback_busy:
            return

        host = self.host.text().strip()
        if not re.fullmatch(r'[a-zA-Z0-9.:-]+', host):
            self.tv_now_label.setText('ON YOUR TV NOW  •  INVALID TV ADDRESS')
            return

        self.tv_playback_busy = True

        def worker():
            try:
                with urllib.request.urlopen(
                    f'http://{host}:8767/status', timeout=2
                ) as response:
                    status = json.load(response)
                self.bridge.tv_playback.emit(status)
            except Exception:
                self.bridge.tv_playback.emit(None)

        threading.Thread(target=worker, daemon=True).start()

    def update_tv_now_label(self, status):
        self.tv_playback_busy = False

        if not isinstance(status, dict):
            self.tv_now_label.setText('ON YOUR TV NOW  •  UNAVAILABLE')
            return

        channel = status.get('channel')
        program = status.get('program')
        state = status.get('playbackState')
        age = status.get('ageMs')

        if not (
            isinstance(channel, str)
            and channel.strip()
            and state in (2, 3)
            and isinstance(age, (int, float))
            and age >= 0
        ):
            self.tv_now_label.setText('ON YOUR TV NOW  •  STATUS UNAVAILABLE')
            return

        prefix = ('PAUSED' if state == 2 else 'ON YOUR TV NOW') if age <= 60000 else 'LAST CONFIRMED'
        display = f'{prefix}  •  {channel.strip()}'
        if isinstance(program, str) and program.strip():
            display += f' — {program.strip()}'

        self.tv_now_label.setText(display)
        self.tv_now_label.setToolTip(
            f'Actual TV playback; status age {age / 1000:.1f} seconds'
        )

    def poll_universal_playback(self):
        if self.universal_playback_busy:
            return

        host = self.host.text().strip()
        if not re.fullmatch(r'[a-zA-Z0-9.:-]+', host):
            self.universal_now_label.setText('STREAMING NOW  -  INVALID TV ADDRESS')
            return

        self.universal_playback_busy = True

        def worker():
            try:
                with urllib.request.urlopen(
                    f'http://{host}:8768/status', timeout=2
                ) as response:
                    status = json.load(response)
                self.bridge.universal_playback.emit(status)
            except Exception:
                self.bridge.universal_playback.emit(None)

        threading.Thread(target=worker, daemon=True).start()

    def update_universal_now_label(self, status):
        self.universal_playback_busy = False

        if not isinstance(status, dict):
            self.tv_now_label.show()
            self.universal_now_label.setText('STREAMING NOW  -  COMPANION UNAVAILABLE')
            return

        package = status.get('appPackage')
        program = status.get('program')
        state = status.get('playbackState')
        age = status.get('ageMs')

        if not package or state not in (2, 3):
            self.tv_now_label.hide()
            self.universal_now_label.setText('STREAMING NOW  -  IDLE')
            return

        app_names = {
            'com.google.android.youtube.tvunplugged': 'YouTube TV',
            'com.google.android.youtube.tv': 'YouTube',
            'com.disney.disneyplus': 'Disney+',
            'com.netflix.ninja': 'Netflix',
            'com.amazon.amazonvideo.livingroom': 'Prime Video',
        }

        self.tv_now_label.hide()
        app = app_names.get(package, package)
        playback = 'PAUSED' if state == 2 else 'PLAYING'

        display = f'{app}  -  {playback}'

        if isinstance(program, str) and program.strip():
            display += f'  -  {program.strip()}'

        if isinstance(age, (int, float)) and age > 60000:
            display = 'LAST CONFIRMED  -  ' + display

        self.universal_now_label.setText(display)
        self.universal_now_label.setToolTip(
            f'App: {package}; playback state: {state}; age: {age} ms'
        )
    def mousePressEvent(self, event):
        self.last_user_activity = datetime.now().timestamp()
        super().mousePressEvent(event)

    def keyPressEvent(self, event):
        self.last_user_activity = datetime.now().timestamp()
        super().keyPressEvent(event)

    def check_epg_reload(self):
        global guide, channels

        try:
            signature = self.epg_path.stat().st_mtime_ns

            if signature == self.epg_signature:
                return

            if datetime.now().timestamp() - self.last_user_activity < 60:
                return

            with self.epg_path.open(encoding='utf-8-sig') as f:
                new_guide = json.load(f)

            new_channels = new_guide.get('channels', [])

            if len(new_channels) < 150:
                self.set_status('EPG RELOAD SKIPPED - INVALID GUIDE')
                return

            old_guide, old_channels = guide, channels
            guide, channels = new_guide, new_channels

            try:
                self.rebuild_epg_widgets()
                if self.featured_channel_name:
                    self.update_featured(
                        self.featured_channel_name,
                        self.featured_station_id
                    )
            except Exception:
                guide, channels = old_guide, old_channels
                raise

            self.epg_signature = signature
            self.set_status(
                f'EPG UPDATED - {len(channels)} CHANNELS'
            )

        except Exception as exc:
            self.set_status(
                'EPG RELOAD ERROR - ' + str(exc)[:90]
            )

    def refresh_channel_metadata(self):
        CHANNEL_METADATA.reload_manifest()
        resolved = sum(
            1 for _, tile in self.rows
            if tile.refresh_logo()
        )
        self.set_status(
            f'CHANNEL LOGOS REFRESHED - {resolved}/{len(self.rows)}'
        )
        return resolved

    def rebuild_epg_widgets(self):
        vertical = self.outer.verticalScrollBar().value()
        horizontal = self.guide_scroll.horizontalScrollBar().value()

        # Build the replacement timeline separately.
        new_body = QWidget()
        new_layout = QVBoxLayout(new_body)
        new_layout.setContentsMargins(0, 0, 0, 0)
        new_layout.setSpacing(5)

        new_rows = []
        nowms = int(datetime.now().timestamp() * 1000)
        card_count = 0

        self.epg_origin_ms = epg_time_origin(nowms)
        new_layout.addWidget(build_epg_ruler(self.epg_origin_ms))

        for c in channels:
            name = c['channel']
            station_id = c.get('stationId')

            strip, constructed = build_aligned_program_strip(
                c, self.epg_origin_ms, self.select_program
            )
            new_layout.addWidget(strip)
            card_count += constructed
            new_rows.append((name, station_id))
        new_layout.addStretch()
        new_layout.activate()
        new_body.adjustSize()
        new_body.setFixedSize(new_body.sizeHint())

        if card_count < 100:
            new_body.deleteLater()
            raise RuntimeError(
                f'Only {card_count} program cards constructed'
            )

        # Replace the timeline as a single widget.
        self.guide_scroll.setWidget(new_body)
        self.timeline_body = new_body
        self.timeline_l = new_layout

        # Rebuild channel tiles in their original order.
        while self.left_l.count():
            item = self.left_l.takeAt(0)
            widget = item.widget()
            if widget:
                widget.deleteLater()

        self.rows = []
        self.left_l.addSpacing(28)

        for name, station_id in new_rows:
            tile = ChannelTile(name)
            tile.clicked.connect(
                lambda selected_name, sid=station_id:
                self.tune(selected_name, sid)
            )
            self.left_l.addWidget(tile)
            self.rows.append((name, tile))

        self.left_l.addStretch()

        QTimer.singleShot(
            100,
            lambda: (
                self.outer.verticalScrollBar().setValue(vertical),
                self.guide_scroll.horizontalScrollBar().setValue(horizontal)
            )
        )

        return card_count
    def send_native_key(self, key):
        self.voice_controller.send_remote_key(key)
    def activate_voice(self):
        self.voice_controller.activate_voice()

    def toggle_motion(self):
        self.backdrop.animated=not self.backdrop.animated
        self.motion_button.setText('MOTION: ON' if self.backdrop.animated else 'MOTION: OFF')
        self.backdrop.update()
    def resizeEvent(self,event):
        self.backdrop.setGeometry(self.rect())
        self.backdrop.lower()
        super().resizeEvent(event)
    def animate_voice(self):
        self.voice_frame += 1
        heights = [2,4,6,9,12,9,6,4,2]
        bars = []
        for i,h in enumerate(heights):
            level = max(1, h + int(3*math.sin(self.voice_frame*.55+i*.8)))
            bars.append('▮'*max(1,level//3))
        self.voice_indicator.setText(
            '  '.join(bars) + '    ' + self.voice_phase
        )

    def set_status(self,msg):
        self.status.setText('• '+msg)
        if msg in ('STARTING MICROPHONE','SPEAK NOW'):
            self.voice_phase = 'LISTENING'
            self.voice_indicator.show()
            self.voice_timer.start(90)
        elif msg == 'PROCESSING VOICE COMMAND':
            self.voice_phase = 'PROCESSING'
            self.voice_indicator.show()
            self.voice_timer.start(160)
        elif msg == 'VOICE SESSION COMPLETE':
            self.voice_timer.stop()
            self.voice_indicator.setText('✓  VOICE COMMAND COMPLETE')
            QTimer.singleShot(2500,self.voice_indicator.hide)
        elif msg.startswith('VOICE ERROR'):
            self.voice_timer.stop()
            self.voice_indicator.setText('MICROPHONE ERROR')
            self.voice_indicator.show()

    def now(self):self.guide_scroll.horizontalScrollBar().setValue(0)
    def find(self):
        query=self.search.text().strip().casefold()
        for i,(name,tile) in enumerate(self.rows):
            if query and query in name.casefold():
                self.outer.verticalScrollBar().setValue(tile.y());self.set_status('FOUND  •  '+name);return
        self.set_status('NO CHANNEL MATCH' if query else 'TYPE A CHANNEL NAME')
    def launch_streaming_app(self, app):
        """Launch an allowlisted streaming app through port 8769."""
        allowed = {
            'youtubetv': 'YouTube TV',
            'youtube': 'YouTube',
            'netflix': 'Netflix',
            'disneyplus': 'Disney+',
            'primevideo': 'Prime Video',
            'hulu': 'Hulu',
        }

        if app not in allowed:
            self.set_status('UNKNOWN STREAMING APP')
            return

        host = self.host.text().strip()

        if not re.fullmatch(r'[a-zA-Z0-9.:-]+', host):
            self.set_status('INVALID TV IP / HOST')
            return

        label = allowed[app]
        self.set_status('OPENING  -  ' + label)

        def worker():
            try:
                url = f'http://{host}:8769/launch-app/{app}'
                with urllib.request.urlopen(url, timeout=5) as response:
                    code = response.status

                if code == 202:
                    message = 'APP LAUNCH REQUESTED  -  ' + label
                else:
                    message = f'UNEXPECTED HTTP {code}  -  {label}'

            except Exception as exc:
                message = (
                    'APP LAUNCH FAILED  -  '
                    + type(exc).__name__
                    + ': '
                    + str(exc)[:75]
                )

            self.bridge.status.emit(message)

        threading.Thread(target=worker, daemon=True).start()
    def _request(self,path,label):
        host=self.host.text().strip()
        if not re.fullmatch(r'[a-zA-Z0-9.:-]+',host):self.set_status('INVALID TV IP / HOST');return
        self.set_status('SENDING  •  '+label)
        def worker():
            try:
                with urllib.request.urlopen(f'http://{host}:8767{path}',timeout=5) as response:
                    code=response.status
                    if path.startswith('/tune-direct/'):
                        message=f'TUNE REQUEST ACCEPTED (HTTP {code})  •  {label}' if code==202 else f'UNEXPECTED HTTP {code}  •  {label}'
                    else:message=f'TV REACHABLE  •  HTTP {code}  •  {label}'
            except urllib.error.HTTPError as e:
                message=f'TV RESPONDED HTTP {e.code}  •  {label}'
            except Exception as e:
                message=f'CONNECTION FAILED  •  {type(e).__name__}: {str(e)[:75]}'
            self.bridge.status.emit(message)
        threading.Thread(target=worker,daemon=True).start()
    def select_program(self, program, channel_name, station_id=None):
        """Select a guide program and tune its channel over Wi-Fi."""
        # STEP1149A: Reconnect EPG selection to existing tuning.
        self.tune(channel_name, station_id)
        # Keep guide selection visually distinct from live broadcasts.
        selected_cell = self.sender()
        if isinstance(selected_cell, ProgramCard):
            previous_cell = getattr(self, "_selected_epg_cell", None)
            if previous_cell is not None and previous_cell is not selected_cell:
                original = getattr(previous_cell, "_original_epg_style", None)
                if original is not None:
                    previous_cell.setStyleSheet(original)
                previous_cell.is_selected = False

            if not hasattr(selected_cell, "_original_epg_style"):
                selected_cell._original_epg_style = selected_cell.styleSheet()

            selected_cell.is_selected = True
            selected_style = re.sub(
                r"border:1px solid #[0-9A-Fa-f]{6}",
                "border:3px solid #40DDF4",
                selected_cell._original_epg_style,
                count=1
            )
            selected_cell.setStyleSheet(selected_style)
            self._selected_epg_cell = selected_cell
        selected_sender = self.sender()
        selected_title = str(program.get("title") or "Unknown")
        sender_type = type(selected_sender).__name__ if selected_sender is not None else "None"
        selected_flag = getattr(selected_sender, "is_selected", None)
        selected_border = selected_sender.styleSheet() if selected_sender is not None and hasattr(selected_sender, "styleSheet") else ""
        print(
            f"[EPG CLICK] channel={channel_name!r} | "
            f"program={selected_title!r} | "
            f"sender={sender_type} | "
            f"selected={selected_flag} | "
            f"cyan_3px={'border:3px solid #40DDF4' in selected_border}",
            flush=True
        )
        self.last_user_activity = datetime.now().timestamp()
        self.live_artwork_enabled = False

        # Register the selection even if the image has not downloaded yet.
        # The existing five-second timer will detect new artwork.
        self.hero.set_artwork(selected_title)

        while self.hero_layout.count():
            item = self.hero_layout.takeAt(0)
            widget = item.widget()
            if widget:
                widget.deleteLater()

        populate_cinematic_preview(
            self.hero_layout, program, channel_name
        )

        self.set_status(
            'SELECTED PROGRAM  -  ' +
            str(program.get('title') or 'Program')
        )
    def update_featured(self, channel_name, station_id=None):
        """Update cinematic preview from the selected channel's EPG."""
        now_ms = int(datetime.now().timestamp() * 1000)

        entry = next(
            (c for c in channels
             if station_id and c.get('stationId') == station_id),
            None
        )
        if entry is None:
            entry = next(
                (c for c in channels
                 if c.get('channel', '').casefold() == channel_name.casefold()),
                None
            )

        program = None
        if entry:
            program = next(
                (p for p in entry.get('programs', [])
                 if p.get('startTimeMs', 0) <= now_ms < p.get('endTimeMs', 0)),
                None
            )

        self.hero.set_artwork(
            program.get('title', '') if program else ''
        )

        while self.hero_layout.count():
            item = self.hero_layout.takeAt(0)
            widget = item.widget()
            if widget:
                widget.deleteLater()

        populate_cinematic_preview(
            self.hero_layout, program, channel_name
        )
    def tune(self,name,station_id=None):
        if name.strip().casefold() == 'mpt':
            video_id = MPT_FEED_IDS.get(station_id)
            if not video_id:
                self.set_status('MPT TUNING BLOCKED - UNKNOWN STATION')
                return
        else:
            video_id = ids.get(name.strip().casefold())
        if not video_id:
            self.set_status('NO TUNING ID - '+name)
            return
        self.featured_channel_name = name
        self.featured_station_id = station_id
        self.live_artwork_enabled = True
        self.live_artwork_hash = None
        # Refresh after the TV has had time to change channels.
        QTimer.singleShot(1800, self.poll_live_artwork)
        self.update_featured(name,station_id)
        self.playback_aware_tune(name,video_id)

    def playback_aware_tune(self,name,video_id):
        host=self.host.text().strip()

        if not re.fullmatch(r'[a-zA-Z0-9.:-]+',host):
            self.set_status('INVALID TV IP / HOST')
            return

        self.set_status('CHECKING LIVE PLAYBACK - '+name)

        def worker():
            try:
                import json

                with urllib.request.urlopen(
                    f'http://{host}:8767/status',
                    timeout=3
                ) as response:
                    status=json.load(response)

                current=status.get('channel')
                playback=status.get('playbackState')
                age=status.get('ageMs')

                playback_known = (
                    isinstance(current,str)
                    and current.strip()
                    and playback == 3
                    and isinstance(age,(int,float))
                    and age >= 0
                )

                if not playback_known:
                    self.bridge.status.emit(
                        'PLAYBACK UNKNOWN - SENDING DIRECT TUNE - '+name
                    )
                    with urllib.request.urlopen(
                        f'http://{host}:8767/tune-direct/{video_id}',
                        timeout=5
                    ) as response:
                        code=response.status
                    self.bridge.status.emit(
                        f'TUNE REQUEST ACCEPTED (HTTP {code}) - {name}'
                    )
                    return

                if name.strip().casefold() == 'mpt':
                    if current.strip().casefold() == 'mpt':
                        active_station = identify_mpt_feed(
                            status.get('program'),
                            int(datetime.now().timestamp() * 1000)
                        )
                        selected_station = next(
                            (station for station, tuning_id in MPT_FEED_IDS.items()
                             if tuning_id == video_id),
                            None
                        )
                        if active_station is None or selected_station is None:
                            self.bridge.status.emit(
                                'MPT TUNING BLOCKED - ACTIVE FEED UNKNOWN'
                            )
                            return
                        if active_station == selected_station:
                            self.bridge.status.emit(
                                'ALREADY PLAYING - NO RETUNE - MPT'
                            )
                            return
                elif current.strip().casefold() == name.strip().casefold():
                    self.bridge.status.emit(
                        'ALREADY PLAYING - NO RETUNE - '+name
                    )
                    return

                self.bridge.status.emit('SENDING TUNE - '+name)

                with urllib.request.urlopen(
                    f'http://{host}:8767/tune-direct/{video_id}',
                    timeout=5
                ) as response:
                    code=response.status

                self.bridge.status.emit(
                    f'TUNE REQUEST ACCEPTED (HTTP {code}) - {name}'
                )

            except Exception as exc:
                self.bridge.status.emit(
                    'TUNING BLOCKED OR FAILED - '+name+
                    ' - '+str(exc)
                )

        threading.Thread(target=worker,daemon=True).start()

    def test_tv(self):
        # Unified companion on port 8767 provides /status.
        self._request('/status','CONNECTIVITY TEST')

if __name__=='__main__':
    app=QApplication(sys.argv)
    window=Main();window.show()
    sys.exit(app.exec())
