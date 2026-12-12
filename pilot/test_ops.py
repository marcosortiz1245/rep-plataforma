"""Synthetic-only integration tests. No calls to banks, patients, Make or Calendar."""
import os, tempfile
from pathlib import Path
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
root=tempfile.TemporaryDirectory()
os.environ.update(DATABASE_URL='sqlite:///'+str(Path(root.name)/'ops.db'),REP_ADMIN_EMAIL='admin@example.test',REP_ADMIN_PASSWORD='Test-only-admin-12345',REP_INVITE_CODE='test-invite',REP_ENV='local')
from app import app,engine,users,audit,select
from rep_ops import ORDERS,SLOTS,TASKS,payphone_match
from fastapi.testclient import TestClient

n=0
def check(condition,label):
    global n
    assert condition,label
    n+=1

def post(client,path,**data):
    return client.post(path,data={'csrf':client.cookies.get('rep_csrf',''),**data},follow_redirects=False)

def records(table):
    with engine.connect() as c:return c.execute(select(table)).mappings().all()

def sign(client,email,role):
    client.get('/registro')
    check(post(client,'/registro',name='Persona sintética',email=email,password='Test-only-password-123',role=role,invite='test-invite',consent='on').status_code==303,'registro de prueba')
    check(post(client,'/ingresar',email=email,password='Test-only-password-123').status_code==303,'login prueba')

