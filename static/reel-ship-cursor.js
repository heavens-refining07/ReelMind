/* Decorative smoke only. Never intercepts input and never tracks a user remotely. */
(()=>{
  'use strict';
  const fine=matchMedia('(hover: hover) and (pointer: fine)');
  const reduced=matchMedia('(prefers-reduced-motion: reduce)');
  const LIMIT=28, LIFE=620, INTERVAL=20, DISTANCE=5;
  const layer=document.createElement('div');layer.className='cursor-smoke-layer';layer.setAttribute('aria-hidden','true');
  const pool=Array.from({length:LIMIT},()=>{
    const node=document.createElement('span');node.className='cursor-smoke-puff';node.hidden=true;layer.append(node);
    return {node,animation:null};
  });
  let next=0,lastX=null,lastY=null,lastTime=0;
  function clear(){
    for(const slot of pool){slot.animation?.cancel();slot.animation=null;slot.node.hidden=true;}
    lastX=null;lastY=null;lastTime=0;layer.remove();
  }
  function emit(x,y,dx,dy){
    const host=document.querySelector('dialog[open]')||document.body;
    if(layer.parentNode!==host)host.append(layer);
    const slot=pool[next];next=(next+1)%LIMIT;
    slot.animation?.cancel();slot.node.hidden=false;
    slot.node.style.left=(Math.round(x)+25)+'px';slot.node.style.top=(Math.round(y)+25)+'px';
    const driftX=Math.max(-12,Math.min(12,-dx*.24)),driftY=Math.max(-12,Math.min(12,-dy*.24));
    const animation=slot.node.animate([
      {transform:'translate(0,0) scale(.76)',opacity:.90},
      {transform:'translate('+driftX+'px,'+driftY+'px) scale(1.35)',opacity:.60,offset:.45},
      {transform:'translate('+(driftX+7)+'px,'+(driftY+7)+'px) scale(1.85)',opacity:0}
    ],{duration:LIFE,easing:'ease-out',fill:'both'});
    slot.animation=animation;
    animation.onfinish=()=>{if(slot.animation===animation){slot.node.hidden=true;slot.animation=null;animation.cancel();}};
  }
  function onMove(e){
    if(!fine.matches||reduced.matches||e.pointerType!=='mouse')return;
    if(e.target instanceof Element&&e.target.closest('input[type="text"],input[type="search"],textarea,[contenteditable="true"]')){lastX=null;lastY=null;return;}
    const x=e.clientX,y=e.clientY,now=performance.now();
    if(lastX===null){lastX=x;lastY=y;lastTime=now;return;}
    const dx=x-lastX,dy=y-lastY;
    if(Math.hypot(dx,dy)<DISTANCE||now-lastTime<INTERVAL)return;
    lastX=x;lastY=y;lastTime=now;emit(x,y,dx,dy);
  }
  window.addEventListener('pointermove',onMove,{passive:true});
  window.addEventListener('blur',clear);
  document.addEventListener('pointerleave',clear,{passive:true});
  fine.addEventListener('change',clear);reduced.addEventListener('change',clear);
})();
