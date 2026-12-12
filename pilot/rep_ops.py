"""REP 4.1: operaciones aisladas de prueba. No dinero, pacientes ni llamadas externas."""
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo
import re
from app import (app, m, engine, users, Table, Column, String, Integer, ForeignKey,
                 UniqueConstraint, select, insert, update, func, IntegrityError,
                 Request, HTTPException, signed, readform, page, form, field, link,
                 esc, redirect, uid, now, money, log, cents, certs)

PRODUCTS = {
    'membresia-estudiante': ('Membresía estudiante anual', 2000),
    'membresia-profesional': ('Membresía profesional anual', 6000),
    'ehep': ('REP EHEP Academy', 3000),
    'marketing-inicial': ('REP Marketing 360 · implementación', 5000),
    'marketing-mes': ('REP Marketing 360 · mensualidad', 2000),
}
def product_for(sku):
    if sku in PRODUCTS:
        return PRODUCTS[sku]
    match = re.fullmatch(r'(membresia-(?:estudiante|profesional))-ren-[0-9]{4}', sku)
    if match:
        label, amount = PRODUCTS[match.group(1)]
        return label + ' · renovación ' + sku[-4:], amount
    return ('Servicio desconocido', 0)

ORDERS = Table('rep_ops_orders', m, Column('id', String(36), primary_key=True),
               Column('user_id', ForeignKey('rep_users.id'), nullable=False),
               Column('sku', String(40), nullable=False), Column('amount', Integer, nullable=False),
               Column('status', String(40), nullable=False), Column('created', Integer, nullable=False),
               Column('reference', String(100), unique=True), UniqueConstraint('user_id', 'sku'))
CLAIMS = Table('rep_ops_claims', m, Column('reference', String(100), primary_key=True),
               Column('object_id', String(36), nullable=False))
SLOTS = Table('rep_ops_slots', m, Column('id', String(36), primary_key=True),
              Column('provider', String(30), nullable=False), Column('start', Integer, nullable=False),
              Column('status', String(30), nullable=False), Column('user_id', ForeignKey('rep_users.id')),
              UniqueConstraint('provider', 'start'))
TASKS = Table('rep_ops_tasks', m, Column('id', String(36), primary_key=True),
              Column('user_id', ForeignKey('rep_users.id'), nullable=False),
              Column('kind', String(40), nullable=False), Column('minutes', Integer, nullable=False),
              Column('evidence', String(100), nullable=False, unique=True), Column('status', String(30), nullable=False),
              Column('created', Integer, nullable=False))
PROVIDERS = ('DEMO-PSI-1', 'DEMO-PSI-2')
TASK_KINDS = {'coordinacion': 'Coordinación de horarios', 'documentacion': 'Verificación documental', 'orientacion': 'Orientación administrativa'}
TZ = ZoneInfo('America/Guayaquil')


def fail(message, code=400):
    raise HTTPException(code, message)


def demo_user(req, admin=False):
    u = signed(req, admin)
    if not u['email'].endswith('.test'):
        fail('Este módulo solo admite identidades sintéticas.', 403)
    return u


def demo_ref(s):
    s = s.strip().upper()
    if not re.fullmatch(r'SIM-[A-Z0-9-]{3,60}', s):
        fail('Use una referencia sintética SIM-...; no ingrese datos de transacciones reales.')
    return s


def claim(c, ref, object_id):
    # Un comprobante de prueba solo puede conciliarse una vez, incluso entre módulos.
    if c.scalar(select(func.count()).select_from(certs).where(certs.c.payment_ref == ref)):
        fail('La referencia ya fue registrada en Academy.', 409)
    c.execute(insert(CLAIMS).values(reference=ref, object_id=object_id))


def payphone_match(response, order_id, amount, transaction_id):
    """Contrato de validación de respuesta Confirm. Nunca realiza solicitudes de red.
    La respuesta real deberá provenir exclusivamente de la API autenticada del proveedor.
    """
    return (isinstance(response, dict) and type(amount) is int and amount > 0
            and type(transaction_id) is int and transaction_id > 0
            and type(response.get('statusCode')) is int and response['statusCode'] == 3
            and response.get('transactionStatus') == 'Approved'
            and response.get('clientTransactionId') == order_id
            and type(response.get('transactionId')) is int and response['transactionId'] == transaction_id
            and type(response.get('amount')) is int and response['amount'] == amount
            and response.get('currency') == 'USD'
            and isinstance(response.get('authorizationCode'), str) and bool(response['authorizationCode'].strip()))


def stamp(ts):
    return datetime.fromtimestamp(ts, TZ).strftime('%d/%m/%Y · %H:%M')


