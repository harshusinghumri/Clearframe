'use strict';
const board=$('photoBoard'), maskCanvas=$('mask'), viewport=$('photoViewport');
let original='',edited='',marks=[],strokes=[],active=null,tool='paint',zoom=1;
let revision=0,repairTimer,photoAbort=null,comparing=false,waiting=false;
let forceRebuild=false;
function repairMode(force){
  forceRebuild=force;
  for(const id of ['natural','rebuild']){
    const on=(id==='rebuild')===force;
    $(id).classList.toggle('on',on);$(id).setAttribute('aria-pressed',String(on))
  }
  $('repairTip').textContent=force?'Recreates the selected sparkle area using nearby patterns.':'Keeps visible detail. Try Rebuild if a sparkle remains.';
}
for(const id of ['natural','rebuild'])$(id).onclick=()=>{
  if(forceRebuild===(id==='rebuild'))return;
  repairMode(id==='rebuild');updatePhoto()
};
const picked=()=>Array.from($('sparkles').querySelectorAll('input:checked'),e=>Number(e.value));
function clearPhoto(){
  ++revision;clearTimeout(repairTimer);photoAbort?.abort();
  if(edited)URL.revokeObjectURL(edited);
  $('photoView').removeAttribute('src');$('savePhoto').removeAttribute('href');
  maskCanvas.width=maskCanvas.height=1;
  original=edited='';active=null;marks=[];strokes=[];waiting=false;
}
function setTool(name){
  tool=name;
  for(const b of document.querySelectorAll('[data-tool]')){
    b.classList.toggle('on',b.dataset.tool===tool);
    b.setAttribute('aria-pressed',String(b.dataset.tool===tool))
  }
  $('widthPanel').hidden=tool==='rect';
  $('letterPanel').hidden=tool!=='rect';
  $('toolHelp').textContent=({paint:'Paint just over the mark and its edges. Release to repair.',rect:'Drag a tight box around the mark. Smaller selections preserve more detail.',erase:'Brush away parts of your manual selection to restore the original pixels.'})[tool];
  $('brushTip').hidden=true;
  if(tool==='erase')$('showMask').checked=true;
  paintOverlay()
}
function sizeBoard(){
  if(!original||!info||$('photoEditor').hidden)return;
  const scale=Math.min(viewport.clientWidth/info.w,viewport.clientHeight/info.h)*zoom;
  board.style.width=Math.round(info.w*scale)+'px';
  board.style.height=Math.round(info.h*scale)+'px';
  $('fit').textContent=zoom===1?'Fit':Math.round(zoom*100)+'%';
  $('smaller').disabled=zoom<=1;$('bigger').disabled=zoom>=8
}
function changeScale(z){
  const nx=(viewport.scrollLeft+viewport.clientWidth/2)/Math.max(1,viewport.scrollWidth);
  const ny=(viewport.scrollTop+viewport.clientHeight/2)/Math.max(1,viewport.scrollHeight);
  zoom=Math.max(1,Math.min(8,z));sizeBoard();
  viewport.scrollLeft=nx*viewport.scrollWidth-viewport.clientWidth/2;
  viewport.scrollTop=ny*viewport.scrollHeight-viewport.clientHeight/2
}
window.addEventListener('resize',sizeBoard);
$('bigger').onclick=()=>changeScale(zoom*2);
$('smaller').onclick=()=>changeScale(zoom/2);
$('fit').onclick=()=>changeScale(1);
function paintOverlay(){
  if(!original)return;
  const ctx=maskCanvas.getContext('2d'),w=maskCanvas.width,h=maskCanvas.height;
  ctx.clearRect(0,0,w,h);
  if(!$('showMask').checked&&!active&&!waiting)return;
  ctx.save();
  ctx.scale(w/info.w,h/info.h);ctx.lineCap='round';ctx.lineJoin='round';
  ctx.fillStyle=ctx.strokeStyle='#ff4971';
  for(const op of (active?[...strokes,active]:strokes)){
    ctx.globalCompositeOperation=op.tool==='erase'?'destination-out':'source-over';
    const [x,y]=op.points[0],px=x*info.w,py=y*info.h;
    if(op.tool==='rect'||op.tool==='text'){
      const last=op.points.at(-1);
      ctx.fillRect(px,py,last[0]*info.w-px,last[1]*info.h-py)
    }else{
      ctx.lineWidth=op.width;ctx.beginPath();ctx.arc(px,py,op.width/2,0,Math.PI*2);ctx.fill();
      ctx.beginPath();ctx.moveTo(px,py);
      for(const p of op.points)ctx.lineTo(p[0]*info.w,p[1]*info.h);
      ctx.stroke()
    }
  }
  ctx.restore();
  if($('showMask').checked){
    ctx.lineWidth=Math.max(2,w/420);ctx.strokeStyle='#13f5c1';
    for(const i of picked()){
      const [x,y,n]=marks[i];ctx.strokeRect(x*w/info.w,y*h/info.h,n*w/info.w,n*h/info.h)
    }
  }
}
function showPhoto(){
  $('photoBefore').classList.toggle('on',comparing);
  $('photoAfter').classList.toggle('on',!comparing);
  const src=comparing||!edited?original:edited;
  if(src&&$('photoView').src!==src)$('photoView').src=src;
  $('working').hidden=!waiting;
  $('undo').disabled=$('clearStrokes').disabled=!strokes.length;
  const canSave=edited&&!waiting&&!active;
  const link=$('savePhoto');
  if(canSave)link.href=edited;else link.removeAttribute('href');
  link.setAttribute('aria-disabled',String(!canSave));
  $('photoHint').textContent=waiting?'Repairing locally. This may take a few seconds…':comparing?'Original image':edited?'Full-resolution PNG ready.':'Brush over a mark to remove it.';
  paintOverlay()
}
function updatePhoto(){
  const current=++revision;
  clearTimeout(repairTimer);photoAbort?.abort();$('alert').hidden=true;
  comparing=false;
  const selected=picked();
  if(!selected.length&&!strokes.some(o=>o.tool!=='erase')){
    if(edited)URL.revokeObjectURL(edited);
    edited='';waiting=false;showPhoto();return
  }
  waiting=true;showPhoto();
  repairTimer=setTimeout(async()=>{
    const controller=photoAbort=new AbortController();
    try{
      const response=await fetch('/'+job+'/repair',{method:'POST',headers:{'X-Clearframe':'1','Content-Type':'application/json'},body:JSON.stringify({selected,strokes,rebuild:forceRebuild}),signal:controller.signal});
      if(!response.ok)throw Error((await response.json()).error||'Could not repair this area.');
      const result=await response.blob();
      if(current!==revision)return;
      const url=URL.createObjectURL(result);
      const im=new Image();im.src=url;
      try{await im.decode()}catch(e){URL.revokeObjectURL(url);throw e}
      if(current!==revision){URL.revokeObjectURL(url);return}
      if(edited)URL.revokeObjectURL(edited);
      edited=url
    }catch(e){
      if(current!==revision)return;
      if(edited)URL.revokeObjectURL(edited);
      edited='';error(e.message)
    }finally{
      if(current===revision){waiting=false;showPhoto()}
    }
  },120)
}
async function startPhoto(s,id){
  clearPhoto();
  const src='/'+job+'/original',im=$('photoView');im.src=src;
  await im.decode();
  if(runId!==id)return;
  original=im.src;marks=s.marks;
  $('repairOptions').hidden=!marks.length;repairMode(false);
  $('photoName').textContent=filename;
  $('photoSize').textContent=info.w+' × '+info.h;
  $('photoMeta').textContent=info.format+'  ·  '+$('photoSize').textContent+' px';
  $('savePhoto').download=filename.replace(/\.[^.]+$/,'')+'-clean.png';
  $('savePhoto').removeAttribute('href');
  $('sparkles').replaceChildren();
  for(const [i,[x,y,n]] of marks.entries()){
    const label=document.createElement('label'),input=document.createElement('input');
    label.className='check';input.type='checkbox';input.value=i;input.checked=true;
    input.onchange=updatePhoto;
    label.append(input,'Sparkle · '+(y<info.h/2?'top ':'bottom ')+(x<info.w/2?'left':'right'));
    $('sparkles').append(label)
  }
  if(!marks.length){
    const p=document.createElement('p');p.className='muted';p.textContent='No corner sparkle detected. Use the brush or box to select a watermark.';$('sparkles').append(p)
  }
  const ratio=Math.min(1,2400/Math.max(info.w,info.h));
  maskCanvas.width=Math.max(1,Math.round(info.w*ratio));maskCanvas.height=Math.max(1,Math.round(info.h*ratio));
  const short=Math.min(info.w,info.h);
  $('diameter').max=Math.max(5,Math.min(512,Math.floor(short/4)));
  $('diameter').value=Math.max(2,Math.round(short*.035));
  $('diameter').oninput();$('showMask').checked=false;$('lettersOnly').checked=false;
  show('photoEditor');setTool('paint');changeScale(1);updatePhoto()
}
$('diameter').oninput=()=>{$('sizeText').textContent=$('diameter').value+' px'};
$('showMask').onchange=paintOverlay;
$('photoBefore').onclick=()=>{comparing=true;$('showMask').checked=false;showPhoto()};
$('photoAfter').onclick=()=>{comparing=false;showPhoto()};
$('undo').onclick=()=>{if(strokes.length){strokes.pop();updatePhoto()}};
$('clearStrokes').onclick=()=>{strokes=[];updatePhoto()};
window.addEventListener('keydown',e=>{
  if(!$('photoEditor').hidden&&(e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='z'){
    e.preventDefault();$('undo').click()
  }
});
document.querySelectorAll('[data-tool]').forEach(b=>b.onclick=()=>setTool(b.dataset.tool));
function cursor(e){
  const rect=board.getBoundingClientRect(),x=e.clientX-rect.left,y=e.clientY-rect.top;
  const diameter=Number($('diameter').value)*rect.width/info.w;
  const tip=$('brushTip');tip.hidden=tool==='rect'||e.pointerType==='touch';
  Object.assign(tip.style,{left:x+'px',top:y+'px',width:diameter+'px',height:diameter+'px'});
  const normalized=n=>Number(Math.max(0,Math.min(1,n)).toFixed(6));
  return [normalized(x/rect.width),normalized(y/rect.height)]
}
maskCanvas.onpointerdown=e=>{
  if(active||e.button!==0)return;
  if(strokes.length>=150){error('Undo or clear a stroke before adding another.');return}
  maskCanvas.setPointerCapture(e.pointerId);
  active={tool,width:Number($('diameter').value),points:[cursor(e)]};
  showPhoto()
};
maskCanvas.onpointermove=e=>{
  const pt=cursor(e);if(!active||!maskCanvas.hasPointerCapture(e.pointerId))return;
  if(active.tool==='rect')active.points[1]=pt;
  else if(active.points.length<12000)active.points.push(pt);
  paintOverlay()
};
maskCanvas.onpointerleave=()=>{$('brushTip').hidden=true};
maskCanvas.onpointercancel=()=>{active=null;showPhoto()};
maskCanvas.onpointerup=e=>{
  if(!active||!maskCanvas.hasPointerCapture(e.pointerId))return;
  if(active.tool==='rect'){
    active.points[1]=cursor(e);
    if($('lettersOnly').checked)active.tool='text';
  }
  strokes.push(active);active=null;
  if(tool==='erase')$('showMask').checked=false;
  updatePhoto()
};
