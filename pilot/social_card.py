from io import BytesIO
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

def generate_card(snapshot, layout='square'):
    if layout not in ('square','landscape'): raise ValueError('Invalid layout')
    w,h=(1080,1080) if layout=='square' else (1200,627)
    im=Image.new('RGB',(w,h),'#092D40')
    d=ImageDraw.Draw(im)
    gold='#D6B577'; white='#FFFFFF'; muted='#D7E2E6'
    def font(size,bold=False):
        candidates=['/usr/share/fonts/truetype/dejavu/DejaVuSans'+('-Bold' if bold else '')+'.ttf','/usr/share/fonts/truetype/liberation2/LiberationSans-'+('Bold' if bold else 'Regular')+'.ttf']
        for path in candidates:
            if Path(path).exists(): return ImageFont.truetype(path,size)
        return ImageFont.load_default(size=size)
    def center(text,y,size,color=white,bold=False,maxwidth=None):
        f=font(size,bold)
        maxwidth=maxwidth or w-100
        words=str(text).split()
        lines=[]; line=''
        for word in words:
            if d.textlength(word,font=f)>maxwidth:
                for ch in word:
                    if line and d.textlength(line+ch,font=f)>maxwidth:
                        lines.append(line); line=''
                    line+=ch
                continue
            candidate=(line+' '+word).strip()
            if line and d.textlength(candidate,font=f)>maxwidth:
                lines.append(line); line=word
            else: line=candidate
        if line: lines.append(line)
        for i,line in enumerate(lines): d.text((w//2,y+i*(size+9)),line,font=f,fill=color,anchor='mt')
        return y+len(lines)*(size+9)
    d.rectangle((20,20,w-20,h-20),outline=gold,width=2)
    logo=Image.open(Path(__file__).resolve().parent/'logo-rep.png').convert('RGBA')
    logo.thumbnail((120,100) if layout=='square' else (80,65))
    im.paste(logo,((w-logo.width)//2,34),logo)
    y=150 if layout=='square' else 110
    y=center('REP | INSTITUTO DE CAPACITACIÓN',y,23,gold,True)
    y=center('LOGRO ACADÉMICO',y+22,48 if layout=='square' else 36,white,True)
    y=center(snapshot['name'],y+25,32 if layout=='square' else 22,white,True)
    y=center(snapshot['title'],y+15,26 if layout=='square' else 20,muted)
    y=center(str(snapshot['hours'])+' horas académicas',y+18,28,gold,True)
    if y>h-100: raise ValueError('Card content exceeds layout')
    center('MODELO DE PRUEBA · SIN VALIDEZ DOCUMENTAL',h-85,17,gold,True)
    center('rep-plataforma.onrender.com',h-52,18,muted)
    out=BytesIO(); im.save(out,format='PNG'); return out.getvalue()
