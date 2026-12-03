(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const token = location.hash.slice(1);
  const state = {step:0,maxStep:0,busy:false,diagnosed:false,saved:false,recording:false,finished:false,closed:false};
  const panels = ['diagnostics','calibration','accounts','connection'];
  const titles = ['Let’s see if<br>you’re ready.','Let’s find<br>your rhythm.','Your sites.<br>Your space.','Time to<br>meet your AI.'];
  const descriptions = [
    'Three quick checks, then you’re good to go.<br>Your everyday browser stays separate.',
    'Type a few practice sentences, move your mouse and scroll in the test area. Or keep the default pace.',
    'Sign in to the sites you need, by hand.<br>Your browser will remember your accounts from here on.',
    'Add Human Browser to your AI app.<br>Then just describe what you need done.'
  ];
  let toastTimer, pollTimer, config=null, record=null, recordTimer;
  function notify(message){clearTimeout(toastTimer);$('toast').textContent=message;$('toast').classList.add('visible');toastTimer=setTimeout(()=>$('toast').classList.remove('visible'),3000);}
  function error(message){$('error').textContent=message;$('error').hidden=!message;}
  async function api(name,data){
    if(!token||!/^https?:$/.test(location.protocol))throw Error('Open setup using Start-Windows.bat or Start-Mac.command in the project folder.');
    const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),35000);
    try{
      const options={method:data===undefined?'GET':'POST',headers:{'X-Human-Browser-Token':token},signal:controller.signal};
      if(data!==undefined){options.headers['Content-Type']='application/json';options.body=JSON.stringify(data);}
      const response=await fetch('./api/'+name,options);
      const result=await response.json();
      if(!response.ok)throw Error(result.error||'Could not complete that action.');
      return result;
    }catch(e){if(e.name==='AbortError')throw Error('That took too long. Check Chrome and try again.');throw e;}
    finally{clearTimeout(timer);}
  }
  function samples(){
    if(!record)return null;
    const cadence=[];
    for(let i=1;i<record.downs.length;i++){
      const a=record.downs[i-1],b=record.downs[i],gap=b.t-a.t;
      if(a.barrier===b.barrier&&gap>=20&&gap<=2000&&b.hold>=20&&b.hold<=500)cadence.push([Math.round(gap*10)/10,Math.round(b.hold*10)/10]);
    }
    let remaining=5000;
    const gestures=record.gestures.concat(record.wheel.length?[record.wheel]:[]).slice(-60).map(group=>{const part=group.slice(0,remaining);remaining-=part.length;return part;}).filter(group=>group.length);
    if(cadence.length<20||!gestures.length)return null;
    const result={typing:{cadence_ms:cadence.slice(-2000),rollover:true},scroll:{gesture_samples:gestures}};
    const bouts=record.bouts.slice(),current=record.bout;
    if(current.length>2)bouts.push(current);
    const speeds=bouts.map(points=>{
      const a=points[0],b=points[points.length-1],distance=Math.hypot(b.x-a.x,b.y-a.y),duration=b.t-a.t;
      return distance>=50&&duration>=40&&duration<=2500?(90+120*Math.log2(distance/24+1))/duration:null;
    }).filter(v=>v!==null).sort((a,b)=>a-b);
    if(speeds.length)result.mouse={speed:Math.round(Math.max(.35,Math.min(3,speeds[Math.floor(speeds.length/2)]))*1000)/1000};
    return result;
  }
  function countPairs(){
    if(!record)return 0;
    let count=0;
    for(let i=1;i<record.downs.length;i++){
      const a=record.downs[i-1],b=record.downs[i],gap=b.t-a.t;
      if(a.barrier===b.barrier&&gap>=20&&gap<=2000&&b.hold>=20&&b.hold<=500)count++;
    }
    return Math.min(count,2000);
  }
  function metrics(){
    $('typing-metric').textContent=`${countPairs()} / 20`;
    $('mouse-metric').textContent=record?String(record.moves):'0';
    $('wheel-metric').textContent=record?String(record.wheels):'0';
    renderControls();
  }
  function renderControls(){
    document.querySelectorAll('.step').forEach(button=>{const n=Number(button.dataset.step);button.disabled=state.busy||state.closed||n>state.maxStep;button.classList.toggle('active',!state.finished&&n===state.step);button.classList.toggle('done',state.finished||n<state.step);if(!state.finished&&n===state.step)button.setAttribute('aria-current','step');else button.removeAttribute('aria-current');});
    $('next').disabled=state.busy||state.closed||(state.step===1&&!state.saved&&(state.recording||!samples()));
    $('next').querySelector('span').textContent=state.finished?'Close setup':state.busy?'Please wait…':state.step===0?(state.diagnosed?'Continue':'Run checks'):state.step===1?(state.saved?'Continue':'Save my pace'):state.step===3?'Finish setup':'Continue';
    $('back').hidden=state.step===0||state.finished;$('skip').hidden=state.step!==1||state.finished;
    $('back').disabled=state.busy||state.closed;$('skip').disabled=state.busy||state.closed;$('record-button').disabled=state.busy||state.closed;
    for(const id of ['open-browser','copy-config','download-config','set-chrome'])$(id).disabled=state.busy||state.closed;
    $('hint').textContent=state.closed?'You can close this tab.':state.finished?'MCP runs independently of this setup window.':[
      state.diagnosed?'All set. You can continue.':'Usually takes a few seconds',
      state.saved?'Your pace is saved.':state.recording?'Type and scroll in the test area.':'Record 20 typing intervals and a little scrolling.',
      'Sign in only to the sites you need.',
      'Keep the project folder in this location.'
    ][state.step];
  }
  async function perform(action){
    if(state.busy||state.closed)return;
    state.busy=true;error('');renderControls();
    try{return await action();}catch(e){error(e.message||'Action failed.');document.querySelectorAll('.status.busy').forEach(node=>{node.className='status bad';node.lastElementChild.textContent='Try again';});}
    finally{state.busy=false;renderControls();}
  }
  async function showStep(step){
    if(state.recording)stopRecord();
    state.step=step;state.maxStep=Math.max(state.maxStep,step);state.finished=false;error('');
    panels.forEach((id,i)=>$(id).hidden=i!==step);$('success').hidden=true;
    $('heading').hidden=false;$('description').hidden=false;
    $('heading').innerHTML=titles[step];$('description').innerHTML=descriptions[step];
    $('eyebrow').textContent=`0${step+1} / ${['FIRST-TIME SETUP','YOUR PACE','YOUR ACCOUNTS','LAST STEP'][step]}`;
    renderControls();
    if(step===3)await perform(async()=>{config=await api('config');$('config').textContent=JSON.stringify(config,null,2);});
  }
  function applyChecks(result){
    for(const check of result.checks){
      const node=document.querySelector('[data-check='+check.id+'] .status');node.className='status '+(check.ok?'good':'bad');node.lastElementChild.textContent=check.ok?(check.id==='chrome'?'Found':check.id==='profile'?'Ready':'Available'):'Needs attention';
      document.querySelector('[data-check='+check.id+'] .check-copy small').textContent=check.detail;
    }
    state.diagnosed=result.ok;$('chrome-help').hidden=result.checks.find(x=>x.id==='chrome').ok;
    if(!result.ok)error(result.checks.filter(x=>!x.ok).map(x=>x.detail).join('. '));
  }
  async function diagnose(){
    await perform(async()=>{
      document.querySelectorAll('.status').forEach(node=>{node.className='status busy';node.lastElementChild.textContent='Checking';});
      applyChecks(await api('diagnose',{}));
    });
  }
  function startRecord(){
    state.recording=true;state.saved=false;error('');
    record={start:performance.now(),downs:[],held:new Map(),barrier:0,gestures:[],wheel:[],lastWheel:0,wheelSign:0,wheels:0,moves:0,bouts:[],bout:[],trail:[],lastMove:0};
    $('typing').value='';$('typing').disabled=false;$('trail').setAttribute('points','');
    $('record-state').classList.add('live');$('record-state').lastElementChild.textContent='Recording';$('record-button').textContent='Stop';
    recordTimer=setTimeout(stopRecord,120000);metrics();$('typing').focus();
  }
  function stopRecord(){
    if(!state.recording)return;
    state.recording=false;clearTimeout(recordTimer);$('typing').disabled=true;
    $('record-state').classList.remove('live');$('record-state').lastElementChild.textContent=samples()?'Ready to save':'A little more typing or scrolling is needed';$('record-button').textContent='Record again';metrics();
  }
  $('typing').addEventListener('keydown',e=>{
    if(!state.recording||e.repeat)return;
    if(e.key.length===1&&!e.ctrlKey&&!e.metaKey){const point={t:performance.now()-record.start,hold:null,barrier:record.barrier};record.downs.push(point);record.held.set(e.code,point);}else record.barrier++;
    if(record.downs.length>4000)stopRecord();
  });
  $('typing').addEventListener('keyup',e=>{if(!state.recording)return;const point=record.held.get(e.code);if(point){point.hold=performance.now()-record.start-point.t;record.held.delete(e.code);}metrics();});
  $('pointer-pad').addEventListener('pointermove',e=>{
    if(!state.recording||performance.now()-record.lastMove<12)return;
    const t=performance.now()-record.start;record.lastMove=performance.now();record.moves++;
    const rect=$('pointer-pad').getBoundingClientRect(),point={x:e.clientX-rect.left,y:e.clientY-rect.top,t};
    if(record.bout.length&&t-record.bout[record.bout.length-1].t>150){record.bouts.push(record.bout);record.bout=[];}
    record.bout.push(point);record.trail.push(`${(point.x*400/rect.width).toFixed(1)},${(point.y*180/rect.height).toFixed(1)}`);
    if(record.trail.length>100)record.trail.shift();$('trail').setAttribute('points',record.trail.join(' '));metrics();
  });
  $('pointer-pad').addEventListener('wheel',e=>{
    if(!state.recording||e.deltaY===0)return;e.preventDefault();
    const t=performance.now()-record.start,gap=record.lastWheel?t-record.lastWheel:8.3,sign=Math.sign(e.deltaY);
    if(record.wheel.length&&(gap>100||sign!==record.wheelSign)){record.gestures.push(record.wheel);record.wheel=[];}
    record.wheel.push([Math.round(Math.max(.01,Math.min(2000,Math.abs(e.deltaY)*(e.deltaMode===1?16:e.deltaMode===2?180:1)))*100)/100,Math.round(Math.max(1,Math.min(300,record.wheel.length?gap:8.3))*100)/100]);
    if(record.wheel.length>=500){record.gestures.push(record.wheel);record.wheel=[];}
    if(record.gestures.length>60)record.gestures.shift();record.lastWheel=t;record.wheelSign=sign;record.wheels++;metrics();
  },{passive:false});
  $('target').addEventListener('click',()=>{if(!state.recording)return;if(record.bout.length){record.bouts.push(record.bout);record.bout=[];}notify('Got it. Keep recording.');});
  document.addEventListener('keydown',e=>{if(e.key==='Escape')stopRecord();});
  document.addEventListener('visibilitychange',()=>{if(document.hidden)stopRecord();});
  $('record-button').addEventListener('click',()=>state.recording?stopRecord():startRecord());
  $('back').addEventListener('click',()=>showStep(Math.max(0,state.step-1)));$('skip').addEventListener('click',()=>showStep(2));
  document.querySelectorAll('.step').forEach(button=>button.addEventListener('click',()=>showStep(Number(button.dataset.step))));
  $('brand-home').addEventListener('click',e=>{e.preventDefault();if(!state.busy&&!state.closed)showStep(0);});
  $('set-chrome').addEventListener('click',()=>perform(async()=>applyChecks(await api('chrome',{path:$('chrome-path').value.trim()}))));
  $('open-browser').addEventListener('click',()=>perform(async()=>{await api('open-browser',{});$('account-title').textContent='Your browser is open';$('account-detail').textContent='Sign in to the sites you need in the Chrome window that just opened. Then continue setup.';notify('Opened your separate Chrome profile.');}));
  $('next').addEventListener('click',async()=>{
    if(state.finished){await close();return;}
    if(state.step===0){if(!state.diagnosed)await diagnose();else await showStep(1);}
    else if(state.step===1){if(state.saved)await showStep(2);else await perform(async()=>{const profile=samples();if(!profile)throw Error('Record a little more typing and scrolling.');await api('calibration',profile);state.saved=true;notify('Only numerical settings were saved. Restart MCP if it is already connected.');});}
    else if(state.step===2)await showStep(3);
    else {state.finished=true;panels.forEach(id=>$(id).hidden=true);$('success').hidden=false;$('heading').hidden=true;$('description').hidden=true;$('eyebrow').textContent='SETUP COMPLETE';renderControls();}
  });
  async function getConfig(){if(!config)config=await api('config');return JSON.stringify(config,null,2);}
  $('copy-config').addEventListener('click',()=>perform(async()=>{
    const text=await getConfig();
    if(navigator.clipboard&&window.isSecureContext)await navigator.clipboard.writeText(text);
    else {const area=document.createElement('textarea');area.value=text;area.style.position='fixed';area.style.left='-10000px';document.body.append(area);area.select();const ok=document.execCommand('copy');area.remove();if(!ok)throw Error('Copying is unavailable. Save the JSON or select the settings manually.');}
    notify('Settings copied. Add them to your AI app.');
  }));
  $('download-config').addEventListener('click',()=>perform(async()=>{const text=await getConfig(),url=URL.createObjectURL(new Blob([text],{type:'application/json'})),link=document.createElement('a');link.href=url;link.download='human-browser-mcp.json';document.body.append(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);notify('Settings file saved.');}));
  async function close(){
    if(state.busy||state.closed)return;
    stopRecord();await perform(async()=>{await api('shutdown',{});state.closed=true;clearInterval(pollTimer);$('hint').textContent='You can close this tab.';$('quit').disabled=true;notify('Setup is closed. Your Chrome and MCP run independently.');});
  }
  $('quit').addEventListener('click',close);
  (async()=>{try{const info=await api('status');state.saved=info.calibrated;renderControls();pollTimer=setInterval(()=>{if(!state.closed)api('status').catch(()=>{clearInterval(pollTimer);error('Setup is unavailable. Open it again using the project launcher.');});},8000);}catch(e){error(e.message);}})();
  renderControls();
})();
