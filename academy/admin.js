const el=id=>document.getElementById(id);
const productForm=el('product');
const selection=el('products');
const usd=value=>value===null?'Pendiente':new Intl.NumberFormat('es-EC',{style:'currency',currency:'USD'}).format(value/100);
const stages={received:'Recibida',quoted:'Cupo revisado',enrolled:'Matriculada',access:'Acceso autorizado',complete:'Requisitos confirmados',certificate:'Certificado registrado',cancelled:'Cancelada'};
const mailTypes={verify:'Verificación',quote:'Instrucciones',welcome:'Bienvenida'};
const mailStates={queued:'En cola',sending:'En despacho',accepted:'Aceptado por el servidor de correo',review:'Requiere revisión'};
const paymentActions=new Set(['quote','monthly_quote','cancel']);
let record;
let roles=[];

function node(tag,text,attrs={}){
  const item=document.createElement(tag);
  item.textContent=text;
  Object.assign(item,attrs);
  return item;
}
function note(text,error=false){
  const status=el('status');
  status.textContent=text;
  status.hidden=false;
  status.classList.toggle('error',error);
}
async function api(path, {method='GET',data,body}={}){
  const headers={'X-REP-Academy':'1'};
  if(data!==undefined){
    headers['Content-Type']='application/json';
    body=JSON.stringify(data);
  }
  const response=await fetch('/api/academy/admin'+path,{method,headers,body});
  const result=await response.json().catch(()=>({}));
  if(!response.ok) throw new Error(typeof result.detail==='string'?result.detail:'Revisa los campos o vuelve a iniciar sesión.');
  return result;
}
function handle(form, action){
  form.addEventListener('submit',async event=>{
    event.preventDefault();
    const button=form.querySelector('button');
    button.disabled=true;
    try{await action(new FormData(form));}catch(error){note(error.message,true);}
    finally{button.disabled=false;}
  });
}
function row(values){
  const item=node('tr','');
  for(const value of values){
    const cell=node('td','');
    cell.append(value instanceof Node?value:String(value));
    item.append(cell);
  }
  return item;
}
async function refresh(selected=selection.value){
  const search=el('search').elements.q.value.trim();
  const data=await api(search?'?q='+encodeURIComponent(search):'');
  roles=data.roles;
  el('catalog-admin').hidden=!roles.includes('catalog');
  el('registration-admin').hidden=!roles.includes('academic')&&!roles.includes('finance');
  el('finance-admin').hidden=!roles.includes('finance');
  el('profile-mail-admin').hidden=!roles.includes('mail');
  el('commercial-approval').hidden=!data.can_approve_offers;
  productForm.elements.commercialApproved.disabled=!data.can_approve_offers;
  selection.replaceChildren(new Option('Nueva capacitación',''),...data.products.map(item=>new Option(item.title,item.id)));
  selection.value=selected;
  el('registrations').replaceChildren(...data.registrations.map(item=>{
    const button=node('button','Revisar',{type:'button'});
    button.addEventListener('click',()=>openReview(item.id,true).catch(error=>note(error.message,true)));
    return row([item.title,`${item.name} · ${item.email} · ${item.modality} · ${item.tariff==='member'?'Miembro':'General'}`,
      stages[item.state],usd(item.amount),usd(item.paid),button]);
  }));
  el('report').replaceChildren(...data.report.map(item=>row([item.title,item.registrations,item.enrolled,
    new Intl.NumberFormat('es-EC',{style:'percent',maximumFractionDigits:1}).format(item.enrolled/item.registrations),
    item.paying_registrations,item.pending_receipts,usd(item.sales)])));
  return data;
}
async function editProduct(id){
  const item=id?await api('/product/'+encodeURIComponent(id)):{active:true,accepting:true};
  productForm.reset();
  productForm.elements.id.value=id;
  productForm.elements.id.readOnly=Boolean(id);
  for(const [key,value] of Object.entries(item)){
    const control=productForm.elements.namedItem(key);
    if(!control)continue;
    if(control.type==='checkbox')control.checked=Boolean(value);
    else if(key==='options')control.value=(value||[]).join('\n');
    else control.value=['generalPrice','preferredPrice'].includes(key)&&value!==null?value/100:(value??'');
  }
}
selection.addEventListener('change',()=>editProduct(selection.value).catch(error=>note(error.message,true)));
handle(productForm,async form=>{
  const id=form.get('id');
  const file=form.get('image');
  if(file.size>3*1024*1024)throw new Error('La imagen supera 3 MB.');
  const data=Object.fromEntries(form);
  delete data.id;
  delete data.image;
  data.options=data.options.split('\n').map(option=>option.trim()).filter(Boolean);
  for(const option of ['active','accepting','recordingsAvailable','commercialApproved'])data[option]=form.has(option);
  for(const price of ['generalPrice','preferredPrice'])data[price]=data[price]||null;
  await api('/product/'+encodeURIComponent(id),{method:'PUT',data});
  if(file.size){
    try{await api('/cover/'+encodeURIComponent(id),{method:'PUT',body:file});}
    catch(error){throw new Error('Ficha guardada. La imagen requiere corrección. '+error.message);}
  }
  note('Capacitación guardada.');
  await refresh(id);
  await editProduct(id);
});

