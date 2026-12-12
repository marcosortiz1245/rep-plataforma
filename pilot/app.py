"""REP Academy: piloto de cuentas y certificaciones. Sin historias clinicas ni cobros."""
import os, re, time, hmac, hashlib, secrets, uuid
from html import escape
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse, FileResponse, JSONResponse
from sqlalchemy import (create_engine, MetaData, Table, Column, String, Integer, Text,
                        ForeignKey, UniqueConstraint, select, insert, update, delete, func, and_)
from sqlalchemy.exc import IntegrityError

ROOT = Path(__file__).parent
PROD = os.getenv('REP_ENV','local') == 'production'
URL = os.getenv('DATABASE_URL','')
if PROD: raise RuntimeError('REP 4.1 es un piloto local aislado; no se permite produccion')
URL = URL or 'sqlite:///'+str(ROOT/'rep-local.db')
if URL.startswith('postgres://'): URL = URL.replace('postgres://','postgresql+psycopg://',1)
if URL.startswith('postgresql://'): URL = URL.replace('postgresql://','postgresql+psycopg://',1)
if PROD and not URL.startswith('postgresql+psycopg://'): raise RuntimeError('Produccion requiere PostgreSQL')
engine=create_engine(URL,pool_pre_ping=True,connect_args={'check_same_thread':False} if URL.startswith('sqlite:') else {})
m=MetaData()
users=Table('rep_users',m,Column('id',String(36),primary_key=True),Column('email',String(254),nullable=False,unique=True),Column('name',String(100),nullable=False),Column('password',String(250),nullable=False),Column('role',String(20),nullable=False),Column('created',Integer,nullable=False))
sessions=Table('rep_sessions',m,Column('token',String(64),primary_key=True),Column('user_id',ForeignKey('rep_users.id'),nullable=False),Column('expires',Integer,nullable=False))
limits=Table('rep_login_attempts',m,Column('id',String(36),primary_key=True),Column('key',String(64),index=True),Column('created',Integer,nullable=False))
courses=Table('rep_courses',m,Column('id',String(36),primary_key=True),Column('title',String(200),nullable=False),Column('kind',String(40),nullable=False),Column('description',Text,nullable=False),Column('hours',Integer,nullable=False),Column('price_cents',Integer,nullable=False),Column('rights',Integer,nullable=False),Column('published',Integer,nullable=False))
lessons=Table('rep_lessons',m,Column('id',String(36),primary_key=True),Column('course_id',ForeignKey('rep_courses.id'),nullable=False),Column('title',String(180),nullable=False),Column('body',Text,nullable=False),Column('link',String(1500),nullable=False),Column('position',Integer,nullable=False))
questions=Table('rep_questions',m,Column('id',String(36),primary_key=True),Column('course_id',ForeignKey('rep_courses.id'),nullable=False),Column('prompt',Text,nullable=False),Column('a',String(500),nullable=False),Column('b',String(500),nullable=False),Column('c',String(500),nullable=False),Column('correct',String(1),nullable=False))
enroll=Table('rep_enrollments',m,Column('user_id',ForeignKey('rep_users.id'),primary_key=True),Column('course_id',ForeignKey('rep_courses.id'),primary_key=True),Column('created',Integer,nullable=False),Column('score',Integer,nullable=False,default=-1))
progress=Table('rep_progress',m,Column('user_id',ForeignKey('rep_users.id'),primary_key=True),Column('lesson_id',ForeignKey('rep_lessons.id'),primary_key=True),Column('completed',Integer,nullable=False))
certs=Table('rep_certificate_requests',m,Column('id',String(36),primary_key=True),Column('user_id',ForeignKey('rep_users.id'),nullable=False),Column('course_id',ForeignKey('rep_courses.id'),nullable=False),Column('price_cents',Integer,nullable=False),Column('status',String(40),nullable=False),Column('payment_ref',String(100),unique=True),Column('reviewed_by',ForeignKey('rep_users.id')),Column('reviewed_at',Integer),Column('created',Integer,nullable=False),UniqueConstraint('user_id','course_id'))
audit=Table('rep_audit',m,Column('id',String(36),primary_key=True),Column('actor_id',ForeignKey('rep_users.id'),nullable=False),Column('action',String(60),nullable=False),Column('object_id',String(36),nullable=False),Column('created',Integer,nullable=False))
DRAFTS=[('Neuropsicología basada en evidencia','Diplomado'),('Terapia cognitivo-conductual y terapias basadas en evidencia','Seminario'),('Formación ADOS-2 y ADI-R','Curso'),('Digitalización de instrumentos psicológicos','Curso'),('Semana Ecuatoriana de Prevención del Suicidio','Seminario'),('Enfoques y modelos psicoterapéuticos','Seminario')]

def uid(): return str(uuid.uuid4())
def now(): return int(time.time())
def sha(s): return hashlib.sha256(s.encode()).hexdigest()
def esc(s): return escape(str(s or ''),quote=True)
def money(n): return f'${n/100:,.2f}'
def hashpw(p,salt=None):
    salt=salt or secrets.token_hex(16)
    return salt+'$'+hashlib.scrypt(p.encode(),salt=bytes.fromhex(salt),n=16384,r=8,p=1,maxmem=64*1024*1024,dklen=32).hex()
def checkpw(p,stored):
    try: return hmac.compare_digest(hashpw(p,stored.split('$')[0]),stored)
    except (ValueError,TypeError): return False
