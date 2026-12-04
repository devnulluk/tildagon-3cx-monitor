"""Gentle Christmas lights, respecting each configured brightness."""
import math
COLOURS=((255,35,45),(35,230,100),(255,190,60),(90,135,255))
def lights(now, count, brightness):
    level=max(0,min(1,brightness))
    return [tuple(int(c*level*(.55+.45*(.5+.5*math.sin(now/1500+i*1.7))))
                  for c in COLOURS[i%len(COLOURS)]) for i in range(count)]


def matrix_scene(now, peak, direction=0):
    """Snowfall, a lit fir tree and presents; follows matrix gravity setting."""
    direction=int(direction)%4
    w,h=(18,9) if direction%2==0 else (9,18)
    peak=max(0,min(255,int(peak)));frame=bytearray(w*h)
    def dot(x,y,level):
        if 0<=x<w and 0<=y<h:
            frame[y*w+x]=max(frame[y*w+x],int(peak*level))
    cx=w//2;top=1 if h==9 else 4;bottom=h-3
    # Slow snow, with a dim trailing pixel. No random state or rapid flashing.
    for i in range(7):
        x=(i*7+2)%w;y=(now//700+i*3)%h
        dot(x,y,.32);dot(x,y-1,.08)
    for y in range(top+1,bottom+1):
        half=min((w-3)//2,1+(y-top-1)//2)
        for x in range(cx-half,cx+half+1):
            dot(x,y,.25)
            if (x+y)%3==0:dot(x,y,.50+.28*(.5+.5*math.sin(now/1700+x+y)))
    dot(cx,top,.85);dot(cx-1,top,.4);dot(cx+1,top,.4)
    dot(cx,bottom+1,.45)
    for x0 in (1,w-4):
        for y in (h-2,h-1):
            for x in range(x0,x0+3):dot(x,y,.68 if x==x0+1 else .25)
    result=bytearray(162)
    for y in range(h):
        for x in range(w):
            if direction==1:px,py=17-y,x
            elif direction==2:px,py=17-x,8-y
            elif direction==3:px,py=y,8-x
            else:px,py=x,y
            result[py*18+px]=frame[y*w+x]
    return result