function receiptPanel(item){
  const panel=node('details','');
  const receiptStates={pending:'Pendiente',verified:'Verificado',rejected:'Rechazado'};
  panel.append(node('summary',`${item.reference} · ${usd(item.amount)} · ${receiptStates[item.state]}`),
    node('a','Descargar comprobante',{href:'/api/academy/admin/receipt/'+item.id}));
  if(item.state!=='pending')return panel;
  const form=node('form','');
  const fields=[
    ['Resultado',node('select','',{name:'approved'})],
    ['Referencia bancaria única',node('input','',{name:'reference',maxLength:80})],
    ['Importe conciliado (USD)',node('input','',{name:'amount',type:'number',min:'.01',step:'.01',value:(item.amount/100).toFixed(2)})],
    ['Evidencia o motivo',node('input','',{name:'evidence',required:true,minLength:3,maxLength:300})]
  ];
  fields[0][1].append(new Option('Rechazar comprobante','no'),new Option('Confirmar abono conciliado','yes'));
  for(const [label, input] of fields){
    const field=node('label',label);
    field.append(input);
    form.append(field);
  }
  form.append(node('button','Registrar revisión'));
  handle(form,async values=>{
    await api('/receipt/'+item.id,{method:'POST',data:{approved:values.get('approved')==='yes',
      bank_reference:values.get('reference'),amount:values.get('amount')||null,evidence:values.get('evidence')}});
    await refresh();
    await openReview(record);
    note('Revisión del comprobante registrada.');
  });
  panel.append(form);
  return panel;
}

async function openReview(id, scroll=false){
  const data=await api('/registration/'+encodeURIComponent(id));
  record=id;
  const registration=data.registration;
  el('review').hidden=false;
  el('review-title').textContent=registration.title+' · '+id;
  el('review-state').textContent=stages[registration.state]+' · '+(registration.verified?'Correo verificado':'Correo pendiente de verificación');
  const decision=el('decision');
  decision.reset();
  const monthly=registration.product==='esquemas-2026'&&registration.modality==='Mensualidad';
  for(const option of decision.elements.action.options){
    const canReview=roles.includes(paymentActions.has(option.value)?'finance':'academic');
    const monthlyAllowed=monthly&&['enrolled','access'].includes(registration.state);
    option.disabled=option.hidden=!canReview||option.value==='monthly_quote'&&!monthlyAllowed;
  }
  decision.elements.action.value=Array.from(decision.elements.action.options).find(option=>!option.disabled)?.value||'';
  el('period-input').hidden=!monthly||!roles.includes('finance');
  decision.elements.periods.disabled=el('period-input').hidden;
  el('approved-periods').hidden=!data.periods.length;
  el('approved-periods').replaceChildren(...data.periods.map(item=>
    node('li',`${item.period} · ${{pending:'Comprobante pendiente',verified:'Abono verificado'}[item.state]||'Aprobado para pago'}`)
  ));
  el('receipts').replaceChildren(...data.receipts.map(receiptPanel));
  el('audit').replaceChildren(...data.audit.map(entry=>node('li',`${entry.created_at} UTC · ${entry.actor} · ${stages[entry.action]||entry.action}${entry.details?' · '+entry.details:''}`)));
  el('mail').replaceChildren(...data.mail.map(entry=>{
    const item=node('li',`${mailTypes[entry.kind]} · ${mailStates[entry.state]}`);
    if(entry.state==='queued'){
      const button=node('button','Despachar',{type:'button'});
      button.addEventListener('click',async()=>{
        button.disabled=true;
        try{await api('/mail/'+entry.id,{method:'POST'});await openReview(record);}
        catch(error){note(error.message,true);}
        finally{button.disabled=false;}
      });
      item.append(' ',button);
    }
    return item;
  }));
  if(scroll)el('review').scrollIntoView({block:'start'});
}
handle(el('decision'),async form=>{
  const data={action:form.get('action'),amount:form.get('amount')||null,instructions:form.get('instructions'),
    membership_verified:form.has('member'),evidence:form.get('evidence')};
  if(['quote','monthly_quote'].includes(data.action)&&form.has('periods')){
    data.periods=form.get('periods').split(',').map(month=>month.trim()).filter(Boolean);
  }
  await api('/registration/'+encodeURIComponent(record),{method:'POST',data});
  await refresh();
  await openReview(record);
  note('Decisión registrada.');
});
handle(el('search'),async()=>{await refresh();});
async function showProfileMail(){
  const data=await api('/profile-mail');
  const names={profile_verify:'Activación de perfil',profile_reset:'Recuperación de contraseña'};
  el('profile-mail').replaceChildren(...data.jobs.map(job=>{
    const item=node('li',`${names[job.kind]} · ${mailStates[job.state]} · ${job.created_at} UTC`);
    if(job.state==='queued'){
      const button=node('button','Despachar',{type:'button'});
      button.addEventListener('click',async()=>{
        button.disabled=true;
        try{await api('/profile-mail/'+job.id,{method:'POST'});await showProfileMail();}
        catch(error){note(error.message,true);}
        finally{button.disabled=false;}
      });
      item.append(' ',button);
    }
    return item;
  }));
}
refresh().then(async data=>{
  if(data.preview)note('Entorno de prueba. Los correos quedan en la cola simulada.');
  if(roles.includes('catalog')) await editProduct('');
  if(roles.includes('mail')) await showProfileMail();
}).catch(error=>note(error.message,true));
