"""Gentle Christmas lights, respecting each configured brightness."""
import math
COLOURS=((255,35,45),(35,230,100),(255,190,60),(90,135,255))
def lights(now, count, brightness):
    level=max(0,min(1,brightness))
    return [tuple(int(c*level*(.55+.45*(.5+.5*math.sin(now/1500+i*1.7))))
                  for c in COLOURS[i%len(COLOURS)]) for i in range(count)]