DUMMY=hashpw(secrets.token_hex(24))
def valid_email(e): return bool(len(e)<=254 and re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',e))
def log(c,actor,action,obj): c.execute(insert(audit).values(id=uid(),actor_id=actor,action=action,object_id=obj,created=now()))

def initialize():
    m.create_all(engine)
    with engine.begin() as c:
        if c.scalar(select(func.count()).select_from(courses))==0:
            c.execute(insert(courses),[dict(id=uid(),title=t,kind=k,description='Programa histórico pendiente de revisión académica, carga horaria, permisos y materiales.',hours=0,price_cents=0,rights=0,published=0) for t,k in DRAFTS])
        email=os.getenv('REP_ADMIN_EMAIL','').strip().lower(); pw=os.getenv('REP_ADMIN_PASSWORD','')
        if email or pw:
            if not valid_email(email) or not email.endswith('.test') or not 12<=len(pw)<=128: raise RuntimeError('Credenciales iniciales de administracion invalidas')
            u=c.execute(select(users).where(users.c.email==email)).mappings().first()
            if u and u['role']!='admin': raise RuntimeError('La cuenta existente no es administradora; no se eleva automaticamente')
            if not u and c.scalar(select(func.count()).select_from(users).where(users.c.role=='admin'))==0:
                c.execute(insert(users).values(id=uid(),email=email,name='Administración REP',password=hashpw(pw),role='admin',created=now()))
@asynccontextmanager
async def lifespan(app):
    import asyncio
    initialize()
    task=asyncio.create_task(rep_core.coach_loop()) if os.getenv('REP_ENV')=='staging' else None
    try:
        yield
    finally:
        if task:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
app=FastAPI(title='REP Academy',docs_url=None,redoc_url=None,openapi_url=None,lifespan=lifespan)

CSS='''*{box-sizing:border-box}body{margin:0;font:16px/1.55 system-ui,-apple-system,sans-serif;color:#0b293e;background:#f1f7fb}a{color:#146b9d}header{background:white;border-bottom:1px solid #d7e6ef}nav,.wrap{max-width:1160px;margin:auto;padding:20px 24px}nav{display:flex;align-items:center;justify-content:space-between;gap:18px;flex-wrap:wrap}nav img{width:190px;max-height:65px;object-fit:contain}nav .links{display:flex;gap:14px;flex-wrap:wrap;align-items:center}nav a{font-weight:650;text-decoration:none}h1{font:700 clamp(34px,5vw,54px)/1.1 Georgia,serif;letter-spacing:-.03em;margin:12px 0 18px}h2,h3{line-height:1.25}p{margin:8px 0 16px}.eyebrow{font-size:12px;letter-spacing:2px;text-transform:uppercase;font-weight:800;color:#146b9d}.banner{background:#d9ebf6;padding:9px 24px;text-align:center;font-size:13px}.hero{border-radius:24px;padding:clamp(24px,5vw,54px);background:linear-gradient(135deg,#123955,#176c95);color:white;margin:14px 0 30px}.hero .eyebrow{color:#a9daee}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,270px),1fr));gap:16px}.tile,form,.panel{background:white;border:1px solid #d6e4ed;border-radius:16px;padding:20px;margin:10px 0;box-shadow:0 3px 12px #173b5510}.tile{margin:0}.btn,button{display:inline-block;border:0;border-radius:9px;background:#146b9d;color:white;padding:12px 17px;font-weight:700;text-decoration:none;cursor:pointer;font-size:15px}.secondary{background:#e4f0f8;color:#123955}.small{font-size:13px;color:#506779}.tag{display:inline-block;background:#e4f0f8;border-radius:999px;padding:4px 10px;font-size:12px;font-weight:700}.error{background:#fff0ed;padding:15px;border-left:4px solid #b23a30}.info{background:#e3f1f9;padding:15px;border-radius:10px}.row{display:flex;gap:12px;align-items:center;flex-wrap:wrap}label{display:block;font-weight:650;margin:10px 0 5px}input:not([type=checkbox]):not([type=radio]),select,textarea{width:100%;border:1px solid #b9cddd;border-radius:8px;padding:11px;font:inherit;background:white;color:#123955}textarea{min-height:100px}form.compact{padding:0;background:none;border:0;box-shadow:none;display:inline-block;margin:4px}form button{margin-top:10px}.narrow{max-width:580px;margin:25px auto}.bar{height:8px;background:#dceaf1;border-radius:20px;overflow:hidden}.bar span{display:block;height:8px;background:#146b9d}.table{overflow-x:auto}table{border-collapse:collapse;width:100%;font-size:14px}td,th{text-align:left;padding:10px;border-bottom:1px solid #dbe8ef}footer{border-top:1px solid #d5e5ed;padding:24px;color:#536a7a;text-align:center;font-size:13px}fieldset{border:1px solid #d7e6ef;border-radius:8px;margin:14px 0;padding:14px}fieldset label{font-weight:400}.sep{margin:26px 0;border-top:1px solid #dbe7ee}@media(max-width:600px){nav,.wrap{padding:15px}nav img{width:155px}nav .links{gap:10px;font-size:14px}}'''
def csrf(req): return '<input type="hidden" name="csrf" value="'+esc(req.state.csrf)+'">'
def form(req,action,body,submit,cls=''):
    return f'<form class="{cls}" method="post" action="{action}">{csrf(req)}{body}<button type="submit">{esc(submit)}</button></form>'
def field(label,name,typ='text',value='',extra='required'):
    return f'<label for="{name}">{esc(label)}</label><input id="{name}" name="{name}" type="{typ}" value="{esc(value)}" {extra}>'
def area(label,name,value='',extra='required'):
    return f'<label for="{name}">{esc(label)}</label><textarea id="{name}" name="{name}" {extra}>{esc(value)}</textarea>'
def link(href,txt,style='btn secondary'): return f'<a class="{style}" href="{esc(href)}">{esc(txt)}</a>'
def page(req,title,body,status=200):
    u=req.state.user; nav='<a href="/">Catálogo</a>'
    if u:
        nav+='<a href="/mi-espacio">Mi espacio</a><a href="/mis-notificaciones">Notificaciones</a><a href="/mis-certificados">Certificados</a><a href="/mi-plan-academico">Mi plan</a><a href="/mi-membresia">Membresía</a><a href="/operaciones">Operaciones</a>'
        if u['role']=='admin': nav+='<a href="/admin">Academy Admin</a><a href="/admin/operaciones">REP Admin</a><a href="/admin/nucleo">REP Core</a><a href="/admin/inscripciones">Inscripciones</a><a href="/admin/certificacion">REP Signature</a>'
        nav+=form(req,'/salir','','Salir','compact')
    else: nav+='<a href="/ingresar">Ingresar</a><a href="/registro">Registro piloto</a>'
    return HTMLResponse(f'<!doctype html><html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex,nofollow"><meta name="theme-color" content="#123955"><title>{esc(title)} · REP Academy</title><style>{CSS}</style></head><body><header><nav><a href="/"><img src="/logo.png" alt="Red Ecuatoriana de Psicólogos"></a><div class="links">{nav}<a href="https://rep-plataforma.onrender.com">Portal REP ↗</a></div></nav></header><div class="banner"><strong>Piloto REP 4.11.</strong> Solo datos sintéticos .test. Sin cobros, citas reales, certificados ni remuneraciones.</div><main class="wrap">{body}</main><footer>REP Academy · Aprende. Ejerce. Crece. · <a href="/privacidad">Información de privacidad del piloto</a></footer></body></html>',status_code=status)
def error(req,message,status=400): return page(req,'Aviso',f'<div class="narrow panel"><h1>Aviso</h1><p class="error">{esc(message)}</p>{link("/","Volver al catálogo")}</div>',status)
def redirect(path): return RedirectResponse(path,status_code=303)
@app.middleware('http')
async def guard(req,call_next):
    c=req.cookies.get('rep_csrf',''); fresh=not re.fullmatch(r'[0-9a-f]{64}',c); req.state.csrf=secrets.token_hex(32) if fresh else c
    req.state.user=None; token=req.cookies.get('rep_session','')
    if re.fullmatch(r'[0-9a-f]{64}',token):
        with engine.connect() as db:
            u=db.execute(select(users).join(sessions,sessions.c.user_id==users.c.id).where(sessions.c.token==sha(token),sessions.c.expires>now())).mappings().first()
            req.state.user=u
    resp=await call_next(req)
    if fresh: resp.set_cookie('rep_csrf',req.state.csrf,httponly=True,secure=PROD,samesite='lax',max_age=86400*7)
    resp.headers['Cache-Control']='no-store'; resp.headers['X-Content-Type-Options']='nosniff'; resp.headers['X-Frame-Options']='DENY'; resp.headers['Referrer-Policy']='no-referrer'; resp.headers['Content-Security-Policy']="default-src 'none'; style-src 'unsafe-inline'; img-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'"
    if PROD: resp.headers['Strict-Transport-Security']='max-age=31536000'
    return resp
@app.exception_handler(HTTPException)
async def http_error(req,exc): return error(req,str(exc.detail),exc.status_code)
async def readform(req):
    if req.headers.get('content-type','').split(';')[0]!='application/x-www-form-urlencoded': raise HTTPException(415,'Formato de formulario no permitido.')
    chunks=[]; size=0
    async for chunk in req.stream():
        size+=len(chunk)
        if size>32768: raise HTTPException(413,'Formulario demasiado grande.')
        chunks.append(chunk)
    try: d={k:v[-1] for k,v in parse_qs(b''.join(chunks).decode('utf-8'),keep_blank_values=True,max_num_fields=200).items()}
    except (UnicodeError,ValueError): raise HTTPException(400,'Formulario inválido.')
    if not hmac.compare_digest(d.get('csrf',''),req.state.csrf): raise HTTPException(403,'Sesión del formulario expirada. Vuelva a cargar la página.')
    return d

def signed(req,admin=False):
    u=req.state.user
    if not u: raise HTTPException(401,'Inicia sesión para continuar.')
    if admin and u['role']!='admin': raise HTTPException(403,'Acceso exclusivo de administración.')
    return u

def throttle(req,email,action):
    # No guardar IP ni correo en la tabla de intentos. El hash no sustituye anonimización.
    key=sha(action+'|'+email); ip=sha(action+'|ip|'+str(req.client.host if req.client else 'unknown')); cutoff=now()-600
    with engine.begin() as db:
        db.execute(delete(limits).where(limits.c.created<cutoff))
        for k,limit in [(key,8),(ip,100)]:
            if db.scalar(select(func.count()).select_from(limits).where(limits.c.key==k,limits.c.created>=cutoff))>=limit: raise HTTPException(429,'Demasiados intentos. Intente más tarde.')
        db.execute(insert(limits),[dict(id=uid(),key=k,created=now()) for k in (key,ip)])
@app.get('/logo.png')
def logo(): return FileResponse(ROOT/'logo-rep.png',media_type='image/png')
@app.get('/healthz')
def health():
    with engine.connect() as c: c.execute(select(1))
    return JSONResponse({'status':'ok','mode':'pilot'})
@app.get('/privacidad')
def privacy(req:Request): return page(req,'Privacidad','<h1>Privacidad del piloto</h1><div class="panel"><p>El piloto registra nombre, correo, contraseña protegida mediante hash no reversible, perfil, matrículas, progreso declarado, resultados de evaluaciones académicas y solicitudes de certificación. No registra pacientes ni historias clínicas. No acepta tarjetas ni comprobantes adjuntos.</p><p>Acceso por invitación. Utilice exclusivamente cuentas de prueba hasta que REP apruebe el aviso legal, los plazos de conservación, la política de datos y el procedimiento de ejercicio de derechos. La prueba no sustituye una política de privacidad de producción.</p></div>')
@app.get('/registro')
def register_page(req:Request):
    if not os.getenv('REP_INVITE_CODE'): return page(req,'Registro','<h1>Registro piloto</h1><div class="info">Registro cerrado hasta que la administración configure una invitación.</div>')
    body=field('Nombre de prueba','name',extra='required maxlength="100"')+field('Correo','email','email',extra='required maxlength="254"')+field('Contraseña (12 caracteres o más)','password','password',extra='required minlength="12" maxlength="128" autocomplete="new-password"')+'<label>Perfil</label><select name="role" required><option value="student">Estudiante</option><option value="professional">Profesional (declarado, no verificado)</option></select>'+field('Código de invitación','invite','password',extra='required maxlength="200"')+'<label><input type="checkbox" name="consent" required> He leído la información del piloto y usaré datos de prueba.</label>'
    return page(req,'Registro','<div class="narrow"><span class="eyebrow">REP Academy</span><h1>Crea tu cuenta</h1><p>Acceso gratuito por invitación durante la prueba.</p>'+form(req,'/registro',body,'Crear cuenta')+'</div>')
@app.post('/registro')
async def register(req:Request):
    d=await readform(req); email=d.get('email','').strip().lower(); throttle(req,email,'register'); code=os.getenv('REP_INVITE_CODE','')
    if not code or not hmac.compare_digest(code,d.get('invite','')): return error(req,'Invitación no válida o registro cerrado.',403)
    name=d.get('name','').strip(); pw=d.get('password',''); role=d.get('role','')
    if not valid_email(email) or not email.endswith('.test') or not 1<=len(name)<=100 or not 12<=len(pw)<=128 or role not in ('student','professional') or d.get('consent')!='on': return error(req,'Revise los datos y requisitos de registro.')
    try:
        with engine.begin() as c:
            userid=uid()
            c.execute(insert(users).values(id=userid,name=name,email=email,password=hashpw(pw),role=role,created=now()))
            rep_core.notify(c,userid,'cuenta',userid,'Bienvenido a REP','Tu cuenta de prueba está registrada.','/mi-espacio')
    except IntegrityError: return error(req,'No se pudo registrar la cuenta. Si ya tiene una, inicie sesión.')
    return redirect('/ingresar')
@app.get('/ingresar')
def login_page(req:Request):
    body=field('Correo','email','email',extra='required maxlength="254" autocomplete="username"')+field('Contraseña','password','password',extra='required maxlength="128" autocomplete="current-password"')
    return page(req,'Ingresar','<div class="narrow"><h1>Mi espacio REP</h1>'+form(req,'/ingresar',body,'Iniciar sesión')+'<p class="small">¿Olvidaste tu contraseña? El piloto todavía no tiene recuperación por correo; contacta a la administración por un canal institucional verificado.</p></div>')
@app.post('/ingresar')
async def login(req:Request):
    d=await readform(req); email=d.get('email','').strip().lower(); pw=d.get('password',''); throttle(req,email,'login')
    with engine.begin() as c:
        u=c.execute(select(users).where(users.c.email==email)).mappings().first()
        if not (len(pw)<=128 and checkpw(pw,u['password'] if u else DUMMY) and u): return error(req,'Correo o contraseña incorrectos.',401)
        token=secrets.token_hex(32); old=req.cookies.get('rep_session','')
        if old: c.execute(delete(sessions).where(sessions.c.token==sha(old)))
        c.execute(delete(sessions).where(sessions.c.expires<now()))
        c.execute(insert(sessions).values(token=sha(token),user_id=u['id'],expires=now()+86400*7))
    resp=redirect('/admin' if u['role']=='admin' else '/mi-espacio');resp.set_cookie('rep_session',token,httponly=True,secure=PROD,samesite='lax',max_age=86400*7);return resp
@app.post('/salir')
async def logout(req:Request):
    await readform(req); token=req.cookies.get('rep_session','')
    with engine.begin() as c: c.execute(delete(sessions).where(sessions.c.token==sha(token)))
    resp=redirect('/');resp.delete_cookie('rep_session',secure=PROD,samesite='lax');return resp

def getcourse(c,cid,public=True):
    row=c.execute(select(courses).where(courses.c.id==cid)).mappings().first()
    if not row or (public and not row['published']): raise HTTPException(404,'Capacitación no disponible.')
    return row

def course_info(c,cid,userid):
    e=c.execute(select(enroll).where(enroll.c.course_id==cid,enroll.c.user_id==userid)).mappings().first()
    ls=c.execute(select(lessons).where(lessons.c.course_id==cid).order_by(lessons.c.position,lessons.c.id)).mappings().all()
    done=set(c.scalars(select(progress.c.lesson_id).join(lessons,progress.c.lesson_id==lessons.c.id).where(progress.c.user_id==userid,lessons.c.course_id==cid)).all())
    return e,ls,done
@app.get('/')
def catalog(req:Request):
    with engine.connect() as c:
        rows=[dict(x, access=rep_core.access_label(c,x['id'])) for x in c.execute(select(courses).where(courses.c.published==1).order_by(courses.c.title)).mappings()]
    hero='<section class="hero"><span class="eyebrow">Campus REP · Formación continua</span><h1>Aprende a tu ritmo.<br>Certifica tus conocimientos.</h1><p>Consulta cursos abiertos, incluidos en membresía y formaciones especiales. La certificación exige cumplir las condiciones de cada programa.</p></section>'
    tiles=''.join(f'<article class="tile"><span class="tag">{esc(x["kind"])}</span><h2>{esc(x["title"])}</h2><p class="small">{x["hours"]} horas académicas · {esc(x["access"])}</p><p>Certificación según condiciones del programa</p>{link("/curso/"+x["id"],"Ver capacitación","btn")}</article>' for x in rows)
    return page(req,'Catálogo',hero+'<h2>Capacitaciones disponibles</h2>'+('<div class="grid">'+tiles+'</div>' if rows else '<div class="panel">Estamos preparando las capacitaciones anteriores para su publicación. Todavía no hay cursos autorizados en el piloto.</div>'))
@app.get('/mi-espacio')
def dashboard(req:Request):
    u=signed(req);out=[]
    with engine.connect() as c:
        cs=c.execute(select(courses,enroll.c.score).join(enroll,enroll.c.course_id==courses.c.id).where(enroll.c.user_id==u['id'],courses.c.published==1)).mappings().all()
        for x in cs:
            _,ls,done=course_info(c,x['id'],u['id']); pct=int(100*len(done)/len(ls)) if ls else 0
            out.append(f'<article class="tile"><h3>{esc(x["title"])}</h3><p>{len(done)} de {len(ls)} actividades declaradas completadas</p><div class="bar"><span style="width:{pct}%"></span></div><p>{link("/curso/"+x["id"],"Continuar","btn")}</p></article>')
        rs=c.execute(select(certs.c.status,courses.c.title,certs.c.price_cents).join(courses,certs.c.course_id==courses.c.id).where(certs.c.user_id==u['id'])).mappings().all()
    requests=''.join(f'<p><strong>{esc(x["title"])}</strong> · {money(x["price_cents"])} · {esc(x["status"].replace("_"," "))}</p>' for x in rs) or '<p>Aún no tienes solicitudes.</p>'
    return page(req,'Mi espacio',f'<span class="eyebrow">Panel personal</span><h1>Hola, {esc(u["name"])}</h1><h2>Mis capacitaciones</h2><div class="grid">'+(''.join(out) or '<div class="panel">Todavía no tienes matrículas. '+link('/','Explorar catálogo')+'</div>')+'</div><h2>Mis solicitudes de certificado</h2><div class="panel">'+requests+'</div>')
@app.get('/curso/{cid}')
def course_page(req:Request,cid:str):
    u=req.state.user
    with engine.connect() as c:
        x=getcourse(c,cid);event_rate=rep_core.event_rate(c,cid);e,ls,done=course_info(c,cid,u['id'] if u else '');access=rep_core.access_label(c,cid);allowed=bool(u and rep_core.entitlement(c,cid,u['id']));policy=rep_core.policy(c,cid);qs=c.scalar(select(func.count()).select_from(questions).where(questions.c.course_id==cid)); cr=c.execute(select(certs).where(certs.c.course_id==cid,certs.c.user_id==u['id'] if u else certs.c.user_id=='')).mappings().first()
    body=f'<span class="eyebrow">{esc(x["kind"])} · Formación asincrónica</span><h1>{esc(x["title"])}</h1><div class="panel"><p>{esc(x["description"])}</p><p>{x["hours"]} horas · {esc(access)} · {"Certificación incluida tras cumplir requisitos y pago total" if policy["cert_included"] else "Certificación opcional "+money(x["price_cents"])}</p></div><h2>Programa</h2>'
    if event_rate:
        body+=link('/inscripcion/'+cid,'Inscripción y tarifas','btn')
    if not e or not allowed:
        body+='<div class="panel">'+(''.join(f'<p>{i+1}. {esc(l["title"])}</p>' for i,l in enumerate(ls)))+'</div>'
        body+=(form(req,'/curso/'+cid+'/matricula','','Inscribirme') if allowed else link('/inscripcion/'+cid if event_rate else '/curso/'+cid+'/pagos','Inscribirme y consultar tarifas' if event_rate else 'Consultar membresía o pagos','btn')) if u else link('/ingresar','Inicia sesión para inscribirte','btn')
    else:
        body+=form(req,'/curso/'+cid+'/iniciar-plan','','Iniciar o consultar mi planificación académica')
        body+=f'<p>Progreso declarado: {len(done)} / {len(ls)} actividades.</p>'
        for l in ls:
            body+=f'<div class="panel"><h3>{esc(l["title"])}</h3><p style="white-space:pre-wrap">{esc(l["body"])}</p>'+(f'<p><a href="{esc(l["link"])}" target="_blank" rel="noopener noreferrer">Abrir material autorizado ↗</a></p>' if l['link'] else '')
            body+=('<span class="tag">Completada</span>' if l['id'] in done else form(req,'/actividad/'+l['id']+'/completar','','Declaro que completé la actividad','compact'))+'</div>'
        ready=bool(ls and len(done)==len(ls));score=e['score']
        body+='<h2>Evaluación académica</h2><div class="panel">'+(f'<p>Mejor resultado: {score}%.</p>' if score>=0 else '')+(link('/curso/'+cid+'/evaluacion','Realizar evaluación','btn') if ready and qs else '<p>Completa todas las actividades para habilitar la evaluación.</p>')+'</div><h2>Certificación opcional</h2><div class="panel">'
        if cr: body+=f'<p>Estado: <strong>{esc(cr["status"].replace("_"," "))}</strong>. No se emite ningún certificado en el piloto.</p>'
        elif ready and score>=70: body+=form(req,'/curso/'+cid+'/certificado','','Solicitar revisión de certificación')
        else: body+='<p>Requiere completar las actividades y obtener al menos 70% en la evaluación. La certificación final exige revisión académica y pago verificado.</p>'
        body+='</div>'
    return page(req,x['title'],body)
@app.post('/curso/{cid}/matricula')
async def enroll_course(req:Request,cid:str):
    u=signed(req);await readform(req)
    try:
        with engine.begin() as c:
            getcourse(c,cid);rep_core.require_entitlement(c,cid,u['id']);c.execute(insert(enroll).values(user_id=u['id'],course_id=cid,created=now(),score=-1))
    except IntegrityError: pass
    return redirect('/curso/'+cid)

@app.post('/curso/{cid}/iniciar-plan')
async def start_coach_plan(req:Request,cid:str):
    u=signed(req);await readform(req)
    with engine.begin() as c:
        getcourse(c,cid);rep_core.require_entitlement(c,cid,u['id'])
        e,_,_=course_info(c,cid,u['id'])
        if not e: raise HTTPException(403,'Primero debes matricularte.')
        rep_core.coach_start(c,u['id'],cid)
    return redirect('/mi-plan-academico')

@app.post('/actividad/{lid}/completar')
async def complete(req:Request,lid:str):
    u=signed(req);await readform(req)
    with engine.connect() as c:
        l=c.execute(select(lessons).where(lessons.c.id==lid)).mappings().first()
        if not l: raise HTTPException(404,'Actividad no disponible.')
        cid=l['course_id'];getcourse(c,cid);rep_core.require_entitlement(c,cid,u['id']);e,_,_=course_info(c,cid,u['id'])
        if not e: raise HTTPException(403,'Debes inscribirte primero.')
    try:
        with engine.begin() as c:
            rep_core.coach_start(c,u['id'],cid)
            c.execute(insert(progress).values(user_id=u['id'],lesson_id=lid,completed=now()))
            rep_core.coach_review(c,u['id'],cid)
    except IntegrityError: pass
    return redirect('/curso/'+cid)
def eligible_quiz(c,cid,u):
    getcourse(c,cid);rep_core.require_entitlement(c,cid,u['id']);e,ls,done=course_info(c,cid,u['id'])
    if not e or not ls or len(done)!=len(ls): raise HTTPException(403,'Completa todas las actividades.')
    qs=c.execute(select(questions).where(questions.c.course_id==cid).order_by(questions.c.id)).mappings().all()
    if not qs: raise HTTPException(409,'Evaluación todavía no disponible.')
    return e,qs
@app.get('/curso/{cid}/evaluacion')
def quiz(req:Request,cid:str):
    u=signed(req)
    with engine.connect() as c: e,qs=eligible_quiz(c,cid,u)
    body=''
    for i,q in enumerate(qs):
        body+=f'<fieldset><legend>{i+1}. {esc(q["prompt"])}</legend>'+''.join(f'<label><input type="radio" required name="q_{q["id"]}" value="{k}"> {esc(q[k])}</label>' for k in ('a','b','c'))+'</fieldset>'
    return page(req,'Evaluación','<h1>Evaluación de aprendizaje</h1><p>Se conserva tu mejor resultado. Mínimo propuesto: 70%.</p>'+form(req,'/curso/'+cid+'/evaluacion',body,'Enviar respuestas'))
@app.post('/curso/{cid}/evaluacion')
async def grade(req:Request,cid:str):
    u=signed(req);d=await readform(req)
    with engine.begin() as c:
        e,qs=eligible_quiz(c,cid,u)
        if any(d.get('q_'+q['id']) not in ('a','b','c') for q in qs): raise HTTPException(400,'Responde todas las preguntas.')
        result=100*sum(d.get('q_'+q['id'])==q['correct'] for q in qs)//len(qs)
        c.execute(update(enroll).where(enroll.c.user_id==u['id'],enroll.c.course_id==cid,enroll.c.score<result).values(score=result))
        rep_core.coach_review(c,u['id'],cid)
    return redirect('/curso/'+cid)
@app.post('/curso/{cid}/certificado')
async def request_cert(req:Request,cid:str):
    u=signed(req);await readform(req)
    try:
        with engine.begin() as c:
            e,qs=eligible_quiz(c,cid,u);x=getcourse(c,cid)
            if e['score']<70: raise HTTPException(403,'Debe aprobar la evaluación.')
            included=rep_core.included_certificate(c,cid,u['id'])
            c.execute(insert(certs).values(id=uid(),user_id=u['id'],course_id=cid,price_cents=0 if included else x['price_cents'],status='revision_final_sin_cobro_adicional' if included else 'pendiente_de_verificacion',created=now()))
    except IntegrityError: pass
    return redirect('/mi-espacio')

def bounded(d,k,n,required=True):
    v=d.get(k,'').strip()
    if len(v)>n or (required and not v): raise HTTPException(400,'Revise el campo '+k+'.')
    return v

def draft(c,cid):
    x=getcourse(c,cid,False)
    if x['published']: raise HTTPException(409,'La edición de cursos publicados está bloqueada para preservar el historial académico.')
    return x

@app.get('/admin')
def admin(req:Request):
    signed(req,True)
    with engine.connect() as c:
        cs=c.execute(select(courses).order_by(courses.c.published.desc(),courses.c.title)).mappings().all()
        stats=[c.scalar(select(func.count()).select_from(t)) for t in (users,enroll,certs)]
        rs=c.execute(select(certs,courses.c.title,users.c.email).join(courses,certs.c.course_id==courses.c.id).join(users,certs.c.user_id==users.c.id).order_by(certs.c.created.desc()).limit(100)).mappings().all()
    body='<span class="eyebrow">Administración académica</span><h1>Centro de control</h1><div class="grid">'+''.join(f'<article class="tile"><span class="small">{name}</span><h2>{n}</h2></article>' for name,n in zip(['Cuentas registradas','Matrículas','Solicitudes de certificado'],stats))+'</div><h2>Catálogo de formación</h2><div class="panel">'
    for x in cs:
        body+=f'<p><span class="tag">{"Publicado" if x["published"] else "Borrador"}</span> <strong>{esc(x["title"])}</strong> · '+link('/admin/curso/'+x['id'],'Ver / editar')+'</p>'
    body+='</div><h2>Crear capacitación</h2>'+form(req,'/admin/curso',field('Título','title',extra='required maxlength="200"')+field('Tipo de capacitación','kind',extra='required maxlength="40"'),'Crear borrador')+'<h2>Solicitudes de certificación</h2><p class="small">La conciliación manual requiere evidencia externa independiente. Nunca confirma un cobro automático ni emite un certificado.</p><div class="panel">'
    for r in rs:
        body+=f'<div><strong>{esc(r["title"])}</strong><p>{esc(r["email"])} · {money(r["price_cents"])} · {esc(r["status"].replace("_"," "))}</p>'
        if r['status']=='pendiente_de_verificacion':
            body+=form(req,'/admin/certificado/'+r['id']+'/verificar',field('Referencia de pago conciliado (no datos bancarios)','reference',extra='required maxlength="100"')+field('Importe conciliado USD','amount','number',extra='required min="0" step="0.01"')+'<label><input type="checkbox" required name="verified"> Verifiqué el pago de forma independiente y revisé los requisitos académicos.</label>','Registrar revisión y pago verificado')
        body+='</div><div class="sep"></div>'
    body+=('</div>' if rs else '<p>Sin solicitudes.</p></div>')
    return page(req,'Administración',body)
@app.post('/admin/curso')
async def create_course(req:Request):
    u=signed(req,True);d=await readform(req);cid=uid()
    with engine.begin() as c:
        c.execute(insert(courses).values(id=cid,title=bounded(d,'title',200),kind=bounded(d,'kind',40),description='',hours=0,price_cents=0,rights=0,published=0));log(c,u['id'],'crear_borrador',cid)
    return redirect('/admin/curso/'+cid)
@app.get('/admin/curso/{cid}')
def edit_course_page(req:Request,cid:str):
    signed(req,True)
    with engine.connect() as c:
        x=getcourse(c,cid,False); ls=c.execute(select(lessons).where(lessons.c.course_id==cid).order_by(lessons.c.position)).mappings().all();qs=c.execute(select(questions).where(questions.c.course_id==cid)).mappings().all()
    body=f'<span class="eyebrow">{"Publicado" if x["published"] else "Borrador"}</span><h1>{esc(x["title"])}</h1>'
    if x['published']: return page(req,'Curso publicado',body+'<p>La edición está bloqueada para proteger las matrículas y evaluaciones existentes.</p>'+link('/curso/'+cid,'Ver curso')+link('/admin','Volver'))
    body+=form(req,'/admin/curso/'+cid+'/editar',field('Título','title',value=x['title'],extra='required maxlength="200"')+field('Tipo','kind',value=x['kind'],extra='required maxlength="40"')+area('Descripción, objetivos y condiciones','description',x['description'],extra='required maxlength="8000"')+field('Horas académicas justificadas','hours','number',x['hours'],'required min="1" max="5000"')+field('Precio de certificación USD','price','number',f'{x["price_cents"]/100:.2f}','required min="0" step="0.01"')+'<label><input type="checkbox" name="rights" '+('checked' if x['rights'] else '')+'> Confirmo permisos de reutilización, materiales autorizados y revisión de privacidad.</label>','Guardar ficha')
    body+='<h2>Actividades y materiales</h2><div class="panel">'+(''.join(f'<p>{l["position"]}. {esc(l["title"])}</p>' for l in ls) or '<p>Sin actividades.</p>')+'</div>'+form(req,'/admin/curso/'+cid+'/actividad',field('Título de la actividad','title',extra='required maxlength="180"')+area('Contenido o instrucciones','body',extra='required maxlength="16000"')+field('Enlace HTTPS autorizado (opcional)','link','url',extra='maxlength="1500"')+field('Orden','position','number',len(ls)+1,'required min="1" max="200"'),'Agregar actividad')
    body+='<h2>Evaluación de aprendizaje</h2><div class="panel">'+(''.join(f'<p>{esc(q["prompt"])} · Respuesta: {esc(q["correct"])}</p>' for q in qs) or '<p>Sin preguntas.</p>')+'</div>'+form(req,'/admin/curso/'+cid+'/pregunta',area('Pregunta','prompt',extra='required maxlength="2000"')+field('Opción A','a',extra='required maxlength="500"')+field('Opción B','b',extra='required maxlength="500"')+field('Opción C','c',extra='required maxlength="500"')+'<label>Respuesta correcta</label><select name="correct"><option value="a">A</option><option value="b">B</option><option value="c">C</option></select>','Agregar pregunta')
    body+='<h2>Publicación</h2><div class="info">Solo se permite publicar con ficha completa, permisos confirmados, actividades, al menos tres preguntas y una tarifa de certificación positiva. Una vez publicado, se bloquea la edición.</div>'+form(req,'/admin/curso/'+cid+'/publicar','<label><input type="checkbox" required name="approve"> Autorizo publicar esta versión del curso.</label>','Publicar curso')
    return page(req,'Editar curso',body)
def cents(s):
    from decimal import Decimal,InvalidOperation
    try:
        v=Decimal(s)
        if not v.is_finite() or v<0 or v>100000 or v*100!=(v*100).to_integral_value(): raise ValueError()
        return int(v*100)
    except (InvalidOperation,ValueError,OverflowError): raise HTTPException(400,'Importe inválido.')
def int_range(s,lo,hi):
    try: v=int(s)
    except (ValueError,TypeError): raise HTTPException(400,'Número inválido.')
    if not lo<=v<=hi: raise HTTPException(400,'Número fuera del rango permitido.')
    return v
@app.post('/admin/curso/{cid}/editar')
async def edit_course(req:Request,cid:str):
    u=signed(req,True);d=await readform(req)
    with engine.begin() as c:
        draft(c,cid);c.execute(update(courses).where(courses.c.id==cid,courses.c.published==0).values(title=bounded(d,'title',200),kind=bounded(d,'kind',40),description=bounded(d,'description',8000),hours=int_range(d.get('hours',''),1,5000),price_cents=cents(d.get('price','')),rights=int(d.get('rights')=='on')));log(c,u['id'],'editar_ficha',cid)
    return redirect('/admin/curso/'+cid)
@app.post('/admin/curso/{cid}/actividad')
async def add_lesson(req:Request,cid:str):
    u=signed(req,True);d=await readform(req);url=bounded(d,'link',1500,False)
    if url:
        p=urlsplit(url)
        if p.scheme!='https' or not p.hostname or p.username or p.password or re.search(r'[\s\x00-\x1f]',url): raise HTTPException(400,'Solo se permiten enlaces HTTPS autorizados.')
    with engine.begin() as c:
        draft(c,cid)
        c.execute(insert(lessons).values(id=uid(),course_id=cid,title=bounded(d,'title',180),body=bounded(d,'body',16000),link=url,position=int_range(d.get('position',''),1,200)));log(c,u['id'],'agregar_actividad',cid)
    return redirect('/admin/curso/'+cid)
@app.post('/admin/curso/{cid}/pregunta')
async def add_question(req:Request,cid:str):
    u=signed(req,True);d=await readform(req);correct=d.get('correct','')
    if correct not in ('a','b','c'): raise HTTPException(400,'Respuesta no válida.')
    with engine.begin() as c:
        draft(c,cid)
        if c.scalar(select(func.count()).select_from(questions).where(questions.c.course_id==cid))>=100: raise HTTPException(409,'Máximo 100 preguntas.')
        c.execute(insert(questions).values(id=uid(),course_id=cid,prompt=bounded(d,'prompt',2000),a=bounded(d,'a',500),b=bounded(d,'b',500),c=bounded(d,'c',500),correct=correct));log(c,u['id'],'agregar_pregunta',cid)
    return redirect('/admin/curso/'+cid)
@app.post('/admin/curso/{cid}/publicar')
async def publish(req:Request,cid:str):
    u=signed(req,True);d=await readform(req)
    with engine.begin() as c:
        x=draft(c,cid);n=c.scalar(select(func.count()).select_from(lessons).where(lessons.c.course_id==cid));q=c.scalar(select(func.count()).select_from(questions).where(questions.c.course_id==cid))
        if not(x['description'] and x['hours']>0 and x['price_cents']>0 and x['rights'] and n>=1 and q>=3 and d.get('approve')=='on'): raise HTTPException(409,'No se cumplen los requisitos editoriales y académicos.')
        rate=rep_core.event_rate(c,cid);p=rep_core.policy(c,cid)
        if rate and (p['mode']!='paid' or not 0<rate['member_total']<=p['total'] or rate['member_total']<p['deposit']):
            raise HTTPException(409,'Revise la compatibilidad de tarifas antes de publicar.')
        c.execute(update(courses).where(courses.c.id==cid,courses.c.published==0).values(published=1));log(c,u['id'],'publicar_curso',cid)
    return redirect('/admin')
@app.post('/admin/certificado/{rid}/verificar')
async def verify(req:Request,rid:str):
    u=signed(req,True);d=await readform(req);ref=bounded(d,'reference',100)
    from rep_ops import demo_ref, claim
    ref=demo_ref(ref)
    if d.get('verified')!='on': raise HTTPException(400,'Debe confirmar revisión académica y conciliación independiente.')
    try:
        with engine.begin() as c:
            r=c.execute(select(certs).where(certs.c.id==rid)).mappings().first()
            if not r or r['status']!='pendiente_de_verificacion': raise HTTPException(409,'Solicitud inexistente o ya revisada.')
            if cents(d.get('amount',''))!=r['price_cents']: raise HTTPException(409,'El importe no coincide con la tarifa registrada.')
            e,ls,done=course_info(c,r['course_id'],r['user_id']);getcourse(c,r['course_id'])
            if not e or e['score']<70 or not ls or len(done)!=len(ls): raise HTTPException(409,'Requisitos académicos incompletos.')
            claim(c,ref,rid)
            result=c.execute(update(certs).where(certs.c.id==rid,certs.c.status=='pendiente_de_verificacion').values(status='pago_verificado_revision_final',payment_ref=ref,reviewed_by=u['id'],reviewed_at=now()))
            if result.rowcount!=1: raise HTTPException(409,'La solicitud cambió. Revise antes de repetir.')
            log(c,u['id'],'conciliar_pago_y_revisar',rid)
    except IntegrityError: raise HTTPException(409,'La referencia de pago ya está registrada.')
    return redirect('/admin')


# Register the isolated operational pilot before application startup.
import rep_ops
import rep_core
