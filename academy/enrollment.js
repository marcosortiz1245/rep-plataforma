const byId = id => document.getElementById(id);
const params = new URLSearchParams(location.search);
const program = params.get('programa');
const record = params.get('solicitud');
const apiBase = location.hostname === 'rep-plataforma.onrender.com'
  ? document.querySelector('meta[name="rep-academy-api"]').content : '';
const token = location.hash.slice(1);
const tracking = location.pathname.endsWith('/seguimiento') || params.get('seguimiento') === '1';
const profilePage = location.pathname.endsWith('/perfil');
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
  if (tracking && token) headers.Authorization = 'Bearer '+token;
  if (tracking && record) headers['X-REP-Registration'] = record;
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
  byId('return-profile').hidden = !record;
  byId('verify').hidden = Boolean(data.verified);
  byId('state').textContent = data.verified ? states[data.state] : 'Verifica tu correo para que REP pueda revisar tu solicitud.';
  byId('balance').textContent = data.amount===null?'':`Importe acordado: ${usd(data.amount)} · Abonos verificados: ${usd(data.paid)}`;
  byId('instructions').textContent = data.instructions;
  byId('receipt').hidden = !data.can_upload;
  const amount = byId('receipt').elements.amount;
  const balance = ((data.amount-data.paid)/100).toFixed(2);
  amount.max = balance;
  amount.min = data.full_receipt ? balance : '.01';
  amount.readOnly = data.full_receipt;
  if (data.full_receipt) amount.value = balance;
  const monthLabel = period => {
    const [year, month] = period.split('-');
    return new Intl.DateTimeFormat('es-EC',{month:'long',year:'numeric',timeZone:'UTC'})
      .format(new Date(Date.UTC(Number(year), Number(month)-1)));
  };
  const periods = byId('periods');
  periods.hidden = !data.periods.length;
  periods.replaceChildren(...data.periods.map(row=>{
    const li=document.createElement('li');
    li.textContent=`${monthLabel(row.period)} · ${{pending:'Comprobante en revisión',verified:'Abono verificado'}[row.state] || 'Aprobado para pago'}`;
    return li;
  }));
  const approvedMonths = data.periods.filter(row=>!row.state).map(row=>monthLabel(row.period));
  byId('receipt-periods').hidden = !approvedMonths.length;
  byId('receipt-periods').textContent = 'Este comprobante cubre ' + approvedMonths.join(', ') + '.';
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

function messageLink(text, url, label) {
  message(text);
  const link=document.createElement('a');
  link.href=url;
  link.textContent=label;
  byId('message').append(document.createElement('br'),link);
}

submit(byId('profile-create'),async form=>{
  const body={...Object.fromEntries(form),privacy:form.has('privacy')};
  const result=await api('profile',{method:'POST',body:JSON.stringify(body)});
  if (!result.activation) {
    message('Usa el enlace privado que guardaste para volver a entrar a tu perfil.');
    return;
  }
  const next=program?('?programa='+encodeURIComponent(program)):'';
  messageLink('Perfil creado. En QA puedes activarlo con este enlace de prueba.',
              '/academy/perfil'+next+'#'+result.activation,'Activar mi perfil');
  byId('profile-create').hidden=true;
});

byId('profile-logout').addEventListener('click',async ()=>{
  try{
    await api('profile/logout',{method:'POST'});
    location.replace('/academy/perfil');
  }catch(error){message(error.message,true);}
});

async function showProfile(){
  byId('title').textContent='Mi perfil REP';
  const profileToken=location.hash.slice(1);
  let recovery;
  if (profileToken) {
    const result=await api('profile/activation',{method:'POST',body:JSON.stringify({token:profileToken})});
    recovery=result.recovery;
    history.replaceState(null,'',location.pathname+location.search);
  }
  const data=await api('profile');
  byId('profile-area').hidden=false;
  byId('profile-create').hidden=Boolean(data.profile);
  byId('profile-summary').hidden=!data.profile;
  if(!data.profile)return;
  byId('profile-name').textContent=data.profile.name+' · '+data.profile.email;
  const list=byId('profile-registrations');
  if (!data.registrations.length){
    const li=document.createElement('li');
    li.textContent='Aún no tienes solicitudes. Elige un programa para empezar.';
    list.replaceChildren(li);
  } else {
    list.replaceChildren(...data.registrations.map(row=>{
      const li=document.createElement('li');
      const link=document.createElement('a');
      link.href='/academy/seguimiento?solicitud='+encodeURIComponent(row.id);
      link.textContent=row.title;
      li.append(link,' · '+states[row.state]);
      return li;
    }));
  }
  if(program){
    const link=document.createElement('a');
    link.className='button';
    link.href='/academy/inscripcion?programa='+encodeURIComponent(program);
    link.textContent='Continuar a la solicitud de cupo';
    byId('profile-name').after(link);
  }
  if(recovery) messageLink('Guarda este enlace privado para volver a tu perfil en QA. No lo compartas.',
                           '/academy/perfil#'+recovery,'Mi enlace privado de acceso');
}

if(profilePage) window.addEventListener('hashchange',()=>{
  if(location.hash) showProfile().catch(error=>message(error.message,true));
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
    if(profilePage){await showProfile();return;}
    if(!program) throw new Error('Selecciona una capacitación en el catálogo.');
    const data=await api('offer/'+encodeURIComponent(program));
    byId('title').textContent=data.title;
    byId('conditions').hidden=false;
    byId('scheme-policy').hidden=program!=='esquemas-2026';
    if(data.general!==null||data.terms){
      byId('program-terms').hidden=false;
      byId('program-terms').textContent=data.general===null?data.terms:
        'General '+usd(data.general)+(data.member!==null?' · Miembros '+usd(data.member):'');
    }
    if(data.profile_required){
      byId('condition-request').textContent='Solicita un cupo con tu perfil REP.';
      const data=await api('profile');
      const link=byId('profile-link');
      link.hidden=false;
      if(!data.profile){
        link.href='/academy/perfil?programa='+encodeURIComponent(program);
        return;
      }
      link.textContent='Ver mi perfil';
      for(const key of ['name','email']){
        byId('register').elements[key].value=data.profile[key];
        byId('register').elements[key].readOnly=true;
      }
    }
    for(const option of data.modalities) byId('register').elements.modality.add(new Option(option));
    if(data.preview) message('Entorno de prueba. Usa datos ficticios y un correo terminado en .test.');
    byId('register').hidden=false;
  }catch(error){message(error.message,true);}
}
initialize();
