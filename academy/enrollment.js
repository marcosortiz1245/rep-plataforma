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
  else classroom.removeAttribute('href');
  const access = byId('access-end');
  access.hidden = !data.access_end;
  access.textContent = data.access_end
    ? (data.classroom?'Acceso disponible antes del ':'Acceso al aula vencido el ')+
      new Intl.DateTimeFormat('es-EC',{dateStyle:'long',timeZone:'UTC'}).format(new Date(data.access_end))
    : '';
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
  if(program==='forenses-2026') body.package_consent=form.has('package_consent');
  const result=await api('registrations',{method:'POST',body:JSON.stringify(body)});
  byId('register').reset();
  byId('register').hidden=true;
  message(result.tracking?'Consulta la solicitud y su estado desde el seguimiento privado.':'Si es la primera solicitud para esta capacitación, recibirás un correo con el enlace de seguimiento. Si ya te inscribiste, utiliza el enlace anterior.');
  if (result.tracking) {
    const link=document.createElement('a');
    link.href=result.tracking;
    link.textContent='Abrir seguimiento';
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
  byId('profile-create').reset();
  if (!result.activation) {
    message('Si tu perfil puede activarse, recibirás un enlace por correo. Los perfiles ya activos pueden iniciar sesión.');
    return;
  }
  const next=program?('?programa='+encodeURIComponent(program)):'';
  messageLink('Activa el perfil ficticio con este enlace de QA.',
              '/academy/perfil'+next+'#'+result.activation,'Activar mi perfil');
  byId('profile-create').hidden=true;
});

submit(byId('profile-login'),async form=>{
  await api('profile/login',{method:'POST',body:JSON.stringify(Object.fromEntries(form))});
  byId('profile-login').reset();
  message('Sesión iniciada.');
  await showProfile();
});

submit(byId('profile-activate'),async form=>{
  const body={token:location.hash.slice(1),password:form.get('password')};
  await api('profile/activation',{method:'POST',body:JSON.stringify(body)});
  history.replaceState(null,'',location.pathname+location.search);
  byId('profile-activate').reset();
  message('Correo verificado y perfil activo.');
  await showProfile();
});

submit(byId('profile-reset'),async form=>{
  const result=await api('profile/reset',{method:'POST',body:JSON.stringify(Object.fromEntries(form))});
  byId('profile-reset').reset();
  if(result.reset){
    messageLink('Usa este enlace de recuperación en QA.',
                '/academy/perfil?recuperar=1#'+result.reset,'Restablecer contraseña');
  } else {
    message('Si el correo tiene un perfil activo, recibirás un enlace de recuperación.');
  }
});

submit(byId('profile-reset-complete'),async form=>{
  const body={token:location.hash.slice(1),password:form.get('password')};
  await api('profile/reset/complete',{method:'POST',body:JSON.stringify(body)});
  history.replaceState(null,'','/academy/perfil');
  byId('profile-reset-complete').reset();
  message('Contraseña cambiada. Inicia sesión de nuevo.');
  await showProfile();
});

submit(byId('profile-update'),async form=>{
  await api('profile',{method:'PATCH',body:JSON.stringify(Object.fromEntries(form))});
  message('Nombre del perfil actualizado.');
  await showProfile();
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
  const resetting=Boolean(profileToken)&&new URLSearchParams(location.search).get('recuperar')==='1';
  const data=await api('profile');
  byId('profile-area').hidden=false;
  byId('profile-activate').hidden=!profileToken||resetting;
  byId('profile-reset-complete').hidden=!resetting;
  for(const id of ['profile-create','profile-login','profile-reset']) byId(id).hidden=Boolean(data.profile)||Boolean(profileToken);
  byId('profile-summary').hidden=!data.profile||Boolean(profileToken);
  if(!data.profile||profileToken)return;
  byId('profile-name').textContent=data.profile.name+' · '+data.profile.email;
  byId('profile-update').elements.name.value=data.profile.name;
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
  if(program&&!byId('profile-next')){
    const link=document.createElement('a');
    link.id='profile-next';
    link.className='button';
    link.href='/academy/inscripcion?programa='+encodeURIComponent(program);
    link.textContent='Continuar a la solicitud de cupo';
    byId('profile-name').after(link);
  }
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
    if(program==='forenses-2026'){
      byId('conditions').querySelector('ol').hidden=true;
      byId('program-terms').hidden=false;
      byId('program-terms').textContent='La asistencia en vivo es gratuita. El paquete académico es opcional y requiere confirmación por separado.';
    }
    if(data.profile_required){
      if(apiBase){
        location.replace(apiBase+'/academy/inscripcion?programa='+encodeURIComponent(program));
        return;
      }
      if(data.preview)message('Entorno de prueba. Usa datos ficticios y un correo terminado en .test.');
      byId('condition-request').textContent='Solicita un cupo con tu perfil REP.';
      const session=await api('profile');
      const link=byId('profile-link');
      link.hidden=false;
      if(!session.profile){
        link.href='/academy/perfil?programa='+encodeURIComponent(program);
        return;
      }
      link.textContent='Ver mi perfil';
      for(const key of ['name','email']){
        byId('register').elements[key].value=session.profile[key];
        byId('register').elements[key].readOnly=true;
      }
    }
    for(const option of data.modalities) byId('register').elements.modality.add(new Option(option));
    if(data.preview) message('Entorno de prueba. Usa datos ficticios y un correo terminado en .test.');
    if(program==='forenses-2026'){
      const {modality,tariff,package_consent:consent}=byId('register').elements;
      modality.value='Asistencia gratuita';
      function updateChoice(){
        const optional=modality.value==='Paquete académico opcional';
        consent.checked=false;
        consent.required=optional;
        consent.disabled=!optional;
        byId('package-label').hidden=!optional;
        byId('tariff-label').hidden=!optional;
        tariff.value='general';
        byId('conditions').querySelector('ol').hidden=!optional;
        byId('program-terms').hidden=false;
        byId('program-terms').textContent=optional?'El paquete incluye materiales, grabaciones y certificación según requisitos.':'Solicita tu cupo gratuito. REP confirmará el acceso al directo. No debes pagar ni presentar comprobante.';
      }
      modality.addEventListener('change',updateChoice);
      updateChoice();
    }
    byId('register').hidden=false;
  }catch(error){message(error.message,true);}
}
initialize();
