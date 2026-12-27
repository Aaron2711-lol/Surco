/* Una app de Android de mentiras para probar la página: cumple el contrato de window.SurcoNative (ver android/README.md).
   «Media3» aquí es una posición en una cola y un reloj. Guarda su estado aparte de la página, como la app de verdad:
   si la página se recarga, la música sigue. */
{
const KEY='app-simulada',load=()=>{try{return JSON.parse(localStorage.getItem(KEY))}catch(e){return null}};
const s=load()||{v:0,cola:null,i:0,suena:false,t:0,at:Date.now()},LAT=12,D=12;
const save=()=>localStorage.setItem(KEY,JSON.stringify(s));
const time=()=>Math.min(D,s.suena?s.t+(Date.now()-s.at)/1000:s.t);
const go=t=>{s.t=t;s.at=Date.now()};
let hi=false;
const send=m=>setTimeout(()=>native.onmessage&&native.onmessage({data:typeof m==='string'?m:JSON.stringify(m)}),LAT);
const state=x=>{save();if(hi)send({ev:'estado',v:s.v,i:s.i,suena:s.suena,t:time(),d:s.cola?D:0,...x})};
const native=window.SurcoNative={onmessage:null,postMessage(txt){const m=JSON.parse(txt);app.log.push(m);
 if(m.op==='post'){const a=app.answer[m.path]||{};if(a.cancelado)return send({n:m.n,data:a});
  const add=app.addons[m.path.replace(/\/\w+$/,'')];
  if(add){if(a.error)return send({n:m.n,data:a});const {key,token,...rest}=m.body;Object.assign(add,rest,a);return send({n:m.n,data:add})}
  fetch(m.path,{method:'POST',headers:{'Content-Type':'application/json','X-Surco':'1','X-Puente':'1'},body:JSON.stringify({...m.body,...a})}).then(r=>r.json()).then(data=>send({n:m.n,data}));return}
 if(m.v!==undefined)s.v=m.v;
 if(m.op==='hola'){hi=true;state(s.cola?{cola:s.cola}:{});return}
 if(m.op==='abrir'){s.cola=m;s.i=m.i;s.suena=true;go(0)}
 else if(m.op==='cola'){s.cola=m;s.i=m.i}
 else if(m.op==='play'){go(time());s.suena=true}
 else if(m.op==='pausa'){const t=time();s.suena=false;go(t)}
 else if(m.op==='ir')go(m.t);
 else return;
 state()}};
const app=window.app={log:[],send,ops:o=>app.log.filter(m=>m.op===o),
 /* la app cambia de pista sola: terminó la anterior o la cambiaron desde la pantalla de bloqueo */
 move(i){s.i=i;go(0);state()},
 titles:()=>s.cola.ids,
 /* escogieron otra cosa en el coche */
 put(ids,i,ctx){s.cola={ids,i,luego:0,ctx};s.i=i;s.suena=true;go(0);state({cola:s.cola})},
 /* si se pone, contesta /api/status en lugar de surco.py: un teléfono sin permiso, sin música o a medio escaneo */
 status:null,
 /* las listas que la app encontró en archivos del teléfono; una propia con el mismo nombre las tapa */
 files:[],
 /* cómo van los complementos; las pruebas lo cambian y mandan «complementos» */
 addons:{'/api/sync':{enabled:false,url:'',last:0,busy:false,error:''},'/api/listenbrainz':{enabled:false,user:'',waiting:0,busy:false,error:''}},
 /* lo que el usuario eligió en el selector de archivos de Android, por ruta de la API */
 answer:{}};
const real=window.fetch;
window.fetch=(p,o)=>{
 if(p==='/api/playlists'&&!(o&&o.body))return real(p,o).then(r=>r.json()).then(own=>new Response(JSON.stringify([...own,...app.files.filter(f=>!own.some(x=>x.name===f.name))])));
 const x=app.addons[p]||app.status&&{'/api/status':app.status,'/api/library':{version:0,albums:[]}}[p];return x?Promise.resolve(new Response(JSON.stringify(x))):real(p,o)};
}
