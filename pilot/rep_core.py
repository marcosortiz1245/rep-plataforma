"""REP Core 4.4: synthetic-only memberships, academic installments and portable export.
Uses the existing identity, course, enrollment, service-order and reference tables.
No network calls, real payments, clinical data or external account grants.
"""
from datetime import date, datetime
from zoneinfo import ZoneInfo
import json, hashlib
from sqlalchemy import CheckConstraint
from fastapi.responses import JSONResponse
from app import (app, m, engine, users, courses, lessons, questions, enroll, progress,
                 certs, audit, Table, Column, String, Integer, ForeignKey, UniqueConstraint,
                 select, insert, update, func, IntegrityError, Request, HTTPException,
                 signed, readform, page, form, field, link, esc, redirect, uid, now,
                 money, log, cents, draft, getcourse)
from rep_ops import ORDERS, CLAIMS, SLOTS, TASKS, PRODUCTS, product_for, demo_user, demo_ref, claim

TZ = ZoneInfo('America/Guayaquil')
TERMS = Table('rep_member_terms', m,
    Column('id', String(36), primary_key=True),
    Column('user_id', ForeignKey('rep_users.id'), nullable=False),
    Column('order_id', ForeignKey('rep_ops_orders.id'), nullable=False, unique=True),
    Column('start_day', String(10), nullable=False),
    Column('end_day', String(10), nullable=False),
    Column('approved_by', ForeignKey('rep_users.id'), nullable=False),
    Column('created', Integer, nullable=False),
    CheckConstraint('start_day < end_day'))
POLICIES = Table('rep_course_policies', m,
    Column('course_id', ForeignKey('rep_courses.id'), primary_key=True),
    Column('mode', String(20), nullable=False),
    Column('total', Integer, nullable=False),
    Column('deposit', Integer, nullable=False),
    Column('early_access', Integer, nullable=False),
    Column('cert_included', Integer, nullable=False),
    CheckConstraint('total >= 0 AND deposit >= 0 AND deposit <= total'))
ACADEMIC = Table('rep_academic_orders', m,
    Column('id', String(36), primary_key=True),
    Column('user_id', ForeignKey('rep_users.id'), nullable=False),
    Column('course_id', ForeignKey('rep_courses.id'), nullable=False),
    Column('total', Integer, nullable=False),
    Column('verified', Integer, nullable=False, default=0),
    Column('created', Integer, nullable=False),
    UniqueConstraint('user_id', 'course_id'), CheckConstraint('total > 0 AND verified >= 0 AND verified <= total'))
PAYMENTS = Table('rep_academic_payments', m,
    Column('id', String(36), primary_key=True),
    Column('order_id', ForeignKey('rep_academic_orders.id'), nullable=False),
    Column('reference', String(100), nullable=False, unique=True),
    Column('amount', Integer, nullable=False),
    Column('state', String(30), nullable=False),
    Column('reviewed_by', ForeignKey('rep_users.id')),
    Column('reviewed_at', Integer), Column('created', Integer, nullable=False),
    CheckConstraint('amount > 0'))


EVENT_RATES = Table('rep_event_rates', m,
    Column('course_id', ForeignKey('rep_courses.id'), primary_key=True),
    Column('member_total', Integer, nullable=False),
    Column('free_live', Integer, nullable=False),
    CheckConstraint('member_total > 0'))
EVENT_SIGNUPS = Table('rep_event_signups', m,
    Column('user_id', ForeignKey('rep_users.id'), primary_key=True),
    Column('course_id', ForeignKey('rep_courses.id'), primary_key=True),
    Column('mode', String(20), nullable=False),
    Column('member_at_signup', Integer, nullable=False),
    Column('quoted_total', Integer, nullable=False),
    Column('created', Integer, nullable=False),
    CheckConstraint('quoted_total >= 0'))

PAYPHONE_ATTEMPTS = Table('rep_payphone_attempts', m,
    Column('id', String(36), primary_key=True),
    Column('order_id', ForeignKey('rep_academic_orders.id'), nullable=False),
    Column('amount', Integer, nullable=False),
    Column('state', String(30), nullable=False),
    Column('created', Integer, nullable=False),
    Column('transaction_id', Integer, unique=True),
    CheckConstraint('amount > 0'))

NOTICES = Table('rep_notices', m,
    Column('id', String(36), primary_key=True),
    Column('user_id', ForeignKey('rep_users.id'), nullable=False),
    Column('kind', String(40), nullable=False),
    Column('event_key', String(100), nullable=False),
    Column('subject', String(200), nullable=False),
    Column('message', String(2000), nullable=False),
    Column('href', String(200), nullable=False),
    Column('created', Integer, nullable=False),
    Column('read_at', Integer),
    UniqueConstraint('user_id','kind','event_key'))

MAIL_QUEUE = Table('rep_mail_queue', m,
    Column('notice_id', ForeignKey('rep_notices.id'), primary_key=True),
    Column('state', String(30), nullable=False),
    Column('created', Integer, nullable=False),
    Column('processed', Integer),
    Column('processed_by', ForeignKey('rep_users.id')),
    CheckConstraint("state IN ('pending_test','previewed_test','cancelled_test')"))

MAIL_BATCHES = Table('rep_mail_batches', m,
    Column('day', String(10), primary_key=True),
    Column('created', Integer, nullable=False),
    Column('processed_by', ForeignKey('rep_users.id'), nullable=False),
    Column('count', Integer, nullable=False),
    CheckConstraint('count >= 0 AND count <= 10'))
MAIL_DELIVERIES = Table('rep_mail_deliveries', m,
    Column('notice_id', ForeignKey('rep_mail_queue.notice_id'), primary_key=True),
    Column('day', ForeignKey('rep_mail_batches.day'), nullable=False),
    Column('created', Integer, nullable=False),
    Column('state', String(30), nullable=False),
    CheckConstraint("state = 'simulated_not_sent'"))

def mail_simulate_batch(c,actor):
    day=today()
    try:
        with c.begin_nested():
            c.execute(insert(MAIL_BATCHES).values(day=day,created=now(),processed_by=actor,count=0))
    except IntegrityError:
        if c.execute(select(MAIL_BATCHES.c.day).where(MAIL_BATCHES.c.day==day)).first():
            raise HTTPException(409,'Ya se ejecutó el lote de prueba de hoy.')
        raise
    rows=c.execute(select(MAIL_QUEUE.c.notice_id).join(NOTICES,NOTICES.c.id==MAIL_QUEUE.c.notice_id).join(users,users.c.id==NOTICES.c.user_id).where(MAIL_QUEUE.c.state=='previewed_test',users.c.email.like('%.test'),~MAIL_QUEUE.c.notice_id.in_(select(MAIL_DELIVERIES.c.notice_id))).order_by(MAIL_QUEUE.c.created,MAIL_QUEUE.c.notice_id).limit(10)).scalars().all()
    n=0
    for nid in rows:
        if not c.execute(update(MAIL_QUEUE).where(MAIL_QUEUE.c.notice_id==nid,MAIL_QUEUE.c.state=='previewed_test').values(state='previewed_test')).rowcount: continue
        try:
            with c.begin_nested():
                c.execute(insert(MAIL_DELIVERIES).values(notice_id=nid,day=day,created=now(),state='simulated_not_sent'))
            n+=1
        except IntegrityError:
            if not c.execute(select(MAIL_DELIVERIES.c.notice_id).where(MAIL_DELIVERIES.c.notice_id==nid)).first(): raise
    c.execute(update(MAIL_BATCHES).where(MAIL_BATCHES.c.day==day).values(count=n))
    log(c,actor,'mail_batch_simulated',day)
    return n

MAIL_PROBES = Table('rep_mail_probes', m,
    Column('day', String(10), primary_key=True),
    Column('created', Integer, nullable=False),
    Column('actor', ForeignKey('rep_users.id'), nullable=False),
    Column('state', String(30), nullable=False),
    Column('provider_id', String(200)),
    CheckConstraint("state IN ('reserved','accepted','unconfirmed')"))

def gmail_configured():
    import os
    return os.getenv('REP_GMAIL_PROBE_ENABLED')=='1' and all(os.getenv(k) for k in ('REP_GMAIL_CLIENT_ID','REP_GMAIL_CLIENT_SECRET','REP_GMAIL_REFRESH_TOKEN'))

def gmail_probe_send():
    # The staging integration can only send a fixed synthetic message to REP itself.
    import os, base64, httpx
    from email.message import EmailMessage
    if os.getenv('REP_ENV')!='staging' or not gmail_configured(): raise RuntimeError('Probe disabled')
    address='redecuadorpsicologos@gmail.com'
    with httpx.Client(timeout=15,follow_redirects=False) as client:
        token=client.post('https://oauth2.googleapis.com/token',data={
            'client_id':os.environ['REP_GMAIL_CLIENT_ID'],'client_secret':os.environ['REP_GMAIL_CLIENT_SECRET'],
            'refresh_token':os.environ['REP_GMAIL_REFRESH_TOKEN'],'grant_type':'refresh_token'})
        token.raise_for_status()
        msg=EmailMessage()
        msg['From']=address;msg['To']=address;msg['Subject']='REP Mail | Prueba técnica interna'
        msg.set_content('Prueba interna de transporte REP. Sin datos de estudiantes, pagos o certificaciones.')
        msg.add_alternative('<html><body style="font-family:Arial;color:#123955"><h1>REP | Instituto de Capacitación</h1><h2>Prueba técnica interna</h2><p>Este mensaje verifica el transporte de correo. No contiene datos de participantes ni certificaciones.</p></body></html>',subtype='html')
        response=client.post('https://gmail.googleapis.com/gmail/v1/users/'+address+'/messages/send',
            headers={'Authorization':'Bearer '+token.json()['access_token']},
            json={'raw':base64.urlsafe_b64encode(msg.as_bytes()).decode('ascii')})
        response.raise_for_status()
        provider_id=response.json().get('id')
        if not isinstance(provider_id,str) or not 1<=len(provider_id)<=200: raise RuntimeError('Unconfirmed response')
        return provider_id

def mail_enqueue(c,nid):
    try:
        with c.begin_nested():
            c.execute(insert(MAIL_QUEUE).values(notice_id=nid,state='pending_test',created=now()))
    except IntegrityError:
        if not c.execute(select(MAIL_QUEUE.c.notice_id).where(MAIL_QUEUE.c.notice_id==nid)).first(): raise

def notify(c,userid,kind,key,subject,message,href):
    # A savepoint preserves the surrounding business transaction on duplicate events.
    try:
        with c.begin_nested():
            nid=uid()
            c.execute(insert(NOTICES).values(id=nid,user_id=userid,kind=kind,event_key=key,subject=subject,message=message,href=href,created=now()))
            mail_enqueue(c,nid)
    except IntegrityError:
        if not c.execute(select(NOTICES.c.id).where(NOTICES.c.user_id==userid,NOTICES.c.kind==kind,NOTICES.c.event_key==key)).first():
            raise

CERT_METADATA = Table('rep_certificate_metadata', m,
    Column('course_id', ForeignKey('rep_courses.id'), primary_key=True),
    Column('start_day', String(10), nullable=False),
    Column('end_day', String(10), nullable=False),
    Column('modality', String(20), nullable=False),
    Column('syllabus', String(8000), nullable=False),
    Column('competencies', String(4000), nullable=False),
    CheckConstraint('start_day <= end_day'))
