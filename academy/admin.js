const el=id=>document.getElementById(id);
const productForm=el('product');
const selection=el('products');
const usd=value=>value===null?'Pendiente':new Intl.NumberFormat('es-EC',{style:'currency',currency:'USD'}).format(value/100);
const stages={received:'Recibida',quoted:'Cupo revisado',enrolled:'Matriculada',access:'Acceso autorizado',complete:'Requisitos confirmados',certificate:'Certificado registrado',cancelled:'Cancelada'};
const mailTypes={verify:'Verificación',quote:'Instrucciones',welcome:'Bienvenida'};
const mailStates={queued:'En cola',sending:'En despacho',accepted:'Aceptado por el servidor de correo',review:'Requiere revisión'};
let record;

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
el("check-mail").addEventListener("click",async event=>{
  const button=event.currentTarget;
  button.disabled=true;
  try{
    const result=await api("/check-mail",{method:"POST",data:{}});
    if(result.state==="ready")note("Firma verificada y cuota disponible. No se envió correo.");
    else if(result.state==="quota")note("Puente verificado sin cuota disponible.",true);
    else note("No se confirmó el puente. Revisa su versión, permisos y configuración.",true);
  }catch(error){note(error.message,true);}
  finally{button.disabled=false;}
});
async function refresh(selected=selection.value){
  const search=el('search').elements.q.value.trim();
  const data=await api(search?'?q='+encodeURIComponent(search):'');
  if(data.deployment){
    const missing=data.deployment.missingRooms;
    if(missing)el("rooms").textContent=missing.length
      ? "Sin enlace de curso válido en el panel. "+missing.join(", ")+"."
      : "Enlaces con formato válido. Confirma en Google la actividad del aula y cada invitación.";
    const pending=Object.entries(data.deployment.checks).filter(([,ok])=>!ok).map(([label])=>label);
    const banner=el("deployment");
    banner.hidden=false;
    banner.textContent="Modo "+data.deployment.mode+". "+(pending.length
      ? "Antes de abrir inscripciones, revisa "+pending.join(", ")+"."
      : "Configuración comercial presente. Verifica la entrega del correo y el acceso al aula.");
  }
  selection.replaceChildren(new Option('Nueva capacitación',''),...data.products.map(item=>new Option(item.title,item.id)));
  selection.value=selected;
  el('registrations').replaceChildren(...data.registrations.map(item=>{
    const button=node('button','Revisar',{type:'button'});
    button.addEventListener('click',()=>openReview(item.id,true).catch(error=>note(error.message,true)));
    return row([item.title,`${item.name} · ${item.email} · ${item.modality} · ${item.tariff==='member'?'Miembro':'General'}`,
      stages[item.state],usd(item.amount),usd(item.paid),button]);
  }));
  el('report').replaceChildren(...data.report.map(item=>row([item.title,item.registrations,item.enrolled,
    new Intl.NumberFormat('es-EC',{style:'percent',maximumFractionDigits:1}).format(item.enrolled/item.registrations),usd(item.sales)])));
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
  for(const option of ['active','accepting','recordingsAvailable'])data[option]=form.has(option);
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
  el('decision').reset();
  el('receipts').replaceChildren(...data.receipts.map(receiptPanel));
  el('audit').replaceChildren(...data.audit.map(entry=>node('li',`${entry.created_at} UTC · ${entry.actor} · ${stages[entry.action]||entry.action}${entry.details?' · '+entry.details:''}`)));
  el('mail').replaceChildren(...data.mail.map(entry=>{
    const item=node('li',`${mailTypes[entry.kind]} · ${mailStates[entry.state]}`);
    if(entry.state==='queued' && data.preview===false){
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
  await api('/registration/'+encodeURIComponent(record),{method:'POST',data});
  await refresh();
  await openReview(record);
  note('Decisión registrada.');
});
handle(el('search'),async()=>{await refresh();});
refresh().then(data=>{
  if(data.preview)note('Entorno de prueba. Los correos quedan en la cola simulada.');
  return editProduct('');
}).catch(error=>note(error.message,true));
