"""Gentle Christmas lights, respecting each configured brightness."""
import math
COLOURS=((255,35,45),(35,230,100),(255,190,60),(90,135,255))
def lights(now, count, brightness):
    """Slow colour drift, fairy twinkles, aurora waves and wandering glows.

    Modes last 45 seconds with an eight-second crossfade. No hard cuts,
    full-ring flashes or dark-to-full jumps; saved brightness is the ceiling.
    """
    level=max(0,min(1,brightness));mode=int(now//45000)%3
    transition=max(0,min(1,(now%45000-37000)/8000))
    blend=transition*transition*(3-2*transition)
    def glow(which,i):
        if which==0:return .45+.55*(.5+.5*math.sin(now/3800+i*2.399))**6
        if which==1:return .70+.25*math.sin(now/6000+i*.6)
        return .45+.55*(.5+.5*math.sin(i*.6-now/6500))**5
    result=[]
    for i in range(count):
        phase=now/18000+i*.27;index=int(phase);mix=phase-index
        left,right=COLOURS[index%4],COLOURS[(index+1)%4]
        intensity=(1-blend)*glow(mode,i)+blend*glow((mode+1)%3,i)
        result.append(tuple(int((a+(b-a)*mix)*level*intensity) for a,b in zip(left,right)))
    return result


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
