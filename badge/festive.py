"""Gentle Christmas lights, respecting each configured brightness."""
import math
COLOURS=((255,35,45),(35,230,100),(255,190,60),(90,135,255))
def lights(now, count, brightness):
    level=max(0,min(1,brightness))
    return [tuple(int(c*level*(.55+.45*(.5+.5*math.sin(now/1500+i*1.7))))
                  for c in COLOURS[i%len(COLOURS)]) for i in range(count)]


def matrix_scene(now, peak, direction=0):
    """Independent, softly blinking random lights; no shapes or scrolling."""
    direction=int(direction)%4
    w,h=(18,9) if direction%2==0 else (9,18)
    peak=max(0,min(255,int(peak)));frame=bytearray(w*h)
    for y in range(h):
        for x in range(w):
            # Stable per-pixel hash gives unrelated phases and speeds, with
            # no abrupt random-frame changes or global flashes.
            seed=((x+1)*1103515245 ^ (y+7)*2654435761)&0xffffffff
            wave=.5+.5*math.sin(now/(650+seed%1700)+(seed%6283)/1000)
            frame[y*w+x]=int(peak*(.08+.92*wave**3))
    result=bytearray(162)
    for y in range(h):
        for x in range(w):
            if direction==1:px,py=17-y,x
            elif direction==2:px,py=17-x,8-y
            elif direction==3:px,py=y,8-x
            else:px,py=x,y
            result[py*18+px]=frame[y*w+x]
    return result