def slot_start(value):
    try:
        d = datetime.strptime(value, '%Y-%m-%dT%H:%M').replace(tzinfo=TZ)
    except (ValueError, TypeError):
        fail('Fecha u hora inválida.')
    ts = int(d.timestamp())
    if d.minute != 0 or not now() < ts <= now() + 90 * 86400:
        fail('Seleccione una hora en punto dentro de los próximos 90 días.')
    return ts


def label_status(s):
    return esc(s.replace('_', ' '))


def opts(entries):
    return ''.join(f'<option value="{esc(k)}">{esc(v)}</option>' for k, v in entries)


def synthetic_notice():
    return '<div class="info"><strong>Entorno de prueba.</strong> No ingrese datos reales. Las órdenes, reservas, conciliaciones y tareas no generan cobros, prestaciones clínicas ni remuneraciones.</div>'


@app.get('/operaciones')
def operations(req: Request):
    u = demo_user(req)
    with engine.connect() as c:
        orders = c.execute(select(ORDERS).where(ORDERS.c.user_id == u['id']).order_by(ORDERS.c.created.desc())).mappings().all()
        slots = c.execute(select(SLOTS).where(SLOTS.c.status == 'libre', SLOTS.c.start > now()).order_by(SLOTS.c.start).limit(60)).mappings().all()
        myslots = c.execute(select(SLOTS).where(SLOTS.c.user_id == u['id']).order_by(SLOTS.c.start.desc())).mappings().all()
        tasks = c.execute(select(TASKS).where(TASKS.c.user_id == u['id']).order_by(TASKS.c.created.desc())).mappings().all()
    body = '<section class="hero"><span class="eyebrow">REP 4.1 · Mi espacio</span><h1>Solicitudes y agenda</h1><p>Centro de operaciones de prueba.</p></section>' + synthetic_notice()
    body += '<h2>Solicitar un servicio</h2>' + form(req, '/operaciones/orden', '<label>Servicio</label><select name="sku">' + opts((k, f'{v[0]} · {money(v[1])}') for k, v in PRODUCTS.items()) + '</select>', 'Crear orden de prueba')
    body += '<h2>Mis órdenes</h2><div class="panel">'
    for r in orders:
        body += f'<p><strong>{esc(product_for(r["sku"])[0])}</strong> · {money(r["amount"])} · {label_status(r["status"])}<br><small>Referencia: {esc(r["id"])}</small></p>'
        if r['status'] == 'solicitud':
            body += form(req, '/operaciones/orden/' + r['id'] + '/avisar', '<p>Simule que presentó un comprobante. No adjunte archivos.</p>', 'Avisar comprobante de prueba')
    body += ('<p>Sin órdenes.</p>' if not orders else '') + '</div><h2>Horarios simulados</h2><p>Sesiones virtuales de 45 minutos; sin citas clínicas reales.</p><div class="grid">'
    for r in slots:
        body += '<div class="tile"><strong>' + esc(r['provider']) + '</strong><p>' + stamp(r['start']) + ' (Ecuador)</p>' + form(req, '/operaciones/agenda/' + r['id'] + '/solicitar', '', 'Solicitar horario') + '</div>'
    body += ('<p>Sin horarios publicados.</p>' if not slots else '') + '</div><h2>Mis reservas</h2><div class="panel">'
    for r in myslots:
        body += f'<p>{esc(r["provider"])} · {stamp(r["start"])} · {label_status(r["status"])}</p>'
    body += ('<p>Sin reservas.</p>' if not myslots else '') + '</div><h2>Mis tareas administrativas Conecta</h2><div class="panel">'
    for r in tasks:
        body += f'<p>{esc(TASK_KINDS[r["kind"]])} · {r["minutes"]} min · {label_status(r["status"])}</p>'
    return page(req, 'Operaciones', body + ('<p>Sin tareas registradas.</p>' if not tasks else '') + '</div>')


@app.post('/operaciones/orden')
async def create_order(req: Request):
    u = demo_user(req); d = await readform(req); sku = d.get('sku')
    if sku not in PRODUCTS:
        fail('Servicio inválido.')
    if sku == 'membresia-estudiante' and u['role'] != 'student' or sku == 'membresia-profesional' and u['role'] != 'professional':
        fail('Seleccione la membresía correspondiente a su perfil.', 403)
    try:
        with engine.begin() as c:
            oid = uid()
            c.execute(insert(ORDERS).values(id=oid, user_id=u['id'], sku=sku, amount=PRODUCTS[sku][1], status='solicitud', created=now()))
            log(c, u['id'], 'orden_prueba', oid)
    except IntegrityError:
        fail('Ya existe una orden de este servicio en el piloto.', 409)
    return redirect('/operaciones')


