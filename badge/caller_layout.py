"""Complete caller names fitted to a circular screen; MicroPython compatible."""
import math

def fit_name(value, measure):
    value=' '.join(str(value or '').split())
    for size in range(54,11,-2):
        words=value.split();lines=[];line=''
        for word in words:
            if line and measure(line+' '+word,size)<=202:
                line+=' '+word;continue
            if line:lines.append(line);line=''
            while word and measure(word,size)>202:
                cut=1
                while cut<len(word) and measure(word[:cut+1],size)<=202:cut+=1
                lines.append(word[:cut]);word=word[cut:]
            line=word
        if line:lines.append(line)
        height=size*1.12
        if len(lines)>6 or len(lines)*height>144:continue
        result=[];fits=True
        for i,line in enumerate(lines):
            y=(i-(len(lines)-1)/2)*height-3
            width=min(210,2*math.sqrt(max(0,108**2-(abs(y)+size*.5)**2)))
            if measure(line,size)>width:fits=False;break
            result.append((line,y,width))
        if fits:return size,result
    # Input is bounded to 80 characters by the broker.
    return 12,[(value,0,210)]
