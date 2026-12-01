"""Local photographic Christmas assets and a short hinged advent-door reveal."""
import json
import math
from .theme_assets import verify_png

class ChristmasPhoto:
    def __init__(self, root=None):
        self.root=root or __file__.replace(chr(92),'/').rsplit('/',1)[0]+'/assets/christmas'
        self.entries={};self.checked=set()
        try:
            with open(self.root+'/manifest.json') as f:self.entries=json.load(f)
        except (OSError,ValueError):pass

    def image(self, ctx, name, x=-120,y=-120,w=240,h=240):
        if name not in self.entries:return False
        path=self.root+'/'+name+'.png'
        try:
            if name not in self.checked:
                if not verify_png(path,self.entries[name]):return False
                self.checked.add(name)
            ctx.image(path,x,y,w,h)
            return True
        except (OSError,ValueError,MemoryError,AttributeError,TypeError):return False

    def draw(self,ctx,page,day,age):
        if page!='advent':return self.image(ctx,'background')
        if not self.image(ctx,'calendar'):return False
        from .theme_art import _text,_panel
        day=day if type(day) is int and 1<=day<=24 else 1
        # Today's single large door, centred on the photographic village.
        x,y,size=-76,-76,152
        _panel(ctx,x-5,y-5,size+10,size+10,(.14,.07,.025),2)
        name='day%02d'%day
        if name not in self.entries:name='santa' if day%2 else 'rabbit'
        self.image(ctx,name,x,y,size,size)
        t=max(0,min(1,(age-650)/1900))
        ease=t*t*(3-2*t)
        flap=max(0,int(size*math.cos(ease*math.pi/2)))
        if flap:
            # Scaling the printed card horizontally simulates its left hinge.
            self.image(ctx,'door',x,y,flap,size)
            ctx.rgb(.83,.70,.44).rectangle(x,y,flap,size).stroke()
            if flap>28:_text(ctx,str(day),x+flap/2,y+size/2,30,flap-4,(1,.97,.84),18)
        if not flap:_text(ctx,str(day),0,-102,17,50,(1,.91,.61),12)
        return True
