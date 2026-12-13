"""Tricycle logo artwork, 1000 x 850 RGBA (black on transparent), same
layout as the original: title, handle, MINI, pictogram bottom-left."""
import math, sys
from PIL import Image, ImageDraw, ImageFont

W, H = 1000, 850
BOLD = "/System/Library/Fonts/Supplemental/Verdana Bold.ttf"
img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
d = ImageDraw.Draw(img)
K = (0, 0, 0, 255)

def fit(text, width, start):
    s = start
    while True:
        f = ImageFont.truetype(BOLD, s)
        if d.textbbox((0, 0), text, font=f)[2] <= width: return f
        s -= 2

def text(xy, s, f):
    # place by the ink box's top-left
    b = d.textbbox((0, 0), s, font=f)
    d.text((xy[0] - b[0], xy[1] - b[1]), s, font=f, fill=K)
    return d.textbbox((xy[0] - b[0], xy[1] - b[1]), s, font=f)

t = text((30, 35), "TRICYCLE", fit("TRICYCLE", 940, 200))
h = text((26, t[3] + 38), "@gregdavill", fit("@gregdavill", 700, 130))
text((560, 322), "MINI", ImageFont.truetype(BOLD, 80))

def ring(c, r, w):
    d.ellipse((c[0]-r, c[1]-r, c[0]+r, c[1]+r), outline=K, width=w)
    d.ellipse((c[0]-w*0.9, c[1]-w*0.9, c[0]+w*0.9, c[1]+w*0.9), fill=K)

def bar(a, b, w):
    d.line((a, b), fill=K, width=w)
    for p in (a, b):
        d.ellipse((p[0]-w/2, p[1]-w/2, p[0]+w/2, p[1]+w/2), fill=K)

# Tricycle, side view: big front wheel with pedals, two rear wheels on an
# axle (the far one peeks out behind the near one), frame, seat, bars
S = 26                                   # stroke
front, fr = (560, 690), 135
rear,  rr = (170, 740), 85
rear2 = (235, 740)
ring(rear2, rr, S)                       # far rear wheel
d.ellipse((rear[0]-rr-S/2, rear[1]-rr-S/2, rear[0]+rr+S/2, rear[1]+rr+S/2), fill=(0,0,0,0))
ring(rear, rr, S)                        # near rear wheel
ring(front, fr, S)
head = (520, 470)                        # steering head
bar(rear, (330, 560), S)                 # rear stay up to the seat post
bar((330, 560), head, S)                 # top tube
bar(head, front, S)                      # fork
bar(rear, rear2, S)                      # rear axle
bar((330, 560), (310, 505), S)           # seat post
d.rounded_rectangle((235, 478, 375, 512), radius=16, fill=K)   # seat
bar(head, (490, 395), S)                 # stem
bar((440, 380), (535, 392), S)           # handlebar
# pedal crank through the front hub
a = math.radians(30)
p1 = (front[0] + 60*math.cos(a), front[1] - 60*math.sin(a))
p2 = (front[0] - 60*math.cos(a), front[1] + 60*math.sin(a))
bar(p1, p2, 18)
for p in (p1, p2):
    d.rounded_rectangle((p[0]-26, p[1]-9, p[0]+26, p[1]+9), radius=6, fill=K)

img.save(sys.argv[1])