@app.post('/operaciones/orden/{oid}/avisar')
async def advise(req: Request, oid: str):
    u = demo_user(req); await readform(req)
    with engine.begin() as c:
        result = c.execute(update(ORDERS).where(ORDERS.c.id == oid, ORDERS.c.user_id == u['id'], ORDERS.c.status == 'solicitud').values(status='comprobante_pendiente_verificar'))
        if result.rowcount != 1:
            fail('Orden no disponible.', 409)
        log(c, u['id'], 'aviso_comprobante_prueba', oid)
    return redirect('/operaciones')


@app.get('/admin/operaciones')
def admin_ops(req: Request):
    demo_user(req, True)
    with engine.connect() as c:
        orders = c.execute(select(ORDERS).order_by(ORDERS.c.created.desc()).limit(100)).mappings().all()
        slots = c.execute(select(SLOTS).order_by(SLOTS.c.start.desc()).limit(100)).mappings().all()
        tasks = c.execute(select(TASKS).order_by(TASKS.c.created.desc()).limit(100)).mappings().all()
        people = c.execute(select(users.c.id, users.c.email).where(users.c.role == 'professional', users.c.email.like('%.test'))).all()
        total = c.scalar(select(func.coalesce(func.sum(ORDERS.c.amount), 0)).where(ORDERS.c.status == 'conciliado_prueba'))
    body = '<section class="hero"><span class="eyebrow">REP Admin</span><h1>Control de operaciones</h1><p>Pagos, agenda y colaboración en un solo panel de prueba.</p></section>' + synthetic_notice()
    body += '<div class="grid">' + ''.join(f'<article class="tile"><span class="small">{esc(k)}</span><h2>{esc(v)}</h2></article>' for k, v in [('Órdenes recientes', len(orders)), ('Total simulado', money(total)), ('Horarios recientes', len(slots)), ('Tareas recientes', len(tasks))]) + '</div><h2>Conciliación de órdenes</h2><div class="panel">'
    for r in orders:
        body += f'<p><strong>{esc(product_for(r["sku"])[0])}</strong> · {money(r["amount"])} · {label_status(r["status"])}<br><small>{esc(r["id"])}</small></p>'
        if r['status'] == 'comprobante_pendiente_verificar':
            body += form(req, '/admin/operaciones/orden/' + r['id'] + '/revisar', field('Referencia SIM-...', 'ref') + field('Monto de prueba USD', 'amount', 'number', extra='required min="0" step="0.01"') + '<label><input type="checkbox" name="confirm" required> Confirmé el abono sintético independiente.</label>', 'Conciliar prueba')
    body += '</div><h2>Disponibilidad de prueba</h2>' + form(req, '/admin/operaciones/agenda', '<label>Profesional de prueba</label><select name="provider">' + opts((x, x) for x in PROVIDERS) + '</select>' + field('Fecha y hora en Ecuador (hora en punto)', 'start', 'datetime-local', extra='required step="3600"'), 'Crear horario de prueba') + '<div class="panel">'
    for r in slots:
        body += f'<p>{esc(r["provider"])} · {stamp(r["start"])} · {label_status(r["status"])}</p>'
        if r['status'] == 'solicitado' and r['start'] > now():
            body += form(req, '/admin/operaciones/agenda/' + r['id'] + '/confirmar', '<label><input type="checkbox" name="confirm" required> Confirmo la reserva sintética.</label>', 'Confirmar prueba')
    body += '</div><h2>Servicios administrativos Conecta</h2><p>Sin comisiones ni tarifas. Solo revisión de tareas ficticias.</p>'
    if people:
        body += form(req, '/admin/operaciones/tarea', '<label>Cuenta profesional sintética</label><select name="user_id">' + opts(people) + '</select><label>Actividad</label><select name="kind">' + opts(TASK_KINDS.items()) + '</select>' + field('Minutos', 'minutes', 'number', extra='required min="1" max="240"') + field('Evidencia SIM-...', 'evidence'), 'Registrar tarea de prueba')
    body += '<div class="panel">'
    for r in tasks:
        body += f'<p>{esc(TASK_KINDS[r["kind"]])} · {r["minutes"]} min · {label_status(r["status"])}</p>'
        if r['status'] == 'pendiente_revision':
            body += form(req, '/admin/operaciones/tarea/' + r['id'] + '/revisar', '<label>Decisión</label><select name="decision"><option value="validada_prueba">Validar prueba</option><option value="rechazada_prueba">Rechazar prueba</option></select>', 'Registrar revisión')
    return page(req, 'Control de operaciones', body + '</div>')