CERT_REGISTRY = Table('rep_certificate_registry', m,
    Column('id', String(36), primary_key=True),
    Column('request_id', ForeignKey('rep_certificate_requests.id'), nullable=False, unique=True),
    Column('snapshot', String(20000), nullable=False),
    Column('issued_by', ForeignKey('rep_users.id'), nullable=False),
    Column('created', Integer, nullable=False),
    Column('revoked_at', Integer),
    Column('revoked_by', ForeignKey('rep_users.id')),
    Column('reason', String(500)))

COACH_PLANS = Table('rep_coach_plans', m,
    Column('user_id', ForeignKey('rep_users.id'), primary_key=True),
    Column('course_id', ForeignKey('rep_courses.id'), primary_key=True),
    Column('start_day', String(10), nullable=False),
    Column('target_day', String(10), nullable=False),
    Column('daily_hours', Integer, nullable=False),
    CheckConstraint('daily_hours > 0 AND daily_hours <= 8'),
    CheckConstraint('start_day <= target_day'))

COACH_RUNS = Table('rep_coach_runs', m,
    Column('day', String(10), primary_key=True),
    Column('created', Integer, nullable=False),
    Column('plans', Integer, nullable=False))

def coach_daily():
    # One atomic successful scan per Ecuador calendar day.
    day=today()
    with engine.begin() as c:
        try:
            with c.begin_nested():
                c.execute(insert(COACH_RUNS).values(day=day,created=now(),plans=0))
        except IntegrityError:
            if c.execute(select(COACH_RUNS.c.day).where(COACH_RUNS.c.day==day)).first(): return False
            raise
        rows=c.execute(select(COACH_PLANS).join(courses,courses.c.id==COACH_PLANS.c.course_id).where(courses.c.published==1)).mappings().all()
        for p in rows: coach_review(c,p['user_id'],p['course_id'])
        c.execute(update(COACH_RUNS).where(COACH_RUNS.c.day==day).values(plans=len(rows)))
    return True

async def coach_loop():
    import asyncio, logging
    while True:
        try:
            await asyncio.to_thread(coach_daily)
        except Exception:
            logging.getLogger('rep.coach').exception('Daily coach scan failed; will retry.')
        await asyncio.sleep(900)

