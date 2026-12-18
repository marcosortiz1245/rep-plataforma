const assert = require('node:assert/strict');
const {createHmac} = require('node:crypto');
const {readFileSync} = require('node:fs');
const {join} = require('node:path');
const {test} = require('node:test');
const vm = require('node:vm');

const code = readFileSync(join(__dirname, 'Code.gs'), 'utf8');
const secret = 'fixture-secret-for-hmac-tests-only';
const now = 1797600000;
const signature = payload => createHmac('sha256', secret).update(payload, 'utf8').digest('hex');
const fixture = {id:'ea'.repeat(16), kind:'profile_verify', to:'persona@example.test', body:'Ensayo', timestamp:now};

function bridge() {
  const records = new Map([['REP_ACADEMY_MAIL_SECRET',secret]]);
  const delivery = {messages:[], quota:1, locked:false, ambiguous:false};
  const properties = {
    getProperty:key=>records.get(key),
    setProperty:(key,value)=>records.set(key,value)
  };
  const script = vm.createContext({
    Date:{now:()=>now*1000},
    PropertiesService:{getScriptProperties:()=>properties},
    Utilities:{Charset:{UTF_8:'UTF-8'}, computeHmacSha256Signature:(payload,key)=>[...createHmac('sha256',key).update(payload).digest()]},
    LockService:{getScriptLock:()=>({tryLock:()=>!delivery.locked,releaseLock:()=>{}})},
    MailApp:{
      getRemainingDailyQuota:()=>delivery.quota,
      sendEmail(message){
        delivery.messages.push(message);
        if(delivery.ambiguous) throw new Error('Respuesta del proveedor no confirmada');
      }
    },
    ContentService:{MimeType:{JSON:'json'},createTextOutput:body=>({setMimeType:()=>body})}
  });
  vm.runInContext(code,script);
  function submit(message=fixture, sign=signature) {
    const payload=JSON.stringify(message);
    return JSON.parse(script.doPost({postData:{contents:JSON.stringify({payload,signature:sign(payload)})}}));
  }
  return {delivery,submit};
}

test('verifica HMAC y admite una sola entrega por identificador',()=>{
  const {delivery,submit}=bridge();
  assert.equal(submit().ok,true);
  assert.equal(submit().ok,true);
  assert.equal(delivery.messages.length,1);
  assert.equal(delivery.messages[0].to,fixture.to);
});

test('rechaza firma incorrecta, sobre inválido y mensaje vencido',()=>{
  const {delivery,submit}=bridge();
  assert.equal(submit(fixture,()=> '0'.repeat(64)).error,'invalid');
  assert.equal(submit(null).error,'invalid');
  assert.equal(submit({...fixture,timestamp:now-181}).error,'invalid');
  assert.equal(delivery.messages.length,0);
});

test('rechaza varios destinatarios y asuntos fuera del flujo permitido',()=>{
  const {delivery,submit}=bridge();
  assert.equal(submit({...fixture,to:'persona@example.test, otra@example.test'}).error,'invalid');
  assert.equal(submit({...fixture,kind:'publicidad'}).error,'invalid');
  assert.equal(delivery.messages.length,0);
});

test('permite reintentar antes del envío si hay bloqueo o falta cuota',()=>{
  const {delivery,submit}=bridge();
  delivery.locked=true;
  assert.equal(submit().error,'busy');
  delivery.locked=false;
  delivery.quota=0;
  assert.equal(submit().error,'quota');
  delivery.quota=1;
  assert.equal(submit().ok,true);
  assert.equal(delivery.messages.length,1);
});

test('requiere revisión y no reenvía tras un resultado ambiguo',()=>{
  const {delivery,submit}=bridge();
  delivery.ambiguous=true;
  assert.equal(submit().error,'review');
  delivery.ambiguous=false;
  assert.equal(submit().error,'review');
  assert.equal(delivery.messages.length,1);
});