with TestClient(app) as a, TestClient(app) as p, TestClient(app) as s, TestClient(app) as guest:
    check(guest.get('/admin/operaciones').status_code==401,'admin no autenticado')
    check(guest.get('/operaciones').status_code==401,'operaciones no autenticado')
    guest.get('/registro')
    check(post(guest,'/registro',name='No admisible',email='real@example.com',password='Test-only-password-123',role='student',invite='test-invite',consent='on').status_code==400,'bloquear correo no sintético')
    a.get('/ingresar');check(post(a,'/ingresar',email='admin@example.test',password='Test-only-admin-12345').status_code==303,'admin login')
    sign(p,'pro@example.test','professional');sign(s,'student@example.test','student')
    check(p.get('/admin/operaciones').status_code==403,'control de rol')
    check(a.get('/admin/operaciones').status_code==200,'panel admin')
    check(p.get('/operaciones').status_code==200,'panel usuario')
    check(p.post('/operaciones/orden',data={'csrf':'wrong','sku':'ehep'}).status_code==403,'CSRF')
    check(post(p,'/operaciones/orden',sku='invalid').status_code==400,'producto inválido')
    check(post(p,'/operaciones/orden',sku='membresia-estudiante').status_code==403,'membresía por perfil')
    check(post(p,'/operaciones/orden',sku='ehep',amount='0.01').status_code==303,'orden con precio servidor')
    oid=records(ORDERS)[0]['id'];check(records(ORDERS)[0]['amount']==3000,'importe exacto')
    check(post(p,'/operaciones/orden',sku='ehep').status_code==409,'duplicado de orden')
    check(post(s,'/operaciones/orden/'+oid+'/avisar').status_code==409,'propiedad de orden')
    check(post(a,'/admin/operaciones/orden/'+oid+'/revisar',ref='SIM-001',amount='30',confirm='on').status_code==409,'sin aviso previo')
    check(post(p,'/operaciones/orden/'+oid+'/avisar').status_code==303,'aviso no es pago')
    check(records(ORDERS)[0]['status']=='comprobante_pendiente_verificar','estado de comprobante')
    check(post(p,'/admin/operaciones/orden/'+oid+'/revisar',ref='SIM-001',amount='30',confirm='on').status_code==403,'usuario no concilia')
    check(post(a,'/admin/operaciones/orden/'+oid+'/revisar',ref='SIM-001',amount='29',confirm='on').status_code==409,'monto incorrecto')
    check(post(a,'/admin/operaciones/orden/'+oid+'/revisar',ref='SIM-001',amount='30').status_code==400,'confirmación requerida')
    check(post(a,'/admin/operaciones/orden/'+oid+'/revisar',ref='REAL-001',amount='30',confirm='on').status_code==400,'no referencias reales')
    check(post(a,'/admin/operaciones/orden/'+oid+'/revisar',ref='SIM-001',amount='30',confirm='on').status_code==303,'conciliación simulada')
    check(records(ORDERS)[0]['status']=='conciliado_prueba','estado conciliado prueba')
    check(post(a,'/admin/operaciones/orden/'+oid+'/revisar',ref='SIM-002',amount='30',confirm='on').status_code==409,'no doble conciliación')
    check(post(s,'/operaciones/orden',sku='ehep').status_code==303,'segunda orden')
    oid2=next(x['id'] for x in records(ORDERS) if x['id']!=oid)
    check(post(s,'/operaciones/orden/'+oid2+'/avisar').status_code==303,'segundo aviso')
    check(post(a,'/admin/operaciones/orden/'+oid2+'/revisar',ref='sim-001',amount='30',confirm='on').status_code==409,'referencia global duplicada')
    start=(datetime.now(ZoneInfo('America/Guayaquil'))+timedelta(days=1)).replace(hour=14,minute=0,second=0,microsecond=0).strftime('%Y-%m-%dT%H:%M')
    check(post(a,'/admin/operaciones/agenda',provider='DEMO-PSI-1',start=start[:-2]+'15').status_code==400,'no solapamiento por franjas')
    check(post(a,'/admin/operaciones/agenda',provider='real',start=start).status_code==400,'profesional sintético')
    check(post(a,'/admin/operaciones/agenda',provider='DEMO-PSI-1',start=start).status_code==303,'crear horario')
    check(post(a,'/admin/operaciones/agenda',provider='DEMO-PSI-1',start=start).status_code==409,'duplicado horario')
    sid=records(SLOTS)[0]['id']
    check(post(p,'/operaciones/agenda/'+sid+'/solicitar').status_code==303,'reserva solicitada')
    check(post(s,'/operaciones/agenda/'+sid+'/solicitar').status_code==409,'no doble reserva')
    check(post(a,'/admin/operaciones/agenda/'+sid+'/confirmar').status_code==400,'confirmación requerida')
    check(post(a,'/admin/operaciones/agenda/'+sid+'/confirmar',confirm='on').status_code==303,'reserva de prueba confirmada')
    check(post(a,'/admin/operaciones/agenda/'+sid+'/confirmar',confirm='on').status_code==409,'no doble confirmación')
    pro=next(x for x in records(users) if x['email']=='pro@example.test')
    student=next(x for x in records(users) if x['email']=='student@example.test')
    check(post(a,'/admin/operaciones/tarea',user_id=student['id'],kind='coordinacion',minutes='10',evidence='SIM-T01').status_code==403,'tarea a perfil no profesional')
    check(post(a,'/admin/operaciones/tarea',user_id=pro['id'],kind='coordinacion',minutes='500',evidence='SIM-T01').status_code==400,'duración inválida')
    check(post(a,'/admin/operaciones/tarea',user_id=pro['id'],kind='coordinacion',minutes='20',evidence='SIM-T01').status_code==303,'tarea administrativa prueba')
    check(post(a,'/admin/operaciones/tarea',user_id=pro['id'],kind='coordinacion',minutes='20',evidence='SIM-T01').status_code==409,'evidencia duplicada')
    tid=records(TASKS)[0]['id']
    check(post(p,'/admin/operaciones/tarea/'+tid+'/revisar',decision='validada_prueba').status_code==403,'no auto-validación')
    check(post(a,'/admin/operaciones/tarea/'+tid+'/revisar',decision='validada_prueba').status_code==303,'revisar tarea')
    check(post(a,'/admin/operaciones/tarea/'+tid+'/revisar',decision='validada_prueba').status_code==409,'no doble revisión')
    check('20 min' in p.get('/operaciones').text,'tarea propia')
    check('20 min' not in s.get('/operaciones').text,'aislamiento de cuentas')
    check('no-store' in a.get('/admin/operaciones').headers['cache-control'],'sin caché admin')
    check(len(records(audit))>=10,'auditoría')

response={'statusCode':3,'transactionStatus':'Approved','clientTransactionId':'test-order','transactionId':123,'amount':3000,'currency':'USD','authorizationCode':'DEMO'}
check(payphone_match(response,'test-order',3000,123),'respuesta PayPhone simulada correcta')
for k,v in {'statusCode':2,'transactionStatus':'Canceled','clientTransactionId':'other','transactionId':124,'amount':2999,'currency':'EUR','authorizationCode':''}.items():
    check(not payphone_match({**response,k:v},'test-order',3000,123),'rechazo de '+k)
check(not payphone_match({'message':'error'},'test-order',3000,123),'respuesta de error')
engine.dispose();root.cleanup()
print(f'OK: {n} verificaciones de operaciones, permisos, referencias, reservas y contrato de confirmación simulado.')

# Run the Core suite in a separate process with its own temporary test database.
# The existing staging build already runs this integration-test entry point.
import subprocess, sys
subprocess.run([sys.executable, str(Path(__file__).with_name('test_core.py').resolve())], cwd=str(Path(__file__).resolve().parent), check=True)