def coach_start(c,userid,cid):
    from datetime import timedelta
    if not entitlement(c,cid,userid): return
    if c.execute(select(COACH_PLANS).where(COACH_PLANS.c.user_id==userid,COACH_PLANS.c.course_id==cid)).first(): return
    course=getcourse(c,cid)
    days=max(1,(course['hours']+7)//8)
    # Longer programs require a separate approved schedule; do not compress hours.
    if days>30: return
    start=date.fromisoformat(today())
    end=start+timedelta(days=days-1)
    try:
        with c.begin_nested():
            c.execute(insert(COACH_PLANS).values(user_id=userid,course_id=cid,start_day=start.isoformat(),target_day=end.isoformat(),daily_hours=8))
    except IntegrityError:
        if not c.execute(select(COACH_PLANS).where(COACH_PLANS.c.user_id==userid,COACH_PLANS.c.course_id==cid)).first(): raise
    notify(c,userid,'coach_inicio',cid,'Comienza tu formación REP','Tu fecha prevista de finalización es '+end.isoformat()+'. Avanza a tu ritmo según las actividades del curso.','/curso/'+cid)

def coach_review(c,userid,cid):
    plan=c.execute(select(COACH_PLANS).where(COACH_PLANS.c.user_id==userid,COACH_PLANS.c.course_id==cid)).mappings().first()
    if not plan or not entitlement(c,cid,userid): return
    x=getcourse(c,cid)
    e=c.execute(select(enroll).where(enroll.c.user_id==userid,enroll.c.course_id==cid)).mappings().first()
    if not e: return
    ls=c.execute(select(lessons.c.id).where(lessons.c.course_id==cid)).scalars().all()
    completed=c.execute(select(progress.c.completed).where(progress.c.user_id==userid,progress.c.lesson_id.in_(ls))).scalars().all()
    pct=len(completed)*100//len(ls) if ls else 0
    href='/curso/'+cid
    if e['score']>=70 and pct==100:
        notify(c,userid,'coach_aprobado',cid,'¡Formación aprobada!', 'Revisa los requisitos de certificación de '+x['title']+'.',href)
        return
    for milestone in (25,50,75):
        if pct>=milestone and pct<100:
            notify(c,userid,'coach_avance',cid+':'+str(milestone),'¡Avance académico del '+str(milestone)+'%!', 'Continúa con las actividades de '+x['title']+'.',href)
    if pct==100:
        notify(c,userid,'coach_evaluacion',cid,'Completa tu evaluación académica','Ya terminaste las actividades. Revisa la evaluación pendiente.',href)
        return
    day=date.fromisoformat(today())
    last=datetime.fromtimestamp(max(completed+[e['created']]),TZ).date()
    # Do not treat delayed first access as inactivity before the plan starts.
    last=max(last,date.fromisoformat(plan['start_day']))
    idle=(day-last).days
    if not completed and idle>=1:
        notify(c,userid,'coach_sin_inicio',cid,'Tu formación te espera','Comienza tu primera actividad de '+x['title']+'.',href)
    elif completed and idle>=3:
        notify(c,userid,'coach_inactividad',cid+':'+last.isoformat(),'Retoma tu formación','Has pasado tres días o más sin registrar actividades. Continúa cuando puedas.',href)
    remaining=(date.fromisoformat(plan['target_day'])-day).days
    if remaining in (7,3,0):
        notify(c,userid,'coach_plazo',cid+':'+str(remaining),'Recordatorio de tu planificación','Días restantes previstos: '+str(remaining)+'. Revisa tus actividades pendientes.',href)
    if remaining<0:
        notify(c,userid,'coach_extension',cid,'Revisa tu planificación','El plazo orientativo terminó. Puedes continuar; el certificado reflejará las fechas reales.',href)

@app.get('/mi-plan-academico')
def coach_page(req:Request):
    u=demo_user(req)
    with engine.begin() as c:
        rows=c.execute(select(COACH_PLANS,courses.c.title).join(courses,courses.c.id==COACH_PLANS.c.course_id).where(COACH_PLANS.c.user_id==u['id'],courses.c.published==1)).mappings().all()
        body='<h1>REP Academic Coach</h1><p class="info">Planificación orientativa. No acredita horas realizadas ni modifica fechas de certificados.</p>'
        for p in rows:
            if not entitlement(c,p['course_id'],u['id']): continue
            coach_review(c,u['id'],p['course_id'])
            body+=f'<article class="panel"><h3>{esc(p["title"])}</h3><p>Inicio: {esc(p["start_day"])} · Meta: {esc(p["target_day"])}</p>'+link('/curso/'+p['course_id'],'Continuar formación')+'</article>'
    return page(req,'Mi plan académico',body)

@app.post('/admin/coach/revisar')
async def coach_scan(req:Request):
    u=demo_user(req,True);await readform(req)
    with engine.begin() as c:
        rows=c.execute(select(COACH_PLANS).join(courses,courses.c.id==COACH_PLANS.c.course_id).where(courses.c.published==1)).mappings().all()
        for p in rows: coach_review(c,p['user_id'],p['course_id'])
        log(c,u['id'],'coach_revision_prueba','coach')
    return redirect('/admin/coach')

@app.get('/admin/coach')
def coach_admin(req:Request):
    demo_user(req,True)
    with engine.connect() as c:
        n=c.scalar(select(func.count()).select_from(COACH_PLANS))
        runs=c.execute(select(COACH_RUNS).order_by(COACH_RUNS.c.day.desc()).limit(7)).mappings().all()
    history=''.join(f'<p>{esc(r["day"])} · {r["plans"]} planes revisados</p>' for r in runs) or '<p>Sin ejecución automática registrada.</p>'
    return page(req,'REP Academic Coach',f'<h1>REP Academic Coach</h1><p>Planes registrados: {n}</p><p class="info">Recordatorios internos. Revisión automática diaria mientras el servidor esté activo; sin correos externos.</p>'+history+form(req,'/admin/coach/revisar','','Revisar planes ahora'))

def event_rate(c,cid):
    return c.execute(select(EVENT_RATES).where(EVENT_RATES.c.course_id==cid)).mappings().first()

def event_signup(c,cid,userid):
    return c.execute(select(EVENT_SIGNUPS).where(EVENT_SIGNUPS.c.course_id==cid,EVENT_SIGNUPS.c.user_id==userid)).mappings().first()

def expected_total(c,cid,userid):
    p=policy(c,cid)
    s=event_signup(c,cid,userid)
    return s['quoted_total'] if s and s['mode']=='academic' else p['total']

def today(): return datetime.now(TZ).date().isoformat()
def anniversary(day):
    d = date.fromisoformat(day)
    try: return d.replace(year=d.year+1).isoformat()
    except ValueError: return d.replace(year=d.year+1, day=28).isoformat()

def active_member(c, user_id, day=None):
    day = day or today()
    # A term is effective only when its source order and global claim still agree.
    q = select(TERMS.c.id).join(ORDERS, TERMS.c.order_id == ORDERS.c.id).join(
        CLAIMS, (CLAIMS.c.reference == ORDERS.c.reference) & (CLAIMS.c.object_id == ORDERS.c.id)).where(
        TERMS.c.user_id == user_id, ORDERS.c.user_id == user_id,
        TERMS.c.start_day <= day, TERMS.c.end_day > day, ORDERS.c.status == 'conciliado_prueba',
        (((ORDERS.c.sku == 'membresia-estudiante') | ORDERS.c.sku.like('membresia-estudiante-ren-%')) & (ORDERS.c.amount == 2000)) |
        (((ORDERS.c.sku == 'membresia-profesional') | ORDERS.c.sku.like('membresia-profesional-ren-%')) & (ORDERS.c.amount == 6000)))
    return c.execute(q.limit(1)).first() is not None

def policy(c, cid):
    return c.execute(select(POLICIES).where(POLICIES.c.course_id == cid)).mappings().first() or {
        'mode':'open','total':0,'deposit':0,'early_access':0,'cert_included':0}

def academic_order(c, cid, userid):
    return c.execute(select(ACADEMIC).where(ACADEMIC.c.course_id == cid, ACADEMIC.c.user_id == userid)).mappings().first()

def entitlement(c, cid, userid):
    p = policy(c, cid)
    if p['mode'] == 'open': return True
    if not userid: return False
    if p['mode'] == 'member' and active_member(c, userid): return True
    a = academic_order(c, cid, userid)
    if not a or a['total'] != expected_total(c,cid,userid) or not a['total']: return False
    threshold = p['deposit'] if p['mode'] == 'paid' and p['early_access'] and p['deposit'] else a['total']
    return a['verified'] >= threshold

def access_label(c,cid):
    p = policy(c,cid)
    if p['mode']=='open': return 'Acceso abierto'
    if p['mode']=='member': return 'Incluido con membresía vigente' + (' o compra individual '+money(p['total']) if p['total'] else '')
    return 'Formación especial '+money(p['total']) + (' · matrícula '+money(p['deposit']) if p['deposit'] else '')

def require_entitlement(c,cid,userid):
    if not entitlement(c,cid,userid): raise HTTPException(403,'Acceso no habilitado. Revisa tu membresía o los pagos verificados.')

def included_certificate(c,cid,userid):
    p=policy(c,cid)
    if not p['cert_included']: return False
    a=academic_order(c,cid,userid)
    if not a or a['total']!=expected_total(c,cid,userid) or a['verified']!=a['total']:
        raise HTTPException(403,'Completa el saldo verificado. La certificación ya está incluida en el precio de este programa.')
    return True

@app.get('/mi-membresia')
def membership_page(req:Request):
    u=demo_user(req)
    with engine.connect() as c:
        active=active_member(c,u['id']); terms=c.execute(select(TERMS).where(TERMS.c.user_id==u['id']).order_by(TERMS.c.start_day.desc())).mappings().all()
    body='<h1>Mi membresía REP</h1><p class="info">'+('Activa en este piloto' if active else 'Sin membresía vigente verificada')+'</p><div class="panel">'
    body+=''.join(f'<p>Desde {esc(t["start_day"])} hasta {esc(t["end_day"])} (fin exclusivo).</p>' for t in terms) or '<p>No hay vigencias autorizadas.</p>'
    if terms and not active and u['role'] in ('student','professional'):
        body+=form(req,'/mi-membresia/renovar','','Solicitar renovación anual de prueba')
    return page(req,'Membresía',body+'</div><p>Estudiante $20/año · Profesional $60/año. Únicamente órdenes y vigencias ficticias. Las renovaciones requieren una nueva orden y conciliación independiente.</p>'+link('/operaciones','Consultar mis órdenes'))

@app.get('/admin/nucleo')
def core_admin(req:Request):
    demo_user(req,True)
    with engine.connect() as c:
        eligible=c.execute(select(ORDERS,users.c.email).join(users,ORDERS.c.user_id==users.c.id).where(ORDERS.c.status=='conciliado_prueba',ORDERS.c.sku.like('membresia-%'),~ORDERS.c.id.in_(select(TERMS.c.order_id))).limit(100)).mappings().all()
        ps=c.execute(select(PAYMENTS,ACADEMIC.c.total,ACADEMIC.c.verified,users.c.email,courses.c.title).join(ACADEMIC,PAYMENTS.c.order_id==ACADEMIC.c.id).join(users,ACADEMIC.c.user_id==users.c.id).join(courses,ACADEMIC.c.course_id==courses.c.id).where(PAYMENTS.c.state=='pendiente').limit(100)).mappings().all()
        cs=[dict(x, access_policy=policy(c,x['id'])) for x in c.execute(select(courses).where(courses.c.published==0).limit(100)).mappings()]
        stats=[c.scalar(select(func.count()).select_from(t)) for t in (users,TERMS,ACADEMIC)]
    body='<h1>REP Core</h1><p class="info">Entorno sintético: sin cobros, usuarios reales, emisión de certificados ni servicios externos.</p><div class="grid">'+''.join(f'<article class="tile"><h2>{n}</h2>{label}</article>' for n,label in zip(stats,['Cuentas únicas','Vigencias','Órdenes académicas']))+'</div><h2>Autorizar membresías conciliadas</h2>'
    for o in eligible:
        body+=form(req,'/admin/nucleo/membresia/'+o['id'],f'<p>{esc(o["email"])} · {money(o["amount"])}</p><label><input type="checkbox" name="confirm" required> Autorizo vigencia anual de prueba.</label>','Autorizar vigencia')
    body+='<h2>Conciliar abonos académicos</h2>'
    for p in ps:
        body+=form(req,'/admin/nucleo/pago/'+p['id'],f'<p>{esc(p["email"])} · {esc(p["title"])} · {esc(p["reference"])} · Abono {money(p["amount"])} · Saldo {money(p["total"]-p["verified"])}</p>'+field('Monto verificado USD','amount','number',extra='required min="0" step="0.01"')+'<label><input type="checkbox" name="confirm" required> Concilié esta referencia sintética de forma independiente.</label>','Verificar abono')
        body+=form(req,'/admin/nucleo/pago/'+p['id']+'/rechazar','<label><input type="checkbox" name="confirm" required> Revisé el comprobante y no corresponde.</label>','Rechazar comprobante de prueba')
    body+='<h2>Política de acceso de cursos en borrador</h2>'
    for x in cs:
        p=x['access_policy']
        options=''.join(f'<option value="{mode}" {"selected" if mode==p["mode"] else ""}>{label}</option>' for mode,label in [('open','Abierto'),('member','Incluido para miembros'),('paid','Formación especial')])
        body+=form(req,'/admin/nucleo/politica/'+x['id'],f'<h3>{esc(x["title"])}</h3><label>Modalidad</label><select name="mode">{options}</select>'+field('Precio total de acceso USD (0 si no se vende)','total','number',f'{p["total"]/100:.2f}','required min="0" step="0.01"')+field('Matrícula incluida en el total USD','deposit','number',f'{p["deposit"]/100:.2f}','required min="0" step="0.01"')+f'<label><input type="checkbox" name="early" {"checked" if p["early_access"] else ""}> Autorizar acceso con matrícula verificada</label><label><input type="checkbox" name="cert" {"checked" if p["cert_included"] else ""}> Certificación incluida en el precio total (solo formación especial)</label>','Guardar política de prueba')
    body+='<h2>Portabilidad</h2><p>Exportación JSON de datos operativos sintéticos, sin contraseñas, sesiones ni intentos de acceso. No es una copia restaurable integral.</p>'+link('/admin/nucleo/exportar','Exportar datos de prueba')
    return page(req,'REP Core',body+link('/admin/finanzas','REP Finanzas')+link('/admin/inscripciones','Inscripciones y tarifas')+link('/admin/payphone','Simulador PayPhone')+link('/admin/notificaciones','Notificaciones')+link('/admin/certificacion','REP Signature')+link('/admin/coach','Academic Coach')+link('/admin/mail','REP Mail'))

@app.post('/admin/nucleo/membresia/{oid}')
async def activate_member(req:Request,oid:str):
    u=demo_user(req,True);d=await readform(req)
    if d.get('confirm')!='on': raise HTTPException(400,'Confirme la vigencia sintética.')
    try:
        with engine.begin() as c:
            o=c.execute(select(ORDERS).where(ORDERS.c.id==oid).with_for_update()).mappings().first()
            if not o or not o['sku'].startswith('membresia-') or not product_for(o['sku'])[1] or o['amount']!=product_for(o['sku'])[1] or o['status']!='conciliado_prueba' or not o['reference'] or not c.execute(select(CLAIMS).where(CLAIMS.c.reference==o['reference'],CLAIMS.c.object_id==oid)).first(): raise HTTPException(409,'Orden de membresía no conciliada.')
            person=c.execute(select(users.c.email,users.c.role).where(users.c.id==o['user_id'])).first()
            if not person or not person.email.endswith('.test') or person.role!=('student' if o['sku'].startswith('membresia-estudiante') else 'professional'): raise HTTPException(409,'Perfil de prueba no válido.')
            # Serialize activations for one user on PostgreSQL; uniqueness prevents reuse of an order.
            c.execute(select(users.c.id).where(users.c.id==o['user_id']).with_for_update()).first()
            if active_member(c,o['user_id']): raise HTTPException(409,'Ya existe una membresía vigente.')
            tid=uid(); start=today(); c.execute(insert(TERMS).values(id=tid,user_id=o['user_id'],order_id=oid,start_day=start,end_day=anniversary(start),approved_by=u['id'],created=now()));log(c,u['id'],'autorizar_membresia_prueba',tid)
            notify(c,o['user_id'],'membresia',tid,'Membresía REP activada','Tu vigencia de prueba finaliza el '+anniversary(start)+'.','/mi-membresia')
    except IntegrityError: raise HTTPException(409,'Orden ya utilizada para una vigencia.')
    return redirect('/admin/nucleo')

@app.post('/admin/nucleo/politica/{cid}')
async def set_policy(req:Request,cid:str):
    u=demo_user(req,True);d=await readform(req);mode=d.get('mode');total=cents(d.get('total',''));deposit=cents(d.get('deposit',''));early=int(d.get('early')=='on');cert=int(d.get('cert')=='on')
    if mode not in ('open','member','paid') or deposit>total or (mode=='open' and (total or deposit or early or cert)) or (mode=='member' and (deposit or early or cert)) or (mode=='paid' and not total) or (early and not deposit): raise HTTPException(400,'Política o tarifa inconsistente.')
    with engine.begin() as c:
        # Only a not-yet-published course may adopt a new policy.
        draft(c,cid)
        if c.execute(select(enroll).where(enroll.c.course_id==cid).limit(1)).first(): raise HTTPException(409,'La política no puede cambiar accesos existentes.')
        vals=dict(mode=mode,total=total,deposit=deposit,early_access=early,cert_included=cert)
        if c.execute(update(POLICIES).where(POLICIES.c.course_id==cid).values(**vals)).rowcount==0: c.execute(insert(POLICIES).values(course_id=cid,**vals))
        log(c,u['id'],'politica_academica_prueba',cid)
    return redirect('/admin/nucleo')

@app.get('/curso/{cid}/pagos')
def academic_pay_page(req:Request,cid:str):
    u=demo_user(req)
    with engine.connect() as c:
        x=getcourse(c,cid);p=policy(c,cid);a=academic_order(c,cid,u['id'])
        rows=c.execute(select(PAYMENTS).where(PAYMENTS.c.order_id==a['id'])).mappings().all() if a else []
        eligible=entitlement(c,cid,u['id'])
    body=f'<h1>{esc(x["title"])}</h1><p>{esc(p["mode"])} · Total {money(a["total"] if a else p["total"])}</p><p class="info">Simulación. No transfieras ni adjuntes comprobantes reales.</p>'
    if a:
        body+=f'<div class="panel">Verificado: {money(a["verified"])} · Saldo: {money(a["total"]-a["verified"])}</div>'
        body+=''.join(f'<p>{esc(v["reference"])} · {money(v["amount"])} · {esc(v["state"])}</p>' for v in rows)
        if a['verified']<a['total'] and not (p['mode']=='member' and eligible):
            body+=form(req,'/curso/'+cid+'/abono',field('Referencia sintética SIM-...','reference')+field('Importe de matrícula, saldo o total','amount','number',extra='required min="0.01" step="0.01"'),'Registrar comprobante de prueba')
    elif p['total']>0 and not eligible:
        body+=form(req,'/curso/'+cid+'/orden','','Crear una orden académica de prueba')
    if p['mode']=='member' and not eligible: body+=link('/mi-membresia','Consultar membresía')
    if a and a['verified']<a['total']: body+=link('/curso/'+cid+'/payphone','PayPhone: simulador de pago')
    if eligible: body+=link('/curso/'+cid,'Acceder a la ficha')
    return page(req,'Pagos académicos',body)

@app.post('/curso/{cid}/orden')
async def academic_create(req:Request,cid:str):
    u=demo_user(req);await readform(req)
    try:
        with engine.begin() as c:
            getcourse(c,cid);p=policy(c,cid)
            if event_rate(c,cid): raise HTTPException(409,'Utiliza la inscripción interna del evento.')
            if p['total']<=0 or entitlement(c,cid,u['id']): raise HTTPException(409,'No corresponde un cobro adicional.')
            oid=uid();c.execute(insert(ACADEMIC).values(id=oid,user_id=u['id'],course_id=cid,total=p['total'],verified=0,created=now()));log(c,u['id'],'orden_academica_prueba',oid)
    except IntegrityError: raise HTTPException(409,'Ya existe la orden académica.')
    return redirect('/curso/'+cid+'/pagos')

@app.post('/curso/{cid}/abono')
async def report_payment(req:Request,cid:str):
    u=demo_user(req);d=await readform(req);ref=demo_ref(d.get('reference',''));amount=cents(d.get('amount',''))
    try:
        with engine.begin() as c:
            getcourse(c,cid);a=c.execute(select(ACADEMIC).where(ACADEMIC.c.user_id==u['id'],ACADEMIC.c.course_id==cid).with_for_update()).mappings().first()
            if not a or amount<=0 or amount>a['total']-a['verified']: raise HTTPException(409,'El importe supera el saldo o no existe orden.')
            pol=policy(c,cid);remaining=a['total']-a['verified']
            permitted={remaining}
            if not a['verified'] and pol['deposit']: permitted.add(pol['deposit'])
            if amount not in permitted: raise HTTPException(400,'Registra la matrícula aprobada o el saldo total. No generes abonos adicionales.')
            if pol['mode']=='member' and active_member(c,u['id']): raise HTTPException(409,'La membresía vigente cubre este curso. Revisa la orden con administración.')
            if c.execute(select(PAYMENTS).where(PAYMENTS.c.order_id==a['id'],PAYMENTS.c.state=='pendiente')).first(): raise HTTPException(409,'Hay un comprobante pendiente de revisión. No repitas el depósito.')
            # The same global reference claim is used by operations and certificates.
            if c.execute(select(CLAIMS).where(CLAIMS.c.reference==ref)).first(): raise HTTPException(409,'Referencia ya utilizada.')
            pid=uid();c.execute(insert(PAYMENTS).values(id=pid,order_id=a['id'],reference=ref,amount=amount,state='pendiente',created=now()));log(c,u['id'],'comprobante_academico_prueba',pid)
            notify(c,u['id'],'comprobante',pid,'Comprobante recibido','Tu comprobante de prueba está pendiente de revisión. No confirma un pago.','/curso/'+cid+'/pagos')
    except IntegrityError: raise HTTPException(409,'Comprobante duplicado.')
    return redirect('/curso/'+cid+'/pagos')

@app.post('/admin/nucleo/pago/{pid}')
async def reconcile_payment(req:Request,pid:str):
    u=demo_user(req,True);d=await readform(req);amount=cents(d.get('amount',''))
    if d.get('confirm')!='on': raise HTTPException(400,'Requiere conciliación independiente.')
    try:
        with engine.begin() as c:
            p=c.execute(select(PAYMENTS).where(PAYMENTS.c.id==pid).with_for_update()).mappings().first()
            if not p or p['state']!='pendiente' or amount!=p['amount']: raise HTTPException(409,'Pago o importe no coincide.')
            claim(c,p['reference'],pid)
            # Compare-and-update in SQL prevents lost balances and overpayments across concurrent reviews.
            result=c.execute(update(ACADEMIC).where(ACADEMIC.c.id==p['order_id'],ACADEMIC.c.verified+amount<=ACADEMIC.c.total).values(verified=ACADEMIC.c.verified+amount))
            if result.rowcount!=1: raise HTTPException(409,'El pago supera el saldo.')
            result=c.execute(update(PAYMENTS).where(PAYMENTS.c.id==pid,PAYMENTS.c.state=='pendiente').values(state='verificado_prueba',reviewed_by=u['id'],reviewed_at=now()))
            if result.rowcount!=1: raise HTTPException(409,'Pago ya revisado.')
            log(c,u['id'],'conciliar_abono_prueba',pid)
            order=c.execute(select(ACADEMIC).where(ACADEMIC.c.id==p['order_id'])).mappings().one()
            cid=order['course_id'];userid=order['user_id']
            notify(c,userid,'pago',pid,'Pago de prueba verificado','Importe: '+money(amount)+' · Saldo: '+money(order['total']-order['verified']),'/curso/'+cid+'/pagos')
            signup=event_signup(c,cid,userid)
            if signup and signup['mode']=='academic' and entitlement(c,cid,userid):
                getcourse(c,cid)
                if not c.execute(select(enroll).where(enroll.c.course_id==cid,enroll.c.user_id==userid)).first():
                    c.execute(insert(enroll).values(course_id=cid,user_id=userid,created=now(),score=-1))
                    log(c,u['id'],'matricula_automatica_prueba',cid)
                    notify(c,userid,'acceso',cid,'Acceso académico habilitado','Tu formación de prueba está disponible en el campus.','/curso/'+cid)

    except IntegrityError: raise HTTPException(409,'Referencia ya utilizada en REP.')
    return redirect('/admin/nucleo')

@app.post('/admin/nucleo/pago/{pid}/rechazar')
async def reject_payment(req:Request,pid:str):
    u=demo_user(req,True);d=await readform(req)
    if d.get('confirm')!='on': raise HTTPException(400,'Confirme la revisión independiente.')
    with engine.begin() as c:
        result=c.execute(update(PAYMENTS).where(PAYMENTS.c.id==pid,PAYMENTS.c.state=='pendiente').values(state='rechazado_prueba',reviewed_by=u['id'],reviewed_at=now()))
        if result.rowcount!=1: raise HTTPException(409,'Comprobante inexistente o ya revisado.')
        log(c,u['id'],'rechazar_abono_prueba',pid)
    return redirect('/admin/nucleo')

MIGRATION_BATCHES=Table('rep_migration_batches',m,
    Column('id',String(36),primary_key=True),
    Column('digest',String(64),unique=True,nullable=False),
    Column('source',String(150),nullable=False),
    Column('created',Integer,nullable=False),
    Column('actor',ForeignKey('rep_users.id'),nullable=False),
    Column('state',String(20),nullable=False),
    Column('reviewed_by',ForeignKey('rep_users.id')),
    Column('reviewed_at',Integer),
    CheckConstraint("state IN ('pending','reviewed','rejected')"))
MIGRATION_ROWS=Table('rep_migration_rows',m,
    Column('id',String(36),primary_key=True),
    Column('batch_id',ForeignKey('rep_migration_batches.id'),nullable=False),
    Column('line',Integer,nullable=False),
    Column('email',String(200),nullable=False),
    Column('name',String(150),nullable=False),
    Column('category',String(30),nullable=False),
    Column('reference',String(150),nullable=False),
    Column('state',String(30),nullable=False),
    UniqueConstraint('batch_id','line'))

EXPORT_TABLES=(users,courses,lessons,questions,enroll,progress,certs,ORDERS,CLAIMS,SLOTS,TASKS,TERMS,POLICIES,ACADEMIC,PAYMENTS,EVENT_RATES,EVENT_SIGNUPS,PAYPHONE_ATTEMPTS,NOTICES,CERT_METADATA,CERT_REGISTRY,COACH_PLANS,COACH_RUNS,MAIL_QUEUE,MAIL_BATCHES,MAIL_DELIVERIES,MAIL_PROBES,MIGRATION_BATCHES,MIGRATION_ROWS,audit)
def portable_export(c):
    data={}
    for table in EXPORT_TABLES:
        columns=[x for x in table.c if not(table is users and x.name=='password')]
        rows=[dict(x) for x in c.execute(select(*columns).order_by(*table.primary_key.columns)).mappings()]
        if table is users and any(not x['email'].endswith('.test') for x in rows): raise HTTPException(409,'Exportación bloqueada: piloto solo sintético.')
        data[table.name]=rows
    payload={'format':'rep-portable-data','version':1,'synthetic_only':True,'tables':data}
    encoded=json.dumps(payload,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()
    return {'payload':payload,'sha256':hashlib.sha256(encoded).hexdigest()}

@app.get('/admin/nucleo/exportar')
def export_core(req:Request):
    demo_user(req,True)
    with engine.connect() as c:
        if engine.dialect.name=='postgresql': c=c.execution_options(isolation_level='REPEATABLE READ')
        with c.begin(): data=portable_export(c)
    return JSONResponse(data,headers={'Content-Disposition':'attachment; filename="REP-datos-prueba.json"','Cache-Control':'no-store'})

@app.get('/admin/finanzas')
def finance_admin(req:Request):
    demo_user(req,True)
    with engine.connect() as c:
        if engine.dialect.name=='postgresql':
            c=c.execution_options(isolation_level='REPEATABLE READ')
        with c.begin():
            def total(table,column,*filters):
                return int(c.scalar(select(func.coalesce(func.sum(column),0)).select_from(table).where(*filters)))
            academic_total=total(ACADEMIC,ACADEMIC.c.total)
            academic_verified=total(ACADEMIC,ACADEMIC.c.verified)
            academic_pending=total(PAYMENTS,PAYMENTS.c.amount,PAYMENTS.c.state=='pendiente')
            service_total=total(ORDERS,ORDERS.c.amount)
            service_verified=total(ORDERS,ORDERS.c.amount,ORDERS.c.status=='conciliado_prueba')
            service_pending=total(ORDERS,ORDERS.c.amount,ORDERS.c.status=='comprobante_pendiente_verificar')
            certificate_total=total(certs,certs.c.price_cents)
            certificate_verified=total(certs,certs.c.price_cents,certs.c.status=='pago_verificado_revision_final')
            certificate_pending=total(certs,certs.c.price_cents,certs.c.status=='pendiente_de_verificacion')
            active=sum(active_member(c,x) for x in c.execute(select(TERMS.c.user_id).distinct()).scalars())
            rows=c.execute(select(courses.c.title,func.count(ACADEMIC.c.id),func.coalesce(func.sum(ACADEMIC.c.total),0),func.coalesce(func.sum(ACADEMIC.c.verified),0)).select_from(courses.join(ACADEMIC,courses.c.id==ACADEMIC.c.course_id)).group_by(courses.c.id,courses.c.title).order_by(courses.c.title)).all()
    verified=academic_verified+service_verified+certificate_verified
    nominal=academic_total+service_total+certificate_total
    pending=academic_pending+service_pending+certificate_pending
    body='<h1>REP Finanzas</h1><p class="info">PILOTO: cifras acumuladas ficticias, no ingresos reales. Los pendientes forman parte del saldo, no se suman al total.</p><div class="grid">'
    for label,value in [('Órdenes y solicitudes',money(nominal)),('Verificado en prueba',money(verified)),('Pendiente de revisión',money(pending)),('Saldo nominal no verificado',money(nominal-verified)),('Membresías vigentes de prueba',str(active))]:
        body+=f'<article class="tile"><h2>{esc(value)}</h2>{esc(label)}</article>'
    body+='</div><h2>Desglose por concepto</h2><div class="panel">'
    for label,n,v,p in [('Formaciones',academic_total,academic_verified,academic_pending),('Servicios y membresías',service_total,service_verified,service_pending),('Certificados',certificate_total,certificate_verified,certificate_pending)]:
        body+=f'<p>{esc(label)}: total {money(n)} · verificado {money(v)} · pendiente {money(p)} · saldo {money(n-v)}</p>'
    body+='</div><h2>Órdenes académicas por formación</h2><div class="panel">'
    for title,count,n,v in rows:
        body+=f'<p>{esc(title)} · {count} órdenes · total {money(n)} · verificado {money(v)} · saldo {money(n-v)}</p>'
    body+='</div><p>Los importes no constituyen facturación fiscal ni un estado contable. No se incluyen proyecciones ni devoluciones.</p>'+link('/admin/nucleo','Volver a REP Core')
    return page(req,'REP Finanzas',body)

@app.post('/mi-membresia/renovar')
async def renew_membership(req:Request):
    u=demo_user(req);await readform(req)
    if u['role'] not in ('student','professional'):
        raise HTTPException(403,'Perfil no elegible.')
    try:
        with engine.begin() as c:
            c.execute(select(users.c.id).where(users.c.id==u['id']).with_for_update()).first()
            if active_member(c,u['id']):
                raise HTTPException(409,'La membresía sigue vigente.')
            last=c.execute(select(TERMS).where(TERMS.c.user_id==u['id']).order_by(TERMS.c.end_day.desc()).limit(1)).mappings().first()
            if not last or last['end_day']>today():
                raise HTTPException(409,'No existe una vigencia vencida.')
            base='membresia-estudiante' if u['role']=='student' else 'membresia-profesional'
            # One renewal per expired term, independent of calendar-year boundary.
            count=c.scalar(select(func.count()).select_from(TERMS).where(TERMS.c.user_id==u['id']))
            if not 1<=count<=9999:
                raise HTTPException(409,'Historial requiere revisión administrativa.')
            sku=base+'-ren-'+str(count).zfill(4)
            oid=uid()
            c.execute(insert(ORDERS).values(id=oid,user_id=u['id'],sku=sku,amount=product_for(sku)[1],status='solicitud',created=now()))
            log(c,u['id'],'orden_renovacion_prueba',oid)
    except IntegrityError:
        raise HTTPException(409,'Ya existe una orden de renovación para esta vigencia.')
    return redirect('/operaciones')

@app.get('/admin/inscripciones')
def event_admin(req:Request):
    demo_user(req,True)
    with engine.connect() as c:
        drafts=[dict(x,policy=policy(c,x['id']),rate=event_rate(c,x['id'])) for x in c.execute(select(courses).where(courses.c.published==0)).mappings() if policy(c,x['id'])['mode']=='paid']
        rows=c.execute(select(EVENT_SIGNUPS,users.c.email,courses.c.title,ACADEMIC.c.verified).join(users,users.c.id==EVENT_SIGNUPS.c.user_id).join(courses,courses.c.id==EVENT_SIGNUPS.c.course_id).outerjoin(ACADEMIC,(ACADEMIC.c.user_id==EVENT_SIGNUPS.c.user_id)&(ACADEMIC.c.course_id==EVENT_SIGNUPS.c.course_id)).order_by(EVENT_SIGNUPS.c.created.desc()).limit(200)).mappings().all()
    body='<h1>Inscripciones REP</h1><p class="info">Solo registros ficticios. Configura tarifas antes de publicar. La modalidad en vivo no habilita materiales privados.</p><h2>Tarifas por formación</h2>'
    for x in drafts:
        rate=x['rate']
        body+=form(req,'/admin/inscripciones/'+x['id'],f'<h3>{esc(x["title"])}</h3><p>Tarifa general: {money(x["policy"]["total"])}</p>'+field('Tarifa miembro USD','member','number',str(rate['member_total']/100) if rate else '',extra='required min="0.01" step="0.01"')+'<label><input type="checkbox" name="live" '+('checked' if rate and rate['free_live'] else '')+'> Ofrecer participación en vivo gratuita</label>','Guardar tarifa')
    body+='<h2>Últimas 200 inscripciones</h2><div class="panel">'
    for r in rows:
        state='Registro en vivo' if r['mode']=='live' else ('Pago completo' if r['verified']==r['quoted_total'] else 'Pago pendiente o parcial')
        body+=f'<p>{esc(r["title"])} · {esc(r["email"])} · {"Miembro" if r["member_at_signup"] else "General"} · {money(r["quoted_total"])} · {state}</p>'
    return page(req,'Inscripciones',body+'</div>')

@app.post('/admin/inscripciones/{cid}')
async def event_set_rate(req:Request,cid:str):
    u=demo_user(req,True);d=await readform(req);amount=cents(d.get('member',''))
    with engine.begin() as c:
        draft(c,cid);p=policy(c,cid)
        if p['mode']!='paid' or not 0<amount<=p['total'] or amount<p['deposit']:
            raise HTTPException(400,'Tarifa incompatible con la política académica.')
        vals=dict(member_total=amount,free_live=int(d.get('live')=='on'))
        if not c.execute(update(EVENT_RATES).where(EVENT_RATES.c.course_id==cid).values(**vals)).rowcount:
            c.execute(insert(EVENT_RATES).values(course_id=cid,**vals))
        log(c,u['id'],'tarifa_evento_prueba',cid)
    return redirect('/admin/inscripciones')

@app.get('/inscripcion/{cid}')
def event_page(req:Request,cid:str):
    u=req.state.user
    with engine.connect() as c:
        x=getcourse(c,cid);p=policy(c,cid);rate=event_rate(c,cid)
        if not rate: raise HTTPException(404,'Inscripción interna no configurada.')
        member=bool(u and active_member(c,u['id']))
        s=event_signup(c,cid,u['id']) if u else None
        a=academic_order(c,cid,u['id']) if u else None
        unlocked=bool(u and a and entitlement(c,cid,u['id']))
    body=f'<h1>{esc(x["title"])}</h1><p class="info">Inscripción piloto. No se realizan cobros reales.</p><p>General {money(p["total"])} · Miembros {money(rate["member_total"])}</p>'
    if not u:
        body+=link('/ingresar','Iniciar sesión')+link('/registro','Crear cuenta')+link('/curso/'+cid,'Volver a la formación')
    else:
        body+='<p>'+('Membresía vigente verificada' if member else 'Tarifa general: sin membresía vigente')+'</p>'
        if s:
            body+=f'<p>Inscripción registrada · {esc(s["mode"])} · {money(s["quoted_total"])}</p>'
            if s['mode']=='academic':
                body+=f'<p>Pago verificado: {money(a["verified"] if a else 0)} · Saldo: {money(s["quoted_total"]-(a["verified"] if a else 0))}</p>'
                body+=link('/curso/'+cid+'/pagos','Consultar pagos')
                if unlocked: body+='<p class="info">Acceso académico habilitado.</p>'+link('/curso/'+cid,'Entrar al aula','btn')
                else: body+='<p>Acceso pendiente de conciliación.</p>'
            else: body+='<p class="info">Registro gratuito confirmado. No incluye acceso a materiales privados.</p>'
        if not s or s['mode']=='live':
            if not s and rate['free_live']:
                body+=form(req,'/inscripcion/'+cid,'<input type="hidden" name="mode" value="live">','Inscripción gratuita en vivo')
            body+=form(req,'/inscripcion/'+cid,'<input type="hidden" name="mode" value="academic">','Acceso académico '+money(rate['member_total'] if member else p['total']))
    return page(req,'Inscripción REP',body)

@app.post('/inscripcion/{cid}')
async def event_register(req:Request,cid:str):
    u=demo_user(req);d=await readform(req);mode=d.get('mode')
    if u['role'] not in ('student','professional') or mode not in ('live','academic'):
        raise HTTPException(400,'Modalidad o perfil no válido.')
    try:
        with engine.begin() as c:
            c.execute(select(users.c.id).where(users.c.id==u['id']).with_for_update()).first()
            getcourse(c,cid);p=policy(c,cid);rate=event_rate(c,cid)
            if not rate or p['mode']!='paid' or not 0<rate['member_total']<=p['total'] or rate['member_total']<p['deposit']:
                raise HTTPException(409,'Tarifas no configuradas correctamente.')
            s=event_signup(c,cid,u['id'])
            if s and (s['mode']=='academic' or mode=='live'):
                raise HTTPException(409,'Ya tienes una inscripción en esta modalidad.')
            if academic_order(c,cid,u['id']): raise HTTPException(409,'Ya tienes una orden académica.')
            if mode=='live' and not rate['free_live']: raise HTTPException(403,'Modalidad gratuita no disponible.')
            member=active_member(c,u['id'])
            price=(rate['member_total'] if member else p['total']) if mode=='academic' else 0
            vals=dict(mode=mode,member_at_signup=int(member),quoted_total=price,created=now())
            if s: c.execute(update(EVENT_SIGNUPS).where(EVENT_SIGNUPS.c.course_id==cid,EVENT_SIGNUPS.c.user_id==u['id']).values(**vals))
            else: c.execute(insert(EVENT_SIGNUPS).values(course_id=cid,user_id=u['id'],**vals))
            if mode=='academic':
                oid=uid()
                c.execute(insert(ACADEMIC).values(id=oid,user_id=u['id'],course_id=cid,total=price,verified=0,created=now()))
                log(c,u['id'],'orden_academica_evento_prueba',oid)
            log(c,u['id'],'inscripcion_evento_prueba',cid)
            notify(c,u['id'],'inscripcion',cid+':'+mode,'Inscripción REP registrada','Modalidad: '+mode+' · Importe contratado: '+money(price)+'. Registro de prueba.','/inscripcion/'+cid)
    except IntegrityError: raise HTTPException(409,'Inscripción duplicada.')
    return redirect('/inscripcion/'+cid)

@app.get('/curso/{cid}/payphone')
def payphone_page(req:Request,cid:str):
    u=demo_user(req)
    with engine.connect() as c:
        x=getcourse(c,cid);a=academic_order(c,cid,u['id'])
        if not a: raise HTTPException(404,'Orden no disponible.')
        attempts=c.execute(select(PAYPHONE_ATTEMPTS).where(PAYPHONE_ATTEMPTS.c.order_id==a['id']).order_by(PAYPHONE_ATTEMPTS.c.created.desc())).mappings().all()
    body=f'<h1>PayPhone · {esc(x["title"])}</h1><p class="info">Simulador local: no conectado a PayPhone. No ingrese tarjetas ni datos reales.</p><p>Saldo: {money(a["total"]-a["verified"])}</p>'
    if a['verified']<a['total']:
        body+=form(req,'/curso/'+cid+'/payphone','','Preparar pago simulado del saldo')
    for attempt in attempts:
        body+=f'<p>{esc(attempt["id"])} · {money(attempt["amount"])} · {esc(attempt["state"])}</p>'
    return page(req,'PayPhone piloto',body+link('/curso/'+cid+'/pagos','Volver a pagos'))

@app.post('/curso/{cid}/payphone')
async def prepare_payphone(req:Request,cid:str):
    u=demo_user(req);await readform(req)
    with engine.begin() as c:
        getcourse(c,cid)
        a=c.execute(select(ACADEMIC).where(ACADEMIC.c.course_id==cid,ACADEMIC.c.user_id==u['id']).with_for_update()).mappings().first()
        if not a or a['total']<=a['verified']: raise HTTPException(409,'No existe saldo pendiente.')
        if policy(c,cid)['mode']=='member' and active_member(c,u['id']): raise HTTPException(409,'Membresía vigente cubre este curso.')
        if c.execute(select(PAYMENTS).where(PAYMENTS.c.order_id==a['id'],PAYMENTS.c.state=='pendiente')).first(): raise HTTPException(409,'Existe un comprobante pendiente.')
        if c.execute(select(PAYPHONE_ATTEMPTS).where(PAYPHONE_ATTEMPTS.c.order_id==a['id'],PAYPHONE_ATTEMPTS.c.state=='preparado')).first(): raise HTTPException(409,'Ya existe un intento preparado.')
        aid=uid();c.execute(insert(PAYPHONE_ATTEMPTS).values(id=aid,order_id=a['id'],amount=a['total']-a['verified'],state='preparado',created=now()))
        log(c,u['id'],'payphone_preparado_prueba',aid)
    return redirect('/curso/'+cid+'/payphone')

@app.get('/admin/payphone')
def payphone_admin(req:Request):
    demo_user(req,True)
    with engine.connect() as c:
        rows=c.execute(select(PAYPHONE_ATTEMPTS,courses.c.title).join(ACADEMIC,ACADEMIC.c.id==PAYPHONE_ATTEMPTS.c.order_id).join(courses,courses.c.id==ACADEMIC.c.course_id).order_by(PAYPHONE_ATTEMPTS.c.created.desc()).limit(100)).mappings().all()
    body='<h1>PayPhone · simulador</h1><p class="info">Respuestas generadas localmente. No equivalen a transacciones del proveedor.</p>'
    for r in rows:
        body+=f'<p>{esc(r["title"])} · {money(r["amount"])} · {esc(r["state"])}</p>'
        if r['state']=='preparado':
            body+=form(req,'/admin/payphone/'+r['id'], '<label>Resultado ficticio</label><select name="result"><option value="approved">Aprobado</option><option value="cancelled">Cancelado</option><option value="mismatch">Importe incorrecto</option></select>','Simular respuesta')
    return page(req,'PayPhone piloto',body)

@app.post('/admin/payphone/{aid}')
async def simulate_payphone(req:Request,aid:str):
    from rep_ops import payphone_match
    import secrets
    u=demo_user(req,True);d=await readform(req);result=d.get('result')
    if result not in ('approved','cancelled','mismatch'): raise HTTPException(400,'Resultado no válido.')
    try:
        with engine.begin() as c:
            attempt=c.execute(select(PAYPHONE_ATTEMPTS).where(PAYPHONE_ATTEMPTS.c.id==aid).with_for_update()).mappings().first()
            if not attempt or attempt['state']!='preparado': raise HTTPException(409,'Intento ya procesado o inexistente.')
            a=c.execute(select(ACADEMIC).where(ACADEMIC.c.id==attempt['order_id']).with_for_update()).mappings().one()
            tx=secrets.randbelow(2000000000)+1
            response={'statusCode':2 if result=='cancelled' else 3,'transactionStatus':'Canceled' if result=='cancelled' else 'Approved','clientTransactionId':aid,'transactionId':tx,'amount':attempt['amount']+(1 if result=='mismatch' else 0),'currency':'USD','authorizationCode':'SIMULATED'}
            if not payphone_match(response,aid,attempt['amount'],tx):
                c.execute(update(PAYPHONE_ATTEMPTS).where(PAYPHONE_ATTEMPTS.c.id==aid).values(state='rechazado',transaction_id=tx))
                log(c,u['id'],'payphone_rechazado_prueba',aid)
            else:
                if a['total']-a['verified']!=attempt['amount'] or (policy(c,a['course_id'])['mode']=='member' and active_member(c,a['user_id'])) or c.execute(select(PAYMENTS).where(PAYMENTS.c.order_id==a['id'],PAYMENTS.c.state=='pendiente')).first():
                    raise HTTPException(409,'Saldo o comprobantes cambiaron; no se aplica el pago.')
                pid=uid();ref='SIM-PP-'+str(tx);claim(c,ref,pid)
                c.execute(insert(PAYMENTS).values(id=pid,order_id=a['id'],reference=ref,amount=attempt['amount'],state='verificado_prueba',reviewed_by=u['id'],reviewed_at=now(),created=now()))
                c.execute(update(ACADEMIC).where(ACADEMIC.c.id==a['id']).values(verified=a['total']))
                c.execute(update(PAYPHONE_ATTEMPTS).where(PAYPHONE_ATTEMPTS.c.id==aid).values(state='aprobado_prueba',transaction_id=tx))
                cid=a['course_id'];userid=a['user_id'];signup=event_signup(c,cid,userid)
                if signup and signup['mode']=='academic' and entitlement(c,cid,userid):
                    getcourse(c,cid)
                    if not c.execute(select(enroll).where(enroll.c.course_id==cid,enroll.c.user_id==userid)).first():
                        c.execute(insert(enroll).values(course_id=cid,user_id=userid,created=now(),score=-1))
                        log(c,u['id'],'matricula_automatica_prueba',cid)
                        notify(c,userid,'acceso',cid,'Acceso académico habilitado','Tu formación de prueba está disponible en el campus.','/curso/'+cid)
                log(c,u['id'],'payphone_aprobado_prueba',aid)
                notify(c,a['user_id'],'pago',pid,'Pago simulado verificado','Saldo de prueba liquidado: '+money(attempt['amount']),'/curso/'+cid+'/pagos')
    except IntegrityError: raise HTTPException(409,'Identificador duplicado; no se aplica el pago.')
    return redirect('/admin/payphone')

@app.get('/mis-notificaciones')
def notices_page(req:Request):
    u=demo_user(req)
    with engine.connect() as c:
        rows=c.execute(select(NOTICES).where(NOTICES.c.user_id==u['id']).order_by(NOTICES.c.created.desc(),NOTICES.c.id).limit(100)).mappings().all()
    body='<h1>Mis notificaciones</h1><p class="info">Bandeja interna de prueba. No se han enviado correos.</p>'
    for r in rows:
        body+=f'<article class="panel"><h3>{esc(r["subject"])}</h3><p>{esc(r["message"])}</p>'+link(r['href'],'Consultar')
        if not r['read_at']: body+=form(req,'/mis-notificaciones/'+r['id']+'/leer','','Marcar como leída')
        body+='</article>'
    return page(req,'Notificaciones',body if rows else body+'<p>Sin notificaciones.</p>')

@app.post('/mis-notificaciones/{nid}/leer')
async def read_notice(req:Request,nid:str):
    u=demo_user(req);await readform(req)
    with engine.begin() as c:
        r=c.execute(update(NOTICES).where(NOTICES.c.id==nid,NOTICES.c.user_id==u['id'],NOTICES.c.read_at.is_(None)).values(read_at=now()))
        if not r.rowcount: raise HTTPException(404,'Notificación no disponible.')
    return redirect('/mis-notificaciones')

@app.get('/admin/notificaciones')
def notices_admin(req:Request):
    demo_user(req,True)
    with engine.connect() as c:
        rows=c.execute(select(NOTICES,users.c.email).join(users,users.c.id==NOTICES.c.user_id).order_by(NOTICES.c.created.desc(),NOTICES.c.id).limit(200)).mappings().all()
    body='<h1>Centro de notificaciones REP</h1><p class="info">Historial interno de prueba. El transporte de correo está desactivado.</p>'
    for r in rows:
        body+=f'<article class="panel"><h3>{esc(r["subject"])}</h3><p>{esc(r["email"])} · {"Leída" if r["read_at"] else "No leída"} · Sin envío externo</p><p>{esc(r["message"])}</p></article>'
    return page(req,'Administración de notificaciones',body)

@app.get('/admin/certificacion')
def signature_admin(req:Request):
    demo_user(req,True)
    with engine.connect() as c:
        cs=c.execute(select(courses).where(courses.c.published==1).order_by(courses.c.title)).mappings().all()
        rs=c.execute(select(certs,users.c.name,courses.c.title).join(users,users.c.id==certs.c.user_id).join(courses,courses.c.id==certs.c.course_id).where(certs.c.status.in_(['pago_verificado_revision_final','revision_final_sin_cobro_adicional']))).mappings().all()
        regs=c.execute(select(CERT_REGISTRY).order_by(CERT_REGISTRY.c.created.desc()).limit(100)).mappings().all()
    body='<h1>REP Signature</h1><p class="info">Registro de demostración. No emite certificados oficiales ni firmas electrónicas.</p><h2>Ficha académica de certificación</h2>'
    for x in cs:
        body+=form(req,'/admin/certificacion/ficha/'+x['id'],f'<h3>{esc(x["title"])}</h3>'+field('Inicio','start','date')+field('Finalización','end','date')+'<label>Modalidad</label><select name="modality"><option>Virtual</option><option>Presencial</option><option>Híbrida</option></select><label>Temario completo</label><textarea name="syllabus" required maxlength="8000"></textarea><label>Competencias</label><textarea name="competencies" required maxlength="4000"></textarea>','Guardar ficha de prueba')
    body+='<h2>Solicitudes elegibles para revisión</h2>'
    for r in rs:
        body+=form(req,'/admin/certificacion/emitir/'+r['id'],f'<p>{esc(r["name"])} · {esc(r["title"])}</p><label><input type="checkbox" name="confirm" required> Confirmo revisión académica, fechas, horas y requisitos de prueba.</label>','Registrar certificado de demostración')
    body+='<h2>Registro y revocación</h2>'
    for r in regs:
        body+='<p>'+link('/certificacion/validar/'+r['id'],r['id'])+'</p>'
        if not r['revoked_at']: body+=form(req,'/admin/certificacion/revocar/'+r['id'],field('Motivo','reason',extra='required maxlength="500"'),'Revocar registro de prueba')
    return page(req,'REP Signature',body)

@app.post('/admin/certificacion/ficha/{cid}')
async def signature_metadata(req:Request,cid:str):
    u=demo_user(req,True);d=await readform(req)
    try:
        start=date.fromisoformat(d.get('start',''));end=date.fromisoformat(d.get('end',''))
    except ValueError: raise HTTPException(400,'Fechas inválidas.')
    modality=d.get('modality');syllabus=d.get('syllabus','').strip();competencies=d.get('competencies','').strip()
    if start>end or modality not in ('Virtual','Presencial','Híbrida') or not 1<=len(syllabus)<=8000 or not 1<=len(competencies)<=4000:
        raise HTTPException(400,'Ficha académica incompleta.')
    with engine.begin() as c:
        c.execute(select(courses.c.id).where(courses.c.id==cid).with_for_update()).first()
        getcourse(c,cid)
        if c.execute(select(CERT_REGISTRY.c.id).join(certs,certs.c.id==CERT_REGISTRY.c.request_id).where(certs.c.course_id==cid)).first():
            raise HTTPException(409,'Ficha bloqueada por historial de emisión.')
        vals=dict(start_day=start.isoformat(),end_day=end.isoformat(),modality=modality,syllabus=syllabus,competencies=competencies)
        if not c.execute(update(CERT_METADATA).where(CERT_METADATA.c.course_id==cid).values(**vals)).rowcount:
            c.execute(insert(CERT_METADATA).values(course_id=cid,**vals))
        log(c,u['id'],'ficha_certificacion_prueba',cid)
    return redirect('/admin/certificacion')

@app.post('/admin/certificacion/emitir/{rid}')
async def signature_issue(req:Request,rid:str):
    u=demo_user(req,True);d=await readform(req)
    if d.get('confirm')!='on': raise HTTPException(400,'Revisión explícita requerida.')
    try:
        with engine.begin() as c:
            r=c.execute(select(certs).where(certs.c.id==rid).with_for_update()).mappings().first()
            if not r or r['status'] not in ('pago_verificado_revision_final','revision_final_sin_cobro_adicional'):
                raise HTTPException(409,'Solicitud no elegible.')
            cid=r['course_id'];userid=r['user_id']
            c.execute(select(courses.c.id).where(courses.c.id==cid).with_for_update()).first()
            x=getcourse(c,cid);require_entitlement(c,cid,userid)
            person=c.execute(select(users).where(users.c.id==userid)).mappings().one()
            if not person['email'].endswith('.test'): raise HTTPException(403,'Solo identidad sintética.')
            meta=c.execute(select(CERT_METADATA).where(CERT_METADATA.c.course_id==cid)).mappings().first()
            e=c.execute(select(enroll).where(enroll.c.user_id==userid,enroll.c.course_id==cid)).mappings().first()
            ls=c.execute(select(lessons.c.id).where(lessons.c.course_id==cid)).scalars().all()
            done=set(c.execute(select(progress.c.lesson_id).where(progress.c.user_id==userid)).scalars())
            if not meta or meta['end_day']>today() or not e or e['score']<70 or not ls or not set(ls)<=done or x['hours']<=0:
                raise HTTPException(409,'Faltan fechas, horas o requisitos académicos.')
            if r['status']=='revision_final_sin_cobro_adicional':
                if not included_certificate(c,cid,userid): raise HTTPException(409,'Pago académico incompleto.')
            elif not r['payment_ref'] or not c.execute(select(CLAIMS).where(CLAIMS.c.reference==r['payment_ref'],CLAIMS.c.object_id==rid)).first():
                raise HTTPException(409,'Pago no conciliado.')
            code=uid()
            snapshot=dict(name=person['name'],title=x['title'],hours=x['hours'],score=e['score'],issued=today(),start=meta['start_day'],end=meta['end_day'],modality=meta['modality'],syllabus=meta['syllabus'],competencies=meta['competencies'])
            c.execute(insert(CERT_REGISTRY).values(id=code,request_id=rid,snapshot=json.dumps(snapshot,ensure_ascii=False),issued_by=u['id'],created=now()))
            log(c,u['id'],'certificado_demostracion',code)
            notify(c,userid,'certificado',code,'Registro de certificación disponible','Consulta tu registro de demostración. No tiene validez oficial.','/certificacion/validar/'+code)
    except IntegrityError: raise HTTPException(409,'La solicitud ya tiene un registro.')
    return redirect('/admin/certificacion')

@app.get('/mis-certificados')
def signature_personal(req:Request):
    u=demo_user(req)
    with engine.connect() as c:
        rows=c.execute(select(CERT_REGISTRY).join(certs,certs.c.id==CERT_REGISTRY.c.request_id).where(certs.c.user_id==u['id'])).mappings().all()
    body='<h1>Mis certificados REP Signature</h1><p class="info">Registros de demostración sin validez oficial.</p>'
    for r in rows:
        body+='<p>'+esc(json.loads(r['snapshot'])['title'])+' · '+link('/certificacion/validar/'+r['id'],'Consultar registro')+(' · '+link('/certificacion/descargar/'+r['id'],'Descargar PDF de prueba') if not r['revoked_at'] else ' · REVOCADO')+'</p>'
        if not r['revoked_at']:
            body+=form(req,'/certificacion/social/'+r['id'],'<label>Formato de logro académico</label><select name="layout"><option value="square">Instagram / WhatsApp (cuadrado)</option><option value="landscape">LinkedIn / Facebook (horizontal)</option></select><label><input type="checkbox" name="confirm" required> Deseo descargar una imagen de prueba con mi nombre y formación. Compartirla es voluntario.</label>','Descargar logro académico')
    return page(req,'Mis certificados',body)

@app.get('/certificacion/validar/{code}')
def signature_validate(req:Request,code:str):
    u=demo_user(req)
    with engine.connect() as c:
        r=c.execute(select(CERT_REGISTRY,certs.c.user_id).join(certs,certs.c.id==CERT_REGISTRY.c.request_id).where(CERT_REGISTRY.c.id==code)).mappings().first()
    if not r or (u['role']!='admin' and r['user_id']!=u['id']): raise HTTPException(404,'Registro no disponible.')
    s=json.loads(r['snapshot'])
    body='<h1>REP Signature · Validación</h1><p class="info">MODELO DE PRUEBA SIN VALIDEZ DOCUMENTAL · '+('REVOCADO' if r['revoked_at'] else 'REGISTRO DE DEMOSTRACIÓN')+'</p><div class="panel">'
    for label,key in [('Titular','name'),('Formación','title'),('Inicio','start'),('Finalización','end'),('Emisión','issued'),('Horas','hours'),('Modalidad','modality'),('Calificación %','score'),('Temario','syllabus'),('Competencias','competencies')]:
        body+=f'<p><strong>{label}:</strong> {esc(s[key])}</p>'
    return page(req,'Validación de prueba',body+'<p>Código: '+esc(code)+'</p></div>'+ (link('/certificacion/descargar/'+code,'Descargar PDF de prueba','btn') if not r['revoked_at'] else ''))

@app.post('/certificacion/social/{code}')
async def signature_social(req:Request,code:str):
    from fastapi.responses import Response
    from social_card import generate_card
    u=demo_user(req); d=await readform(req)
    layout=d.get('layout')
    if layout not in ('square','landscape') or d.get('confirm')!='on':
        raise HTTPException(400,'Selecciona formato y confirma la descarga voluntaria.')
    with engine.begin() as c:
        r=c.execute(select(CERT_REGISTRY,certs.c.user_id).join(certs,certs.c.id==CERT_REGISTRY.c.request_id).where(CERT_REGISTRY.c.id==code).with_for_update()).mappings().first()
        if not r or r['user_id']!=u['id']: raise HTTPException(404,'Registro no disponible.')
        if r['revoked_at']: raise HTTPException(409,'Certificado revocado.')
        s=json.loads(r['snapshot'])
        try:
            data=generate_card({k:s[k] for k in ('name','title','hours')},layout)
        except ValueError: raise HTTPException(422,'El contenido excede el formato gráfico. Contacta a soporte.')
        log(c,u['id'],'descarga_social_prueba',code)
    return Response(data,media_type='image/png',headers={'Content-Disposition':'attachment; filename="REP-Logro-'+layout+'.png"','Cache-Control':'private, no-store','X-Content-Type-Options':'nosniff'})

@app.get('/certificacion/descargar/{code}')
def signature_download(req:Request,code:str):
    from fastapi.responses import Response
    from signature_pdf import generate
    u=demo_user(req)
    with engine.begin() as c:
        r=c.execute(select(CERT_REGISTRY,certs.c.user_id).join(certs,certs.c.id==CERT_REGISTRY.c.request_id).where(CERT_REGISTRY.c.id==code).with_for_update()).mappings().first()
        if not r or (u['role']!='admin' and r['user_id']!=u['id']): raise HTTPException(404,'Registro no disponible.')
        if r['revoked_at']: raise HTTPException(409,'Certificado revocado. Descarga bloqueada.')
        data=generate(json.loads(r['snapshot']),r['id'])
        log(c,u['id'],'descarga_certificado_prueba',code)
    return Response(data,media_type='application/pdf',headers={'Content-Disposition':'attachment; filename="REP-Signature-'+code+'.pdf"','Cache-Control':'private, no-store','X-Content-Type-Options':'nosniff'})

@app.post('/admin/certificacion/revocar/{code}')
async def signature_revoke(req:Request,code:str):
    u=demo_user(req,True);d=await readform(req);reason=d.get('reason','').strip()
    if not 1<=len(reason)<=500: raise HTTPException(400,'Motivo requerido.')
    with engine.begin() as c:
        if not c.execute(update(CERT_REGISTRY).where(CERT_REGISTRY.c.id==code,CERT_REGISTRY.c.revoked_at.is_(None)).values(revoked_at=now(),revoked_by=u['id'],reason=reason)).rowcount:
            raise HTTPException(409,'Registro inexistente o revocado.')
        log(c,u['id'],'revocar_certificado_prueba',code)
    return redirect('/admin/certificacion')

MAIL_ORIGIN='https://rep-admin-staging-z0zd.onrender.com'

def mail_preview(row):
    # Internal paths only. Never construct a redirect from external input.
    import re
    href=row['href']
    if not re.fullmatch(r'/[a-zA-Z0-9/_-]*',href) or href.startswith('//'): href='/mi-espacio'
    url=MAIL_ORIGIN+href
    return ('<!doctype html><html lang="es"><meta charset="utf-8"><body style="margin:0;background:#eef3f7;font-family:Arial,sans-serif;color:#18354a">'
            '<table role="presentation" width="100%" cellspacing="0" cellpadding="20"><tr><td align="center">'
            '<table role="presentation" width="100%" style="max-width:600px;background:#fff;border:1px solid #d9e4ec" cellspacing="0" cellpadding="24">'
            '<tr><td style="background:#123955;color:white;font-size:22px;font-weight:bold">REP | Instituto de Capacitación</td></tr>'
            '<tr><td><p style="font-size:12px;color:#946b12">VISTA PREVIA DE PRUEBA · NO ENVIADO</p><h1 style="font-size:24px;color:#123955">'+esc(row['subject'])+'</h1>'
            '<p>Hola, '+esc(row['name'])+':</p><p style="line-height:1.6">'+esc(row['message'])+'</p>'
            '<p><a href="'+esc(url)+'" style="display:inline-block;padding:12px 20px;background:#146b9d;color:white;text-decoration:none;border-radius:6px">Consultar en mi campus REP</a></p>'
            '<p style="font-size:12px;color:#526979">Red Ecuatoriana de Psicólogos · Comunicación de demostración. No compartas credenciales ni realices pagos.</p>'
            '</td></tr></table></td></tr></table></body></html>')

def mail_row(c,nid):
    return c.execute(select(MAIL_QUEUE,NOTICES.c.subject,NOTICES.c.message,NOTICES.c.href,users.c.name,users.c.email).join(NOTICES,NOTICES.c.id==MAIL_QUEUE.c.notice_id).join(users,users.c.id==NOTICES.c.user_id).where(MAIL_QUEUE.c.notice_id==nid)).mappings().first()

@app.get('/admin/mail')
def mail_admin(req:Request):
    demo_user(req,True)
    with engine.connect() as c:
        rows=c.execute(select(MAIL_QUEUE,NOTICES.c.subject,users.c.email).join(NOTICES,NOTICES.c.id==MAIL_QUEUE.c.notice_id).join(users,users.c.id==NOTICES.c.user_id).order_by(MAIL_QUEUE.c.created.desc(),MAIL_QUEUE.c.notice_id).limit(100)).mappings().all()
        counts=dict(c.execute(select(MAIL_QUEUE.c.state,func.count()).group_by(MAIL_QUEUE.c.state)).all())
    body='<h1>REP Mail</h1><p class="info">Transporte externo desactivado. Las vistas previas no son correos enviados.</p><p>Pendientes: '+str(counts.get('pending_test',0))+' · Revisados: '+str(counts.get('previewed_test',0))+' · Cancelados: '+str(counts.get('cancelled_test',0))+'</p>'
    body+=link('/admin/mail/transporte','Control de transporte de prueba')+link('/admin/mail/gmail','Conexión Gmail')
    for r in rows:
        nid=r['notice_id']
        body+='<article class="panel"><h3>'+esc(r['subject'])+'</h3><p>'+esc(r['email'])+' · '+esc(r['state'])+'</p>'+link('/admin/mail/'+nid+'/preview','Vista previa institucional')
        if r['state']=='pending_test':
            body+=form(req,'/admin/mail/'+nid+'/review','<label><input type="checkbox" name="confirm" required> Revisé el mensaje de prueba.</label>','Registrar revisión')
            body+=form(req,'/admin/mail/'+nid+'/cancel','<label><input type="checkbox" name="confirm" required> Cancelar este mensaje.</label>','Cancelar')
        body+='</article>'
    return page(req,'REP Mail',body)

@app.get('/admin/mail/{nid}/preview')
def mail_view(req:Request,nid:str):
    from fastapi.responses import HTMLResponse
    demo_user(req,True)
    with engine.connect() as c: row=mail_row(c,nid)
    if not row or not row['email'].endswith('.test'): raise HTTPException(404,'Mensaje no disponible.')
    return HTMLResponse(mail_preview(row),headers={'Cache-Control':'no-store'})

@app.post('/admin/mail/{nid}/{action}')
async def mail_review(req:Request,nid:str,action:str):
    u=demo_user(req,True);d=await readform(req)
    if nid=='gmail' and action=='probar':
        if d.get('confirm')!='on': raise HTTPException(400,'Confirmación requerida.')
        if not gmail_configured(): raise HTTPException(409,'Autorización Gmail no configurada.')
        day=today()
        try:
            with engine.begin() as c:
                c.execute(insert(MAIL_PROBES).values(day=day,created=now(),actor=u['id'],state='reserved'))
        except IntegrityError: raise HTTPException(409,'Prueba diaria ya reservada. No se reintenta automáticamente.')
        try:
            from starlette.concurrency import run_in_threadpool
            provider_id=await run_in_threadpool(gmail_probe_send)
        except Exception:
            with engine.begin() as c:
                c.execute(update(MAIL_PROBES).where(MAIL_PROBES.c.day==day).values(state='unconfirmed'))
            raise HTTPException(502,'Resultado no confirmado. Revisar Gmail antes de repetir.')
        with engine.begin() as c:
            c.execute(update(MAIL_PROBES).where(MAIL_PROBES.c.day==day).values(state='accepted',provider_id=provider_id))
            log(c,u['id'],'gmail_probe_accepted',day)
        return redirect('/admin/mail/gmail')
    if nid=='transporte' and action=='simular':
        if d.get('confirm')!='on': raise HTTPException(400,'Confirmación requerida.')
        with engine.begin() as c: mail_simulate_batch(c,u['id'])
        return redirect('/admin/mail/transporte')
    if action not in ('review','cancel') or d.get('confirm')!='on': raise HTTPException(400,'Confirmación requerida.')
    state='previewed_test' if action=='review' else 'cancelled_test'
    with engine.begin() as c:
        row=mail_row(c,nid)
        if not row or not row['email'].endswith('.test'): raise HTTPException(404,'Mensaje no disponible.')
        if not c.execute(update(MAIL_QUEUE).where(MAIL_QUEUE.c.notice_id==nid,MAIL_QUEUE.c.state=='pending_test').values(state=state,processed=now(),processed_by=u['id'])).rowcount:
            raise HTTPException(409,'El mensaje ya fue revisado o cancelado.')
        log(c,u['id'],'mail_'+state,nid)
    return redirect('/admin/mail')

@app.get('/admin/mail/transporte')
def mail_transport(req:Request):
    demo_user(req,True)
    with engine.connect() as c:
        batches=c.execute(select(MAIL_BATCHES).order_by(MAIL_BATCHES.c.day.desc()).limit(30)).mappings().all()
        n=c.scalar(select(func.count()).select_from(MAIL_DELIVERIES))
    body='<h1>REP Mail · Transporte de prueba</h1><p class="info">Simulador sin conexión SMTP ni API externa. No entrega correos. Máximo 10 mensajes revisados por día de Ecuador.</p><p>Entregas simuladas: '+str(n)+'</p>'
    body+=form(req,'/admin/mail/transporte/simular','<label><input type="checkbox" name="confirm" required> Confirmo que el lote es sintético y no se enviará.</label>','Simular lote diario')
    for b in batches: body+='<p>'+esc(b['day'])+' · '+str(b['count'])+' mensajes simulados, no enviados</p>'
    return page(req,'Transporte REP Mail',body)

@app.post('/admin/mail/transporte/simular')
async def mail_transport_batch(req:Request):
    u=demo_user(req,True);d=await readform(req)
    if d.get('confirm')!='on': raise HTTPException(400,'Confirmación requerida.')
    with engine.begin() as c: mail_simulate_batch(c,u['id'])
    return redirect('/admin/mail/transporte')

@app.get('/admin/mail/gmail')
def gmail_admin(req:Request):
    demo_user(req,True)
    with engine.connect() as c:
        rows=c.execute(select(MAIL_PROBES).order_by(MAIL_PROBES.c.day.desc()).limit(30)).mappings().all()
    body='<h1>REP Mail · Gmail</h1><p>Remitente y único destinatario de prueba: redecuadorpsicologos@gmail.com</p><p class="info">No se envían mensajes a estudiantes. Una prueba por día; aceptación del proveedor no equivale a entrega en bandeja.</p>'
    body+='<p>Configuración: '+('Disponible para prueba interna' if gmail_configured() else 'Desactivada · requiere autorización OAuth')+'</p>'
    if gmail_configured():
        body+=form(req,'/admin/mail/gmail/probar','<label><input type="checkbox" name="confirm" required> Autorizar un mensaje técnico a la propia cuenta REP.</label>','Ejecutar prueba interna')
    for r in rows: body+='<p>'+esc(r['day'])+' · '+esc(r['state'])+'</p>'
    return page(req,'Conexión Gmail',body)

def migration_parse(raw):
    import csv,io,re
    if not raw or len(raw.encode('utf-8'))>100000: raise HTTPException(400,'CSV vacío o demasiado grande.')
    reader=csv.DictReader(io.StringIO(raw.lstrip('\ufeff')),strict=True)
    if reader.fieldnames!=['email','name','category','reference']:
        raise HTTPException(400,'Encabezado requerido: email,name,category,reference.')
    out=[]
    try:
        for row in reader:
            if len(out)>=500 or None in row or any(v is None for v in row.values()): raise HTTPException(400,'Máximo 500 filas completas.')
            email=row['email'].strip().lower(); name=row['name'].strip(); category=row['category'].strip(); ref=row['reference'].strip()
            if not re.fullmatch(r'[a-z0-9._+-]+@[a-z0-9.-]+\.test',email) or len(email)>200:
                raise HTTPException(400,'Solo correos sintéticos .test. No cargue datos reales.')
            if not name.startswith('QA ') or len(name)>150 or category not in ('member_student','member_professional','participant','payment','certificate','course') or not ref.startswith('QA-') or len(ref)>150:
                raise HTTPException(400,'Campos sintéticos inválidos. Use nombre QA y referencia QA-.')
            out.append(dict(email=email,name=name,category=category,reference=ref))
    except csv.Error: raise HTTPException(400,'CSV inválido.')
    if not out: raise HTTPException(400,'No hay filas.')
    return out

@app.get('/admin/migracion')
def migration_admin(req:Request):
    demo_user(req,True)
    with engine.connect() as c:
        batches=c.execute(select(MIGRATION_BATCHES).order_by(MIGRATION_BATCHES.c.created.desc()).limit(50)).mappings().all()
    body='<h1>REP Migration 4.12</h1><p class="info">Zona de revisión sintética. No crea usuarios, pagos, matrículas ni certificados.</p><p>CSV: email,name,category,reference. Solo nombres QA, correos .test y referencias QA-.</p>'
    body+=form(req,'/admin/migracion/preparar','<label>Fuente de prueba</label><input name="source" required maxlength="150" placeholder="QA Sheets"><label>CSV sintético</label><textarea name="csv" required rows="8"></textarea>','Preparar revisión')
    for b in batches: body+='<p>'+link('/admin/migracion/'+b['id'],b['source'])+' · '+esc(b['state'])+'</p>'
    return page(req,'REP Migration',body)

@app.post('/admin/migracion/preparar')
async def migration_stage(req:Request):
    u=demo_user(req,True);d=await readform(req);source=d.get('source','').strip()
    if not source.startswith('QA ') or len(source)>150: raise HTTPException(400,'Fuente sintética QA requerida.')
    rows=migration_parse(d.get('csv',''))
    digest=hashlib.sha256(json.dumps(rows,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
    bid=uid()
    try:
        with engine.begin() as c:
            c.execute(insert(MIGRATION_BATCHES).values(id=bid,digest=digest,source=source,created=now(),actor=u['id'],state='pending'))
            seen=set()
            for i,row in enumerate(rows,2):
                key=(row['email'],row['category'],row['reference'])
                exists=c.execute(select(users.c.id).where(func.lower(users.c.email)==row['email'])).first()
                previous=c.execute(select(MIGRATION_ROWS.c.id).where(MIGRATION_ROWS.c.email==row['email'],MIGRATION_ROWS.c.category==row['category'],MIGRATION_ROWS.c.reference==row['reference'])).first()
                state='duplicate' if key in seen or previous else 'existing_account' if exists else 'new_review'
                seen.add(key)
                c.execute(insert(MIGRATION_ROWS).values(id=uid(),batch_id=bid,line=i,state=state,**row))
            log(c,u['id'],'migration_stage_test',bid)
    except IntegrityError: raise HTTPException(409,'Lote repetido o conflicto de registro.')
    return redirect('/admin/migracion/'+bid)

@app.get('/admin/migracion/{bid}')
def migration_detail(req:Request,bid:str):
    demo_user(req,True)
    with engine.connect() as c:
        b=c.execute(select(MIGRATION_BATCHES).where(MIGRATION_BATCHES.c.id==bid)).mappings().first()
        if not b: raise HTTPException(404,'Lote no disponible.')
        rows=c.execute(select(MIGRATION_ROWS).where(MIGRATION_ROWS.c.batch_id==bid).order_by(MIGRATION_ROWS.c.line)).mappings().all()
    body='<h1>Revisión de lote</h1><p>'+esc(b['source'])+' · '+esc(b['state'])+'</p>'
    for state in ('new_review','existing_account','duplicate'):
        body+='<p>'+esc(state)+': '+str(sum(r['state']==state for r in rows))+'</p>'
    for r in rows: body+='<p>'+str(r['line'])+' · '+esc(r['email'])+' · '+esc(r['category'])+' · '+esc(r['reference'])+' · '+esc(r['state'])+'</p>'
    if b['state']=='pending':
        body+=form(req,'/admin/migracion/'+bid+'/revisar','<label><select name="decision"><option value="reviewed">Revisión completada</option><option value="rejected">Rechazar lote</option></select></label><label><input type="checkbox" name="confirm" required> Confirmo revisión sin importar datos.</label>','Registrar decisión')
    return page(req,'Revisión de migración',body)

@app.post('/admin/migracion/{bid}/revisar')
async def migration_review(req:Request,bid:str):
    u=demo_user(req,True);d=await readform(req);state=d.get('decision')
    if state not in ('reviewed','rejected') or d.get('confirm')!='on': raise HTTPException(400,'Confirmación requerida.')
    with engine.begin() as c:
        if not c.execute(update(MIGRATION_BATCHES).where(MIGRATION_BATCHES.c.id==bid,MIGRATION_BATCHES.c.state=='pending').values(state=state,reviewed_by=u['id'],reviewed_at=now())).rowcount:
            raise HTTPException(409,'Lote no disponible o ya revisado.')
        log(c,u['id'],'migration_'+state,bid)
    return redirect('/admin/migracion/'+bid)
