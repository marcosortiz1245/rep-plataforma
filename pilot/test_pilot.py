import os, tempfile, re
from pathlib import Path
root=tempfile.TemporaryDirectory()
os.environ.update(DATABASE_URL='sqlite:///'+str(Path(root.name)/'test.db'),REP_ADMIN_EMAIL='admin@example.test',REP_ADMIN_PASSWORD='Test-only-admin-12345',REP_INVITE_CODE='test-invite',REP_ENV='local')
from app import app,engine,courses,lessons,questions,certs,users,enroll,audit,select
from fastapi.testclient import TestClient

def post(client,path,**data):
    csrf=client.cookies.get('rep_csrf');return client.post(path,data={'csrf':csrf,**data},follow_redirects=False)

def one(table):
    with engine.connect() as c:return c.execute(select(table)).mappings().first()

with TestClient(app) as a, TestClient(app) as b, TestClient(app) as guest:
    assert a.get('/healthz').json()['status']=='ok'
    assert 'Todavía no hay cursos autorizados' in guest.get('/').text
    assert guest.get('/admin').status_code==401
    a.get('/ingresar'); assert post(a,'/ingresar',email='admin@example.test',password='Test-only-admin-12345').status_code==303
    assert a.get('/admin').status_code==200
    c=one(courses)['id']; assert guest.get('/curso/'+c).status_code==404
    assert post(a,'/admin/curso/'+c+'/publicar',approve='on').status_code==409
    assert post(a,'/admin/curso/'+c+'/editar',title='Curso sintético',kind='Curso',description='Contenido de prueba sin datos reales.',hours='3',price='15.00',rights='on').status_code==303
    assert post(a,'/admin/curso/'+c+'/actividad',title='Actividad de prueba',body='Leer material sintético.',link='javascript:alert(1)',position='1').status_code==400
    assert post(a,'/admin/curso/'+c+'/actividad',title='Actividad de prueba',body='Leer material sintético.',link='',position='1').status_code==303
    for i in range(3): assert post(a,'/admin/curso/'+c+'/pregunta',prompt=f'Pregunta {i}',a='Correcta',b='Otra',c='Otra más',correct='a').status_code==303
    assert post(a,'/admin/curso/'+c+'/publicar',approve='on').status_code==303
    assert 'Curso sintético' in guest.get('/').text
    assert post(a,'/admin/curso/'+c+'/editar',title='Alterado',kind='Curso',description='x',hours='3',price='15.00').status_code==409
    b.get('/registro'); assert post(b,'/registro',name='Usuario de prueba',email='test@example.test',password='Test-only-student-123',role='admin',invite='test-invite',consent='on').status_code==400
    assert post(b,'/registro',name='Usuario de prueba',email='test@example.test',password='Test-only-student-123',role='student',invite='wrong',consent='on').status_code==403
    assert post(b,'/registro',name='Usuario de prueba',email='test@example.test',password='Test-only-student-123',role='student',invite='test-invite',consent='on').status_code==303
    assert post(b,'/ingresar',email='test@example.test',password='Test-only-student-123').status_code==303
    assert b.get('/admin').status_code==403
    assert b.post('/curso/'+c+'/matricula',data={'csrf':'wrong'}).status_code==403
    assert post(b,'/curso/'+c+'/matricula').status_code==303
    assert post(b,'/curso/'+c+'/matricula').status_code==303
    assert post(b,'/curso/'+c+'/certificado').status_code==403
    l=one(lessons)['id']; assert post(b,'/actividad/'+l+'/completar').status_code==303
    assert b.get('/curso/'+c+'/evaluacion').status_code==200
    with engine.connect() as conn: ids=list(conn.scalars(select(questions.c.id).where(questions.c.course_id==c)))
    assert post(b,'/curso/'+c+'/evaluacion',**{'q_'+i:'b' for i in ids}).status_code==303
    assert post(b,'/curso/'+c+'/certificado').status_code==403
    assert post(b,'/curso/'+c+'/evaluacion',**{'q_'+i:'a' for i in ids}).status_code==303
    assert post(b,'/curso/'+c+'/certificado').status_code==303
    assert post(b,'/curso/'+c+'/certificado').status_code==303
    r=one(certs);assert r['status']=='pendiente_de_verificacion'
    assert post(b,'/admin/certificado/'+r['id']+'/verificar',reference='SIM-DEMO-1',amount='15',verified='on').status_code==403
    assert post(a,'/admin/certificado/'+r['id']+'/verificar',reference='SIM-DEMO-1',amount='14',verified='on').status_code==409
    assert post(a,'/admin/certificado/'+r['id']+'/verificar',reference='SIM-DEMO-1',amount='15',verified='on').status_code==303
    assert one(certs)['status']=='pago_verificado_revision_final'
    assert 'pago verificado revision final' in b.get('/mi-espacio').text
    assert post(a,'/admin/certificado/'+r['id']+'/verificar',reference='SIM-DEMO-2',amount='15',verified='on').status_code==409
    assert post(b,'/salir').status_code==303 and b.get('/mi-espacio').status_code==401
    print('OK: acceso, permisos, CSRF, catálogo, publicación, matrícula, evaluación, certificación, conciliación y cierre de sesión.')
engine.dispose();root.cleanup()