@app.post('/admin/operaciones/orden/{oid}/revisar')
async def review_order(req: Request, oid: str):
    u = demo_user(req, True); d = await readform(req); ref = demo_ref(d.get('ref', ''))
    if d.get('confirm') != 'on':
        fail('Se requiere conciliación independiente de prueba.')
    try:
        with engine.begin() as c:
            r = c.execute(select(ORDERS).where(ORDERS.c.id == oid)).mappings().first()
            if not r or r['status'] != 'comprobante_pendiente_verificar' or cents(d.get('amount', '')) != r['amount']:
                fail('La orden, el estado o el importe no coincide.', 409)
            claim(c, ref, oid)
            x = c.execute(update(ORDERS).where(ORDERS.c.id == oid, ORDERS.c.status == 'comprobante_pendiente_verificar').values(status='conciliado_prueba', reference=ref))
            if x.rowcount != 1:
                fail('Orden ya revisada.', 409)
            log(c, u['id'], 'conciliar_orden_prueba', oid)
    except IntegrityError:
        fail('Referencia ya utilizada.', 409)
    return redirect('/admin/operaciones')


@app.post('/admin/operaciones/agenda')
async def create_slot(req: Request):
    u = demo_user(req, True); d = await readform(req)
    provider = d.get('provider'); start = slot_start(d.get('start', ''))
    if provider not in PROVIDERS:
        fail('Profesional de prueba inválido.')
    try:
        with engine.begin() as c:
            sid = uid(); c.execute(insert(SLOTS).values(id=sid, provider=provider, start=start, status='libre')); log(c, u['id'], 'crear_horario_prueba', sid)
    except IntegrityError:
        fail('El horario ya existe.', 409)
    return redirect('/admin/operaciones')


@app.post('/operaciones/agenda/{sid}/solicitar')
async def book(req: Request, sid: str):
    u = demo_user(req); await readform(req)
    with engine.begin() as c:
        r = c.execute(update(SLOTS).where(SLOTS.c.id == sid, SLOTS.c.status == 'libre', SLOTS.c.start > now()).values(status='solicitado', user_id=u['id']))
        if r.rowcount != 1:
            fail('El horario ya no está disponible.', 409)
        log(c, u['id'], 'solicitar_horario_prueba', sid)
    return redirect('/operaciones')


@app.post('/admin/operaciones/agenda/{sid}/confirmar')
async def confirm_slot(req: Request, sid: str):
    u = demo_user(req, True); d = await readform(req)
    if d.get('confirm') != 'on':
        fail('Confirme la reserva sintética.')
    with engine.begin() as c:
        r = c.execute(update(SLOTS).where(SLOTS.c.id == sid, SLOTS.c.status == 'solicitado', SLOTS.c.start > now()).values(status='confirmado_prueba'))
        if r.rowcount != 1:
            fail('La reserva ya no está pendiente.', 409)
        log(c, u['id'], 'confirmar_horario_prueba', sid)
    return redirect('/admin/operaciones')


@app.post('/admin/operaciones/tarea')
async def create_task(req: Request):
    u = demo_user(req, True); d = await readform(req); evidence = demo_ref(d.get('evidence', '')); kind = d.get('kind')
    try:
        minutes = int(d.get('minutes', ''))
    except ValueError:
        fail('Duración inválida.')
    if kind not in TASK_KINDS or not 1 <= minutes <= 240:
        fail('Revise actividad y duración.')
    try:
        with engine.begin() as c:
            target = c.execute(select(users).where(users.c.id == d.get('user_id'), users.c.role == 'professional')).mappings().first()
            if not target or not target['email'].endswith('.test'):
                fail('Cuenta profesional de prueba inválida.', 403)
            tid = uid(); c.execute(insert(TASKS).values(id=tid, user_id=target['id'], kind=kind, minutes=minutes, evidence=evidence, status='pendiente_revision', created=now())); log(c, u['id'], 'registrar_tarea_prueba', tid)
    except IntegrityError:
        fail('Evidencia duplicada.', 409)
    return redirect('/admin/operaciones')


@app.post('/admin/operaciones/tarea/{tid}/revisar')
async def review_task(req: Request, tid: str):
    u = demo_user(req, True); d = await readform(req); decision = d.get('decision')
    if decision not in ('validada_prueba', 'rechazada_prueba'):
        fail('Decisión inválida.')
    with engine.begin() as c:
        r = c.execute(update(TASKS).where(TASKS.c.id == tid, TASKS.c.status == 'pendiente_revision').values(status=decision))
        if r.rowcount != 1:
            fail('Tarea ya revisada o inexistente.', 409)
        log(c, u['id'], 'revisar_tarea_prueba', tid)
    return redirect('/admin/operaciones')
