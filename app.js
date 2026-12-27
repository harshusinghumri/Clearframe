'use strict';
const $=id=>document.getElementById(id);
const icons={
  photo:'<rect x="3" y="4" width="18" height="16" rx="3"/><circle cx="9" cy="9" r="2"/><path d="m4 18 5-5 3 3 4-5 5 6"/>',
  paint:'<path d="M9 14 19 3a2 2 0 0 1 3 3L11 16M11 16q-1 5-9 5 2-1 2-4a4 4 0 0 1 7-1Z"/>',
  erase:'<path d="m3 14 11-11 8 8-10 10H9l-6-6ZM8 9l9 8m-5 4h10"/>',
  undo:'<path d="m9 4-6 6 6 6m-6-6h11a6 6 0 0 1 0 12"/>',
  help:'<circle cx="12" cy="12" r="9.5"/><path d="M9.2 9a2.85 2.85 0 1 1 4.7 2.2c-1 .8-1.9 1.2-1.9 2.8M12 17h.01"/>',
  lock:'<rect x="5" y="10" width="14" height="11" rx="2.5"/><path d="M8 10V7a4 4 0 0 1 8 0v3m-4 5v2"/>',
  play:'<path d="M5 4q0-2 2-1l13 8q1.4 1 0 2L7 21q-2 1-2-1Z"/>',
  upload:'<path d="M12 16V3m-5 5 5-5 5 5M4 14v5a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-5"/>',
  download:'<path d="M12 15V3m-5 7 5 5 5-5M4 16v3a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-3"/>',
  x:'<path d="M6 6l12 12M6 18 18 6"/>',
  return:'<path d="M4 12h16M12 4v16"/>',
  draw:'<path d="M8 4H4v4m0 8v4h4m8 0h4v-4m0-8V4h-4m-4 0h.01M12 20h.01M4 12h.01M20 12h.01"/>',
  expand:'<path d="M4 9V4h5m6 0h5v5M4 15v5h5m6 0h5v-5"/>',
  magic:'<path d="M9 4q1 7 7 8-6 1-7 8-1-7-7-8 6-1 7-8ZM18 2v6m-3-3h6m-2 11v4m-2-2h4"/>'
};
function icon(key){return '<svg aria-hidden="true" viewBox="0 0 24 24">'+icons[key]+'</svg>'}
document.querySelectorAll('[data-icon]').forEach(el=>el.innerHTML=icon(el.dataset.icon));
let job='',filename='',info=null,areas=[],frames=null,after=true,drawing=false,origin=null,requestId=0,runId=0,upload=null,rendering=false;
const wait=ms=>new Promise(resolve=>setTimeout(resolve,ms));
function show(id){
  for(const name of ['landing','waiting','editor','photoEditor','complete'])$(name).hidden=name!==id;
  $('alert').hidden=true;
  window.scrollTo(0,0);
}
function error(msg){$('alert').textContent=msg;$('alert').hidden=false;window.scrollTo(0,0)}
function stamp(t){
  const s=Math.floor(t);
  return Math.floor(s/60)+':'+String(s%60).padStart(2,'0')
}
async function api(action,data){
  const response=await fetch('/'+job+'/'+action,data?{method:'POST',headers:{'X-Clearframe':'1'},body:JSON.stringify(data)}:{});
  const result=await response.json();
  if(!response.ok)throw Error(result.error||'Unable to process this video.');
  return result
}
function reset(){
  clearPhoto();
  runId++;requestId++;
  if(upload)upload.abort();
  upload=null;
  $('result').pause();$('result').removeAttribute('src');$('result').load();
  if(job)api('close',{}).catch(()=>{});
  job='';info=null;frames=null;rendering=false;areas=[];drawing=false;origin=null;
  for(const el of ['still','full'])$(el).removeAttribute('src');
  $('file').value='';show('landing')
}
$('home').onclick=e=>{e.preventDefault();if(!rendering)reset()};
document.querySelectorAll('.reset').forEach(b=>b.onclick=reset);
$('help').onclick=()=>$('instructions').showModal();
document.querySelectorAll('.close').forEach(b=>b.onclick=()=>b.closest('dialog').close());
$('drop').onclick=()=>$('file').click();
$('file').onchange=e=>{if(e.target.files[0])start(e.target.files[0])};
for(const event of ['dragover','drop'])window.addEventListener(event,e=>e.preventDefault());
$('drop').ondragover=e=>{$('drop').classList.add('drag')};
$('drop').ondragleave=e=>{if(!$('drop').contains(e.relatedTarget))$('drop').classList.remove('drag')};
$('drop').ondrop=e=>{
  $('drop').classList.remove('drag');
  if(e.dataTransfer.files.length)start(e.dataTransfer.files[0])
};
for(const el of document.querySelectorAll('[data-sample]')){
  el.onclick=()=>start(null,el.dataset.sample)
}
function progress(title,note,n){
  $('phase').textContent=title;$('detail').textContent=note;
  $('progress').value=n;$('pct').textContent=Math.floor(n*100)+'%';
}
function send(file,photo){
  return new Promise((resolve,reject)=>{
    const xhr=upload=new XMLHttpRequest();
    xhr.open('POST',photo?'/photo':'/upload');xhr.setRequestHeader('X-Clearframe','1');xhr.responseType='json';
    xhr.upload.onprogress=e=>{if(e.total)progress('Reading your file',filename,e.loaded/e.total)};
    xhr.onload=()=>xhr.status===200?resolve(xhr.response.id):reject(Error(xhr.response?.error||'Cannot open file.'));
    xhr.onerror=()=>reject(Error('Could not reach Clearframe. Make sure the local server is running.'));
    xhr.onabort=()=>reject(Error('Canceled'));
    xhr.send(file)
  })
}
async function start(file,sample){
  const id=++runId;
  show('waiting');$('stop').disabled=false;
  progress('Reading your file','Preparing local preview…',0);
  try{
    if(sample){
      const res=await fetch('/'+sample+(sample==='balloons'?'.png':'.mp4'));
      if(!res.ok)throw Error('Could not load the sample.');
      file=new File([await res.blob()],sample==='balloons'?'Balloon valley.png':({lake:'Mountain lake',coast:'Sunset coast'})[sample]+'.mp4')
    }
    if(runId!==id)return;
    filename=file.name;
    const photo=file.type.startsWith('image/')||/\.(jpe?g|webp|png)$/i.test(filename);
    const key=await send(file,photo);
    if(id!==runId)return;
    job=key;upload=null;
    for(;;){
      const s=await api('status');
      if(runId!==id)return;
      if(s.state==='error')throw Error(s.error);
      if(s.state==='ready'){
        if(s.info.photo){info=s.info;await startPhoto(s,id);return}
        info=s.info;areas=s.boxes.map(box=>({box,auto:true}));$('track').checked=s.track;
        $('time').max=Math.max(0,info.duration-.05);$('time').value=s.time;$('duration').textContent=stamp(info.duration);
        document.querySelector('#editor .filename').textContent=filename;
        document.querySelector('.meta').textContent=info.w+' × '+info.h+'  ·  '+stamp(info.duration)+'  ·  '+(info.audio.length?'Audio included':'No audio');
        $('exportInfo').textContent=info.w+' × '+info.h;
        after=s.track||areas.length>0;
        show('editor');preview();return
      }
      progress('Looking for watermarks',photo?'Checking all four corners for sparkles…':'Checking eight frames for logos and sparkles…',s.progress);
      await wait(photo?110:380);if(runId!==id)return
    }
  }catch(e){if(runId===id){reset();error(e.message)}}
}
$('stop').onclick=async()=>{
  if(!rendering){reset();return}
  $('stop').disabled=true;$('detail').textContent='Stopping export…';
  try{await api('cancel',{})}catch(e){$('stop').disabled=false;error(e.message)}
};
const settings=()=>({time:Number($('time').value),boxes:areas.map(a=>a.box),track:$('track').checked});
function boxStyle(el,[x,y,w,h]){
  Object.assign(el.style,{left:x*100+'%',top:y*100+'%',width:w*100+'%',height:h*100+'%'})
}
function drawRect(b,star=false){
  const rect=document.createElement('div');rect.className='rect'+(star?' star':'');boxStyle(rect,b);$('overlays').append(rect);return rect
}
function display(){
  $('after').classList.toggle('on',after);$('before').classList.toggle('on',!after);
  $('overlays').replaceChildren();$('overlays').classList.toggle('draw',drawing);
  $('draw').classList.toggle('active',drawing);$('drawText').textContent=drawing?'Cancel drawing':'Draw an area';
  $('export').disabled=drawing||!$('busy').hidden||!(areas.length||$('track').checked);
  $('zoom').disabled=!frames;
  if(!frames)return;
  $('still').src=after?frames.clean:frames.original;
  if(!after){
    for(const a of areas)drawRect(a.box);
    for(const [x,y,s] of frames.hits)drawRect([x/info.w,y/info.h,Math.min(s,info.w-x)/info.w,Math.min(s,info.h-y)/info.h],true)
  }
  const n=frames.hits.length+areas.length;
  $('hint').textContent=drawing?'Drag over the watermark on this frame.':n?n+' area'+(n===1?'':'s')+' '+(after?'cleaned':'selected')+' on this frame.':$('track').checked?'No sparkle in this frame. Try another time.':'No areas selected. Draw a box or enable tracking.'
}
function list(){
  $('boxes').replaceChildren();
  areas.forEach((a,i)=>{
    const row=document.createElement('div');row.className='area';
    row.textContent=(a.auto?'Detected logo ':'Manual area ')+(i+1);
    const remove=document.createElement('button');remove.innerHTML=icon('x');remove.setAttribute('aria-label','Remove area '+(i+1));
    remove.onclick=()=>{areas.splice(i,1);preview()};
    row.append(remove);$('boxes').append(row)
  })
}
async function preview(){
  const id=++requestId;
  $('position').textContent=stamp(+$('time').value);
  $('busy').hidden=false;$('alert').hidden=true;drawing=false;origin=null;
  list();display();
  try{
    const data=await api('preview',settings());if(id!==requestId)return;
    frames={original:'data:image/jpeg;base64,'+data.original,clean:'data:image/jpeg;base64,'+data.clean,hits:data.hits};
    $('busy').hidden=true;display()
  }catch(e){if(id===requestId){$('busy').hidden=true;error(e.message);$('export').disabled=true}}
}
$('time').oninput=()=>{$('position').textContent=stamp(+$('time').value)};
$('time').onchange=preview;
$('track').onchange=()=>{after=true;preview()};
$('before').onclick=()=>{after=false;display()};
$('after').onclick=()=>{after=true;drawing=false;display()};
$('draw').onclick=()=>{drawing=!drawing;after=false;display()};
const overlay=$('overlays');
function point(e){
  const r=overlay.getBoundingClientRect();
  const bound=n=>Math.max(0,Math.min(1,n));
  return [bound((e.clientX-r.left)/r.width),bound((e.clientY-r.top)/r.height)]
}
function selection(e){
  const [x,y]=point(e),[a,b]=origin;
  return [Math.min(a,x),Math.min(b,y),Math.abs(a-x),Math.abs(b-y)]
}
let shape;
overlay.onpointerdown=e=>{
  if(!drawing||e.button!==0||!frames||origin)return;
  overlay.setPointerCapture(e.pointerId);origin=point(e);shape=drawRect([...origin,0,0])
};
overlay.onpointermove=e=>{if(origin)boxStyle(shape,selection(e))};
overlay.onpointercancel=()=>{origin=null;display()};
overlay.onpointerup=e=>{
  if(!origin)return;
  const b=selection(e);origin=null;
  if(areas.length>=12){error('Use up to 12 fixed areas.');display();return}
  if(b[2]*b[3]>.18){error('Choose a tighter box, under 18% of the frame.');display();return}
  if(b[2]*info.w<3||b[3]*info.h<3){display();return}
  areas.push({box:b,auto:false});after=true;preview()
};
let inspectAfter;
function inspect(){
  $('full').src=inspectAfter?frames.clean:frames.original;
  $('compare').textContent=inspectAfter?'Show before':'Show after'
}
$('zoom').onclick=()=>{inspectAfter=after;$('full').classList.add('fit');inspect();$('large').showModal()};
$('full').onclick=()=>$('full').classList.toggle('fit');
$('compare').onclick=()=>{inspectAfter=!inspectAfter;inspect()};
$('export').onclick=async()=>{
  const id=++runId;rendering=true;
  $('stop').disabled=false;show('waiting');progress('Preparing export',filename,0);
  try{
    await api('export',settings());
    for(;;){
      await wait(490);
      if(id!==runId)return;
      const s=await api('status');
      if(s.state==='error')throw Error(s.error);
      if(s.state==='canceled'){rendering=false;show('editor');return}
      if(s.state==='done'){
        rendering=false;const path='/'+job+'/result?v='+Date.now();
        $('result').src=path;$('download').href=path;$('download').download=filename.replace(/\.[^.]+$/,'')+'-clean.mp4';
        $('summary').textContent=info.w+' × '+info.h+'  ·  '+(s.bytes/1048576).toFixed(1)+' MB'+(info.audio.length?'  ·  Audio included':'')+(s.hits?'  ·  Sparkles cleaned in '+s.hits+' of '+s.frames+' frames':'');
        show('complete');return
      }
      if(!$('stop').disabled)progress(s.state==='queue'?'Waiting for another export':s.progress>.985?'Finishing your MP4':'Removing watermarks',s.frames?Number(s.frames).toLocaleString()+' frames processed':filename,s.progress)
    }
  }catch(e){rendering=false;show('editor');error(e.message)}
};
$('back').onclick=()=>{$('result').pause();$('result').removeAttribute('src');$('result').load();show('editor')};
window.addEventListener('beforeunload',e=>{if(rendering){e.preventDefault();e.returnValue=''}});
