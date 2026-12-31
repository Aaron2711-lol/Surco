/* Una app de Android de mentiras para probar la página: cumple el contrato de window.SurcoNative (ver android/README.md).
   «Media3» aquí es una posición en una cola y un reloj. Guarda su estado aparte de la página, como la app de verdad:
   si la página se recarga, la música sigue. */
{
const ROOT='/storage/emulated/0',KEY='app-simulada',load=()=>{try{return JSON.parse(localStorage.getItem(KEY))}catch(e){return null}};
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
  if(m.path==='/api/folders'){const {path,on}=m.body;if(!path.startsWith(ROOT+'/'))return send({n:m.n,data:{error:'No existe la carpeta: '+path}});
   for(const d in app.rules)if((d+'/').startsWith(path+'/'))delete app.rules[d];app.rules[path]=on;return send({n:m.n,data:{ok:true}})}
  fetch(m.path,{method:'POST',headers:{'Content-Type':'application/json','X-Surco':'1','X-Puente':'1'},body:JSON.stringify({...m.body,...a})}).then(r=>r.json()).then(data=>send({n:m.n,data}));return}
 if(m.v!==undefined)s.v=m.v;
 if(m.op==='camino'){if(m.codec)Object.assign(app.way,app.paired);send({ev:'camino',sys:'Android',...app.way});return}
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
 /* las carpetas del teléfono: cuántas canciones hay directo en cada una, y cuáles se apagaron o se prendieron */
 dirs:{},rules:{},
 folders(top){const on=d=>{for(;d;d=d.slice(0,d.lastIndexOf('/')))if(d in app.rules)return app.rules[d];return true},rows={};
  for(const [d,n] of Object.entries(app.dirs)){if(!d.startsWith(top+'/'))continue;const name=d.slice(top.length+1).split('/')[0],path=top+'/'+name,r=rows[path]||={path,name,n:0,on:0,more:false};
   r.n+=n;if(on(d))r.on+=n;if(d!==path)r.more=true}
  return Object.values(rows)},
 /* cómo van los complementos; las pruebas lo cambian y mandan «complementos» */
 addons:{'/api/sync':{enabled:false,url:'',last:0,busy:false,error:''},'/api/listenbrainz':{enabled:false,user:'',waiting:0,busy:false,error:''}},
 /* lo que el usuario eligió en el selector de archivos de Android, por ruta de la API */
 answer:{},
 /* por dónde sale el sonido, y lo que se sabe además cuando el usuario vincula sus audífonos */
 way:{name:'Bocina',kind:'bocina',hz:48000},paired:{},
 /* textos que trae la app: lo que dicen, y cuáles leyó la página */
 texts:{},read:[]};
const real=window.fetch;
window.fetch=(p,o)=>{
 if(p==='/api/playlists'&&!(o&&o.body))return real(p,o).then(r=>r.json()).then(own=>new Response(JSON.stringify([...own,...app.files.filter(f=>!own.some(x=>x.name===f.name))])));
 if(p.endsWith('.txt')){app.read.push(p);return Promise.resolve(new Response(app.texts[p]))}
 if(p.startsWith('/api/folders')){const all=app.folders(decodeURIComponent(p.slice(12))||ROOT);return new Promise(r=>setTimeout(()=>r(new Response(JSON.stringify(all))),LAT))}
 const x=app.addons[p]||app.status&&{'/api/status':app.status,'/api/library':{version:0,albums:[]}}[p];return x?Promise.resolve(new Response(JSON.stringify(x))):real(p,o)};
}
