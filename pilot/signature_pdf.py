from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape
from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.colors import HexColor, white
from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing
from reportlab.graphics import renderPDF
from reportlab.platypus import Paragraph
from reportlab.lib.styles import ParagraphStyle

W,H=landscape(A4)
NAVY=HexColor('#092D40'); GOLD=HexColor('#AA8951'); INK=HexColor('#344F5D'); LINE=HexColor('#D7E2E6')
ORIGIN='https://rep-admin-staging-z0zd.onrender.com'

def generate(snapshot,code):
    out=BytesIO(); c=canvas.Canvas(out,pagesize=(W,H))
    c.setTitle('REP Signature | Modelo sin validez documental')
    def t(x,y,s,z=10,f='Helvetica',color=NAVY,align='left'):
        c.setFillColor(color); c.setFont(f,z)
        {'left':c.drawString,'center':c.drawCentredString,'right':c.drawRightString}[align](x,y,str(s))
    def rule(x,y,x2,color=LINE):
        c.setStrokeColor(color); c.setLineWidth(.65); c.line(x,y,x2,y)
    def field(s,x,y,w,h=19,z=11,center=False,font='Helvetica'):
        s=str(s)
        style=ParagraphStyle('field',fontName=font,fontSize=z,leading=z*1.15,textColor=NAVY,alignment=1 if center else 0,splitLongWords=1)
        p=Paragraph(escape(s).replace('\n','<br/>'),style)
        _,ph=p.wrap(w,h)
        while ph>h and style.fontSize>7:
            style.fontSize-=.5; style.leading=style.fontSize*1.15
            p=Paragraph(escape(s).replace('\n','<br/>'),style); _,ph=p.wrap(w,h)
        if ph>h: raise ValueError('Certificate field exceeds layout capacity')
        p.drawOn(c,x,y+(h-ph)/2)
    def label(s,v,x,y,w):
        t(x,y+23,s,8,'Helvetica-Bold',INK); field(v,x,y,w)
    def base(page):
        c.setFillColor(white); c.rect(0,0,W,H,fill=1,stroke=0)
        c.setFillColor(NAVY); c.rect(0,0,14,H,fill=1,stroke=0)
        c.setFillColor(GOLD); c.rect(14,0,3,H,fill=1,stroke=0)
        c.setStrokeColor(LINE); c.setLineWidth(.6); c.rect(30,25,W-56,H-50,fill=0)
        t(48,13,'REP / MODELO SIN VALIDEZ DOCUMENTAL',7,'Helvetica-Bold',INK)
        t(W-42,13,str(page),7,align='right')
    def logo(x,y,w,h):
        c.drawImage(str(Path(__file__).resolve().parent/'logo-rep.png'),x,y,w,h,preserveAspectRatio=True,anchor='c',mask='auto')
    def fmt(s):
        from datetime import date
        return date.fromisoformat(s).strftime('%d/%m/%Y')
    s=snapshot
    base(1); logo(51,472,105,97)
    t(103,461,'INSTITUTO DE CAPACITACIÓN',6.5,'Helvetica-Bold',INK,'center')
    t(W-47,548,'RED ECUATORIANA DE PSICÓLOGOS',9,'Helvetica-Bold',NAVY,'right')
    t(W-47,532,'CERTIFICACIÓN INSTITUCIONAL',8,align='right')
    rule(183,512,W-47,GOLD)
    t(W/2+8,462,'Certificado',49,'Times-Roman',NAVY,'center')
    t(W/2+8,440,'D E  A P R O B A C I Ó N  A C A D É M I C A',11,'Helvetica-Bold',GOLD,'center')
    t(W/2+8,414,'La Red Ecuatoriana de Psicólogos certifica que',12,'Times-Italic',INK,'center')
    field(s['name'],85,369,W-154,35,30,True,'Times-Bold')
    t(W/2+8,350,'IDENTIFICACIÓN NO RECOPILADA EN EL PILOTO',8,'Helvetica-Bold',INK,'center')
    t(W/2+8,320,'Ha cumplido satisfactoriamente los requisitos académicos de la formación',12,'Times-Italic',INK,'center')
    field(s['title'],65,278,W-114,33,23,True,'Times-Bold')
    rule(65,265,W-49,GOLD)
    for i,(k,v) in enumerate([('FECHA DE INICIO',fmt(s['start'])),('FECHA DE FINALIZACIÓN',fmt(s['end'])),('HORAS ACADÉMICAS',s['hours']),('MODALIDAD',s['modality'])]): label(k,v,65+i*185,228,169)
    for i,(k,v) in enumerate([('FECHA DE EMISIÓN',fmt(s['issued'])),('RESULTADO ACADÉMICO',str(s['score'])+'%'),('CÓDIGO ÚNICO',code)]): label(k,v,65+i*247,185,229)
    rule(65,170,W-49); rule(W/2-120,92,W/2+136,GOLD)
    t(W/2+8,75,'Mgs. Marcos Ortiz R.',13,'Times-Bold',NAVY,'center')
    t(W/2+8,60,'Director de la Red Ecuatoriana de Psicólogos',9,color=INK,align='center')
    t(W/2+8,46,'Firma pendiente de autorización',7,color=INK,align='center')
    qr=QrCodeWidget(ORIGIN+'/certificacion/validar/'+code)
    x0,y0,x1,y1=qr.getBounds(); scale=66/(x1-x0)
    d=Drawing(66,66,transform=[scale,0,0,scale,-x0*scale,-y0*scale]); d.add(qr)
    renderPDF.draw(d,c,707,72)
    t(740,59,'Validación privada',7,color=INK,align='center')
    t(65,46,'Quito, Ecuador / Formación académica',8,color=INK)
    c.showPage(); base(2)
    logo(53,489,80,72); t(93,479,'INSTITUTO DE CAPACITACIÓN',5.5,'Helvetica-Bold',INK,'center')
    t(160,540,'Anexo académico',34,'Times-Roman'); t(162,519,'Información verificable de la capacitación',11,color=INK); rule(160,506,W-48,GOLD)
    label('PARTICIPANTE',s['name'],52,445,473); label('CÓDIGO DEL CERTIFICADO',code,542,445,250)
    label('ENTIDAD EMISORA / RAZÓN SOCIAL','Red Ecuatoriana de Psicólogos (piloto)',52,400,473); label('RUC VERIFICADO','Pendiente de validación',542,400,250)
    label('CONTACTO INSTITUCIONAL','redecuadorpsicologos@gmail.com',52,355,473); label('LUGAR DE EMISIÓN','Quito, Ecuador',542,355,250)
    c.setFillColor(NAVY); c.rect(52,319,740,24,fill=1,stroke=0); t(64,327,'CONTENIDO ACADÉMICO / MÓDULOS',9,'Helvetica-Bold',white); t(644,327,'HORAS POR MÓDULO',9,'Helvetica-Bold',white)
    # Do not silently truncate. Long annex content is placed on continuation pages.
    def lines(value,width,z):
        from reportlab.lib.utils import simpleSplit
        return [line for part in str(value).splitlines() for line in simpleSplit(part,'Helvetica',z,width)]
    syllabus=lines(s['syllabus'],560,10); competencies=lines(s['competencies'],728,10)
    for i,line in enumerate(syllabus[:10]): t(56,303-i*11,line,10,color=INK)
    field('Sin desglose registrado',638,191,154,125,10)
    label('HORAS SINCRÓNICAS','No desglosadas',52,149,240); label('HORAS ASINCRÓNICAS','No desglosadas',302,149,240); label('EVALUACIÓN',str(s['score'])+'%',552,149,240)
    t(52,127,'COMPETENCIAS Y RESULTADOS DE APRENDIZAJE',9,'Helvetica-Bold')
    for i,line in enumerate(competencies[:5]): t(56,110-i*11,line,10,color=INK)
    t(52,42,'La valoración depende de las bases de cada convocatoria. Modelo sin firma ni validez documental.',8,color=INK)
    c.showPage()
    page=3
    for heading,rest in [('Contenido académico (continuación)',syllabus[10:]),('Competencias (continuación)',competencies[5:])]:
        for offset in range(0,len(rest),38):
            base(page); t(52,535,heading,25,'Times-Roman')
            for i,line in enumerate(rest[offset:offset+38]): t(56,505-i*12,line,10,color=INK)
            c.showPage(); page+=1
    c.save(); return out.getvalue()
