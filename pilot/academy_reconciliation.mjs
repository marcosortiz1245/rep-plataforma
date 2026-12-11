// REP Academy: policy/reconciliation prototype. Trusted verified inputs ONLY.
// No network, payment collection, enrollment write, email or Classroom invitation.
export function decide(x){
  const e=x.enrollment||{}, p=x.policy||{}, m=x.membership||{}, a=x.authorization||{};
  const norm=s=>typeof s==="string"?s.trim().toLowerCase():"";
  const money=v=>Number.isSafeInteger(v)&&v>=0;
  const date=v=>typeof v==="string"&&/^\d{4}-\d{2}-\d{2}$/.test(v)&&Number.isFinite(Date.parse(v+"T00:00:00Z"))&&new Date(v+"T00:00:00Z").toISOString().slice(0,10)===v;
  const email=norm(e.email);
  const r={registration:"NO_VERIFICADO",payment:"SIN_REGISTRAR",paid:0,total:null,balance:null,member:false,live:false,classroom:false,release:false,certificate:false,issue:null};
  const stop=s=>{r.issue=s;return r};
  if(!e.id||!e.programId||!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)||e.verified!==true||e.duplicate===true)return stop("REGISTRO_NO_VERIFICADO");
  r.registration="REGISTRADO";
  if(p.id!==e.programId||p.approved!==true||p.available!==true||!["paid","open-live","member-course"].includes(p.mode)||!money(p.total)||!money(p.deposit)||p.deposit>p.total||!date(x.today))return stop("POLITICA_NO_VERIFICADA");
  if(p.mode==="open-live"&&(p.total!==0||p.deposit!==0)||p.mode==="paid"&&p.total===0)return stop("TARIFA_INCONSISTENTE");
  r.member=m.verified===true&&m.state==="ACTIVA"&&norm(m.email)===email&&date(m.start)&&date(m.expiry)&&m.start<=x.today&&x.today<=m.expiry;
  const legacy=e.priorAccessVerified===true&&e.priorAccessProgram===p.id;
  const included=p.mode==="member-course"&&p.included===true&&r.member;
  const individual=p.mode==="member-course"&&p.individualAllowed===true&&p.total>0;
  if(p.mode==="member-course"&&!legacy&&!included&&!individual)return stop("ACCESO_NO_HABILITADO");
  r.total=legacy||included||p.mode==="open-live"?0:p.total;
  const used=new Set((x.usedReferences||[]).map(norm).filter(Boolean));
  let pending=false,invalid=false;
  for(const v of x.payments||[]){
    if(v.state==="RECHAZADO")continue;
    if(v.state!=="VERIFICADO"){pending=true;continue}
    const ref=norm(v.reference);
    if(!ref||used.has(ref)||v.currency!=="USD"||!money(v.amount)||v.amount===0||v.enrollmentId!==e.id||v.programId!==p.id||norm(v.email)!==email||v.reconciled!==true||v.voided===true){invalid=true;continue}
    used.add(ref);r.paid+=v.amount;
    if(!Number.isSafeInteger(r.paid)||r.paid>r.total)invalid=true;
  }
  if(invalid){r.payment="EN_REVISION";return stop("CONCILIACION_AMBIGUA")}
  r.balance=r.total-r.paid;
  r.payment=r.total===0?"NO_REQUERIDO":r.balance===0?"PAGO_CONFIRMADO":r.paid>0?"PAGO_PARCIAL":pending?"COMPROBANTE_PENDIENTE_DE_VERIFICAR":"SIN_REGISTRAR";
  const threshold=p.accessAfterDeposit===true&&p.deposit>0?p.deposit:p.total;
  const paid=p.mode==="paid"&&r.paid>=threshold;
  const individualPaid=individual&&r.total>0&&r.balance===0;
  r.live=p.mode==="open-live"||paid||legacy||included||individualPaid;
  r.classroom=p.classroomIncluded===true&&(legacy||included||paid||individualPaid||(p.mode==="open-live"&&p.openClassroomApproved===true));
  r.release=r.classroom&&a.verified===true&&a.enrollmentId===e.id&&a.programId===p.id&&norm(a.email)===email&&a.classroomConfirmed===true;
  r.certificate=p.certificateIncludedInTotal===true&&r.total>0&&r.balance===0&&x.academicVerified===true&&x.certificateAuthorized===true;
  return r;
}
export function selfTest(){
  const results=[];
  const check=(name,ok)=>{if(!ok)throw Error(name);results.push(name)};
  const e={id:"SIM-001",programId:"DECE-2027",email:"qa@example.test",verified:true};
  const p={id:e.programId,mode:"paid",approved:true,available:true,total:3500,deposit:500,classroomIncluded:true,certificateIncludedInTotal:true};
  const a={verified:true,enrollmentId:e.id,programId:p.id,email:e.email,classroomConfirmed:true};
  const pay=(amount,reference="SIM-REF1",extra={})=>({amount,reference,state:"VERIFICADO",currency:"USD",reconciled:true,enrollmentId:e.id,programId:p.id,email:e.email,...extra});
  const base={today:"2026-12-11",enrollment:e,policy:p,payments:[]};
  const run=(patch={})=>decide({...base,...patch});
  check("No payment",run().balance===3500&&!run().release);
  check("Pending receipt not money",run({payments:[pay(500,"SIM-REF1",{state:"PENDIENTE"})]}).paid===0);
  check("Pending state",run({payments:[pay(500,"SIM-REF1",{state:"PENDIENTE"})]}).payment==="COMPROBANTE_PENDIENTE_DE_VERIFICAR");
  check("Deposit $5 balance $30",run({payments:[pay(500)]}).balance===3000);
  check("Partial",run({payments:[pay(500)]}).payment==="PAGO_PARCIAL");
  check("Deposit without policy no access",!run({payments:[pay(500)],authorization:a}).release);
  check("Approved deposit policy",run({policy:{...p,accessAfterDeposit:true},payments:[pay(500)],authorization:a}).release);
  check("Two payments",run({payments:[pay(500),pay(3000,"SIM-REF2")]}).balance===0);
  check("Full payment once",run({payments:[pay(3500)]}).payment==="PAGO_CONFIRMADO");
  check("Duplicate reference",run({payments:[pay(500),pay(3000)]}).payment==="EN_REVISION");
  check("Duplicate normalized",run({payments:[pay(500," SIM-REF1 "),pay(3000,"sim-ref1")]}).payment==="EN_REVISION");
  check("Previously used reference",run({payments:[pay(3500)],usedReferences:["sim-ref1"]}).payment==="EN_REVISION");
  for(const [key,value] of Object.entries({currency:"EUR",email:"another@example.test",enrollmentId:"OTHER",programId:"OTHER",reconciled:false,voided:true,reference:""}))check("Bad payment: "+key,run({payments:[pay(3500,"SIM-REF1",{[key]:value})]}).payment==="EN_REVISION");
  check("Overpayment",run({payments:[pay(4000)]}).payment==="EN_REVISION");
  check("Negative payment",run({payments:[pay(-500)]}).payment==="EN_REVISION");
  check("Fractional cents",run({payments:[pay(500.5)]}).payment==="EN_REVISION");
  check("Rejected ignored",run({payments:[pay(3500,"SIM-REF1",{state:"RECHAZADO"})]}).paid===0);
  check("No authorization",!run({payments:[pay(3500)]}).release);
  check("Authorized payment",run({payments:[pay(3500)],authorization:a}).release);
  for(const [key,value] of Object.entries({verified:false,email:"another@example.test",programId:"OTHER",enrollmentId:"OTHER",classroomConfirmed:false}))check("Bad authorization: "+key,!run({payments:[pay(3500)],authorization:{...a,[key]:value}}).release);
  check("No certificate automatically",!run({payments:[pay(3500)]}).certificate);
  check("Certificate verified",run({payments:[pay(3500)],academicVerified:true,certificateAuthorized:true}).certificate);
  check("No certificate with deposit",!run({payments:[pay(500)],academicVerified:true,certificateAuthorized:true}).certificate);
  check("Duplicate registration",!run({enrollment:{...e,duplicate:true},payments:[pay(3500)],authorization:a}).release);
  check("Unverified registration",!run({enrollment:{...e,verified:false},payments:[pay(3500)],authorization:a}).release);
  check("Unavailable",!run({policy:{...p,available:false},payments:[pay(3500)],authorization:a}).release);
  check("Unknown policy",!run({policy:{...p,approved:false},payments:[pay(3500)],authorization:a}).release);
  const c={...p,mode:"member-course",included:true,individualAllowed:true,total:1500,deposit:0,certificateIncludedInTotal:false};
  const m={verified:true,state:"ACTIVA",email:e.email,start:"2026-01-01",expiry:"2026-12-31"};
  check("Member no additional charge",run({policy:c,membership:m}).total===0);
  check("Member access authorized",run({policy:c,membership:m,authorization:a}).release);
  for(const [key,value] of Object.entries({expiry:"2026-12-10",start:"2026-12-12",verified:false,state:"PENDIENTE",email:"other@example.test"}))check("Bad membership: "+key,!run({policy:c,membership:{...m,[key]:value},authorization:a}).release);
  check("Invalid calendar date",!run({policy:c,membership:{...m,expiry:"2027-02-30"},authorization:a}).release);
  check("Course not included",!run({policy:{...c,included:false},membership:m,authorization:a}).release);
  check("Preserve prior access",run({policy:c,enrollment:{...e,priorAccessVerified:true,priorAccessProgram:p.id},authorization:a}).release);
  check("Legacy access different course",!run({policy:c,enrollment:{...e,priorAccessVerified:true,priorAccessProgram:"OTHER"},authorization:a}).release);
  check("Individual purchase",run({policy:c,payments:[pay(1500)],authorization:a}).release);
  check("Not sold individually",!run({policy:{...c,individualAllowed:false},payments:[pay(1500)],authorization:a}).release);
  check("Member certificate not automatically included",!run({policy:c,membership:m,academicVerified:true,certificateAuthorized:true}).certificate);
  const o={...p,mode:"open-live",total:0,deposit:0,certificateIncludedInTotal:false};
  check("Free event",run({policy:o}).live&&run({policy:o}).total===0);
  check("Free event not private campus",!run({policy:o,authorization:a}).release);
  check("Explicit free classroom",run({policy:{...o,openClassroomApproved:true},authorization:a}).release);
  check("No charge for free event",!run({policy:{...o,total:500}}).live);
  return {passed:results.length,checks:results};
}
