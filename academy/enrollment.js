const byId = id => document.getElementById(id);
const params = new URLSearchParams(location.search);
const program = params.get('programa');
const apiBase = location.hostname === 'rep-plataforma.onrender.com'
  ? document.querySelector('meta[name="rep-academy-api"]').content : '';
const token = location.hash.slice(1);
const tracking = location.pathname.endsWith('/seguimiento') || params.get('seguimiento') === '1';
const currency = new Intl.NumberFormat('es-EC', {style:'currency', currency:'USD'});
const usd = cents => currency.format(cents/100);
const states = {
  received:'Solicitud recibida. REP revisará disponibilidad y tarifa.',
  quoted:'Cupo y condiciones revisados.',
  enrolled:'Matrícula confirmada.',
  access:'Aula habilitada.',
  complete:'Requisitos académicos revisados.',
  certificate:'Certificado registrado.',
  cancelled:'Solicitud cancelada.'
};

function message(text, error=false) {
  const panel = byId('message');
  panel.replaceChildren(document.createTextNode(text));
  panel.hidden = false;
  panel.classList.toggle('error', error);
}

async function api(path, input={}) {
  const headers = {'X-REP-Academy':'1'};
  if (tracking) headers.Authorization = 'Bearer '+token;
  if (typeof input.body === 'string') headers['Content-Type']='application/json';
  const r = await fetch(apiBase+'/api/academy/'+path, {...input, headers});
  const data = await r.json().catch(()=>({}));
  if (!r.ok) throw new Error(typeof data.detail==='string'?data.detail:'Revisa los datos e inténtalo de nuevo.');
  return data;
}

async function showStatus() {
  const data = await api('registration');
  byId('title').textContent = data.title;
  byId('tracking').hidden = false;
  byId('verify').hidden = Boolean(data.verified);
  byId('state').textContent = data.verified ? states[data.state] : 'Verifica tu correo para que REP pueda revisar tu solicitud.';
  byId('balance').textContent = data.amount===null?'':`Importe acordado: ${usd(data.amount)} · Abonos verificados: ${usd(data.paid)}`;
  byId('instructions').textContent = data.instructions;
  const allowed = data.state==='quoted' && data.verified && data.amount>data.paid;
  byId('receipt').hidden = !allowed;
  byId('receipt').elements.amount.max = ((data.amount-data.paid)/100).toFixed(2);
  const classroom = byId('classroom');
  classroom.hidden = !data.classroom;
  if (data.classroom) classroom.href = data.classroom;
  byId('certificate').hidden = !data.certificate;
  byId('certificate').textContent = data.certificate?'Referencia del certificado: '+data.certificate:'';
  byId('receipts').hidden = !data.receipts.length;
  byId('receipts').replaceChildren(...data.receipts.map(row=>{
    const li=document.createElement('li');
    li.textContent=`${row.reference} · ${usd(row.amount)} · ${{pending:'Por conciliar',verified:'Verificado',rejected:'Rechazado'}[row.state]}`;
    return li;
  }));
}

function submit(form, handler) {
  form.addEventListener('submit', async event => {
    event.preventDefault();
    const button=form.querySelector('button');
    button.disabled=true;
    try {await handler(new FormData(form));}
    catch(error){message(error.message,true);}
    finally{button.disabled=false;}
  });
}

submit(byId('register'),async form=>{
  const body={...Object.fromEntries(form),product:program,privacy:form.has('privacy')};
  const result=await api('registrations',{method:'POST',body:JSON.stringify(body)});
  byId('register').reset();
  byId('register').hidden=true;
  message(result.preview?'Solicitud de prueba procesada. Conserva el enlace privado para las comprobaciones.':'Si es la primera solicitud para esta capacitación, recibirás un correo con el enlace de seguimiento. Si ya te inscribiste, utiliza el enlace anterior.');
  if (result.tracking) {
    const link=document.createElement('a');
    link.href=result.tracking;
    link.textContent='Abrir seguimiento de prueba';
    byId('message').append(document.createElement('br'),link);
  }
});
submit(byId('receipt'),async form=>{
  await api('receipt',{method:'POST',body:form});
  byId('receipt').reset();
  message('Comprobante recibido. REP revisará la transferencia.');
  await showStatus();
});
byId('verify').addEventListener('click', async ()=>{
  byId('verify').disabled=true;
  try {
    await api('verification',{method:'POST'});
    message('Correo verificado.');
    await showStatus();
  } catch(error){message(error.message,true);}
  finally{byId('verify').disabled=false;}
});

async function initialize(){
  try{
    if(tracking){await showStatus();return;}
    if(!program) throw new Error('Selecciona una capacitación en el catálogo.');
    const data=await api('offer/'+encodeURIComponent(program));
    if(apiBase && data.preview!==false) throw new Error('La inscripción centralizada aún no está habilitada. Consulta el catálogo para ver los formularios disponibles.');
    byId('title').textContent=data.title;
    for(const option of data.modalities) byId('register').elements.modality.add(new Option(option));
    if(data.general!==null){
      byId('prices').hidden=false;
      byId('prices').textContent='General '+usd(data.general)+(data.member!==null?' · Miembros '+usd(data.member):'');
    }
    if(data.general===null&&data.terms){
      byId('prices').hidden=false;
      byId('prices').textContent=data.terms;
    }
    if(data.preview) message('Entorno de prueba. Usa datos ficticios y un correo terminado en .test.');
    byId('register').hidden=false;
  }catch(error){message(error.message,true);}
}
initialize();
