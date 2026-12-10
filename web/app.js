'use strict';
const TEXT = Object.freeze({
  disconnected:'Disconnected',unavailable:'Unavailable',fresh:'Fresh',stale:'STALE VIDEO',
  keyboard:'Release keyboard control',acquireKeyboard:'Acquire keyboard control',
  live:'Return to live view',replay:'READ-ONLY REPLAY',noTask:'No active task',
  noVideo:'Waiting for onboard video',lab:'SYNTHETIC LAB · NOT GAZEBO',
  confirmation:'This authorizes motion in the selected environment. Verify the vehicle and free space before continuing.',
});
const clockFormatter=new Intl.DateTimeFormat('en-GB',{timeZone:'Asia/Jerusalem',hour:'2-digit',minute:'2-digit',second:'2-digit',hour12:false});
const $ = id => document.getElementById(id);
let state=null,profiles=[],waypoints=[],lease=null,sequence=0,keys=new Set(),sending=false;
let replay=null,replayRows=[],recording=false,roi=null,drag=null,activeTab='route',eventCursor=0;
let videoSource=null,pollBusy=false,previewFailed=false;
let previewActive=false,previewPending=false,previewURL=null,previewIdentity=null,lastPreviewAt=0,previewCamera=null,previewMetadata={};
const previewTimes=[];
$('video').onerror=()=>{previewFailed=true;$('video').hidden=true;$('video-empty').hidden=false;};

async function refreshPreview(){
  if(previewPending||replay||document.hidden||!previewActive)return;
  previewPending=true;const abort=new AbortController(),timer=setTimeout(()=>abort.abort(),1000);let nextURL=null;
  try{
    const response=await fetch('/api/frame.jpg',{cache:'no-store',signal:abort.signal});
    if(!response.ok)throw Error('Onboard frame unavailable');
    const metadata=JSON.parse(response.headers.get('X-Camera-Frame')||'{}');
    const identity=metadata.frame_id!==undefined?`${metadata.source_epoch}/${metadata.source_generation}/${metadata.frame_id}`:null;
    if(identity!==null&&identity===previewIdentity){await response.body.cancel();return;}
    const blob=await response.blob();nextURL=URL.createObjectURL(blob);
    const decoded=new Image();decoded.src=nextURL;await decoded.decode();
    if(replay){URL.revokeObjectURL(nextURL);nextURL=null;return;}
    const old=previewURL;previewURL=nextURL;nextURL=null;$('video').src=previewURL;
    if(old)URL.revokeObjectURL(old);
    previewIdentity=identity;previewMetadata=metadata;previewCamera=metadata.camera_id||null;lastPreviewAt=Date.now();previewFailed=false;
    previewTimes.push(lastPreviewAt);while(previewTimes.length>60)previewTimes.shift();
    $('video').dataset.displayedCount=String(Number($('video').dataset.displayedCount||0)+1);
    $('video').dataset.displayedTimeMs=String(lastPreviewAt);
    $('video').hidden=false;$('video-empty').hidden=true;
  }catch(error){previewFailed=true;if(Date.now()-lastPreviewAt>500){$('video').hidden=true;$('video-empty').hidden=false;}}
  finally{if(nextURL)URL.revokeObjectURL(nextURL);clearTimeout(timer);previewPending=false;}
}
setInterval(refreshPreview,60);

const owner=crypto.randomUUID();
const headers={'Content-Type':'application/json','X-Camera-Client':'1','X-DroneControl-Client':'1'};
function notice(message,error=false){
  $('notice').textContent=message;$('toast').textContent=message;$('toast').className=error?'error':'';$('toast').hidden=false;
  clearTimeout(notice.timer);notice.timer=setTimeout(()=>$('toast').hidden=true,7000);
}
async function api(path,body,method){
  if(replay && (body!==undefined || method && method!=='GET')) throw Error('Replay is read-only. Return to live view before changing state.');
  const response=await fetch(path,{method:method || (body===undefined?'GET':'POST'),headers,body:body===undefined?undefined:JSON.stringify(body)});
  const value=await response.json();if(!response.ok)throw Error(value.error || `HTTP ${response.status}`);return value;
}
function action(fn){return async()=>{try{await fn();}catch(error){notice(error.message,true);}};}
async function confirmAction(title,message=TEXT.confirmation){
  keys.clear();$('confirm-title').textContent=title;$('confirm-message').textContent=message;
  const dialog=$('confirm-dialog');dialog.returnValue='cancel';dialog.showModal();
  return new Promise(resolve=>dialog.addEventListener('close',()=>resolve(dialog.returnValue==='accept'),{once:true}));
}
function download(name,value){
  const url=URL.createObjectURL(new Blob([typeof value==='string'?value:JSON.stringify(value,null,2)],{type:'application/json'}));
  const a=document.createElement('a');a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
}
function numberInput(id){const value=Number($(id).value);if(!Number.isFinite(value))throw Error('Enter a finite number');return value;}
async function command(name){
  if(['arm','guided','takeoff'].includes(name) && !await confirmAction(`${name==='takeoff'?'Take off to '+numberInput('takeoff-altitude')+' m':name==='arm'?'Arm motors':'Switch to GUIDED'} · ${state?.profile.environment || 'UNKNOWN'}`))return;
  const result=await api('/api/v1/drone/commands',{action:name,request_id:crypto.randomUUID(),confirmed:true,...(name==='takeoff'?{altitude_m:numberInput('takeoff-altitude')}:{})});
  if(['hold','land','rtl'].includes(name)){lease=null;keys.clear();}
  notice(`${name.toUpperCase()}: ${result.state} · ${result.command_id.slice(0,8)}`);
}
document.querySelectorAll('[data-action]').forEach(button=>button.onclick=action(()=>command(button.dataset.action)));
$('global-hold').onclick=action(()=>command('hold'));
$('connect').onclick=action(async()=>{
  const id=$('profile').value,profile=profiles.find(p=>p.id===id);
  if(profile?.environment==='HW'&&!await confirmAction('Connect to HARDWARE','This opens the explicitly selected real flight controller. SIM defaults are never applied.'))return;
  const result=await api('/api/v1/drone/connect',{profile_id:id,confirmed:true});notice(result.state);
});
$('disconnect').onclick=action(async()=>{await releaseKeyboard();await api('/api/v1/drone/disconnect',{});notice('Disconnected; previous authority revoked');});
async function loadProfiles(){const value=await api('/api/v1/drone/profiles');profiles=value.profiles;const selected=$('profile').value;$('profile').replaceChildren();profiles.forEach(profile=>{const o=document.createElement('option');o.value=profile.id;o.textContent=`${profile.environment} · ${profile.name}`;$('profile').append(o);});$('profile').value=profiles.some(p=>p.id===selected)?selected:state?.profile.id || profiles[0]?.id;}
$('edit-profile').onclick=action(async()=>{const profile=profiles.find(p=>p.id===$('profile').value);$('profile-json').value=JSON.stringify(profile,null,2);$('profile-dialog').showModal();});
$('profile-close').onclick=()=>$('profile-dialog').close();
$('profile-save').onclick=action(async()=>{await api('/api/v1/drone/profiles',JSON.parse($('profile-json').value));await loadProfiles();$('profile-dialog').close();notice('Profile saved');});
$('profile-delete').onclick=action(async()=>{const p=JSON.parse($('profile-json').value);await api('/api/v1/drone/profiles/'+encodeURIComponent(p.id),{},'DELETE');await loadProfiles();$('profile-dialog').close();});
$('export-profile').onclick=()=>download('dronecontrol-profile.json',profiles.find(p=>p.id===$('profile').value));
$('diagnostics').onclick=action(async()=>download('dronecontrol-diagnostics.json',await api('/api/v1/drone/diagnostics')));
async function releaseKeyboard(){
  keys.clear();const old=lease;lease=null;
  if(old){try{await api('/api/v1/drone/lease/release',{token:old.token,generation:old.generation,sequence:++sequence});}catch(error){notice(error.message,true);}}
  $('keyboard-toggle').textContent=TEXT.acquireKeyboard;
}
$('keyboard-toggle').onclick=action(async()=>{
  if(lease){await releaseKeyboard();return;}
  if(!await confirmAction('Acquire keyboard flight control','WASD is the left stick; arrow keys are the right stick. Hold SPACE to move in body FRD. Releasing SPACE or losing focus sends zero intention. Server TTL is 300 ms.'))return;
  lease=await api('/api/v1/drone/lease/acquire',{owner,source:'KEYBOARD',confirmed:true});sequence=0;keys.clear();$('keyboard-toggle').textContent=TEXT.keyboard;
});
function editable(target){return target && ['INPUT','TEXTAREA','SELECT'].includes(target.tagName) || document.querySelector('dialog[open]');}
addEventListener('keydown',event=>{if(!lease || editable(event.target))return;if(DroneControls.supportedKeys.has(event.code)){event.preventDefault();keys.add(event.code);}});
addEventListener('keyup',event=>{keys.delete(event.code);});
addEventListener('blur',()=>{keys.clear();if(lease)releaseKeyboard();});
document.addEventListener('visibilitychange',()=>{if(document.hidden){keys.clear();if(lease)releaseKeyboard();}});
addEventListener('pagehide',()=>{if(!lease)return;fetch('/api/v1/drone/lease/release',{method:'POST',headers,keepalive:true,body:JSON.stringify({token:lease.token,generation:lease.generation,sequence:++sequence})}).catch(()=>{});lease=null;});
setInterval(async()=>{
  const windowFocused=document.hasFocus(),documentHidden=document.hidden;
  $('keyboard-toggle').dataset.windowFocused=String(windowFocused);$('keyboard-toggle').dataset.documentHidden=String(documentHidden);
  if(lease&&(documentHidden||!windowFocused)){await releaseKeyboard();return;}
  const active=lease && keys.has('Space') && !editable(document.activeElement);$('deadman').classList.toggle('active',Boolean(active));
  if(!lease || sending || replay)return;sending=true;const old=lease;
  try{await api('/api/v1/drone/intentions',{token:old.token,generation:old.generation,sequence:++sequence,intention:DroneControls.intention(keys,$('keyboard-scheme').value,Boolean(active))});}catch(error){if(lease===old){lease=null;keys.clear();notice(error.message,true);}}finally{sending=false;}
},100);
function scalar(value,digits=1){return Number.isFinite(value)?value.toFixed(digits):'—';}
function instrument(id,value,unit='',digits=1){$(id).replaceChildren(document.createTextNode(scalar(value,digits)));if(unit){const small=document.createElement('small');small.textContent=' '+unit;$(id).append(small);}}
function light(id,good){$(id).className=good?'ok':'bad';}
function render(value){
  $('altitude').dataset.renderCount=String(Number($('altitude').dataset.renderCount || 0)+1);$('altitude').dataset.renderTimeMs=String(Date.now());
  state=value;const t=value.telemetry,a=value.authority,p=value.profile,v=value.vision;
  $('environment').textContent=replay?TEXT.replay:p.environment==='SIM'?'SIMULATION':'HARDWARE';$('environment').className='badge '+(p.environment==='HW'?'hw':'sim');
  $('link-label').textContent=t.connected?`Connected · ${scalar(t.heartbeat_age_ms,0)} ms`:TEXT.disconnected;light('link-light',t.connected);
  $('companion-label').textContent=`${scalar(value.companion.loop_hz,0)} Hz${value.companion.error?' · ERROR':''}`;light('companion-light',!value.companion.error);
  $('authority').textContent=`${a.source}${a.source!=='NONE'?' · '+a.expires_in_ms+' ms':''}`;$('mode').textContent=t.mode;$('armed').textContent=t.armed?'ARMED':t.landed===true?'LANDED / DISARMED':'DISARMED';
  $('nav-health').textContent=t.gps_fix>=3&&t.ekf_ok?'NAV READY':'NOT READY';$('endpoint').textContent=`${p.endpoint} · target ${p.vehicle_sysid}/${p.vehicle_compid}`;
  $('keyboard-toggle').textContent=lease?TEXT.keyboard:TEXT.acquireKeyboard;
  if(lease&&(a.generation!==lease.generation||a.owner!==owner)){lease=null;keys.clear();}
  instrument('altitude',t.altitude_relative_m,'m');instrument('speed',t.velocity_ned?Math.hypot(...t.velocity_ned.slice(0,2)):null,'m/s');instrument('heading',t.heading_rad===null?null:t.heading_rad*180/Math.PI,'°',0);instrument('battery',t.battery_percent,'%',0);instrument('gps',t.gps_fix,'',0);$('battery-label').textContent=`BATTERY · ${scalar(t.voltage_v,1)} V`;
  $('task-state').textContent=value.task?.state || 'IDLE';$('task-kind').textContent=value.task?.kind?.replaceAll('_',' ').toUpperCase() || TEXT.noTask;$('task-reason').textContent=value.task?.reason || a.reason;
  $('mission-state').textContent=value.mission?`${value.mission.state.toUpperCase()} · ${value.mission.reason}`:'No verified mission. Upload while disarmed.';
  $('tracking-state').textContent=v.observation?.estimate?`${v.observation.estimate.method} · ${scalar(v.observation.estimate.distance_m)} m · ±${scalar(v.observation.estimate.uncertainty_m)} m · ${scalar(v.age_ms,0)} ms`:v.error || 'No metric target pose';
  document.querySelectorAll('[data-flight]').forEach(button=>button.disabled=Boolean(replay));
  $('notice').textContent=replay?TEXT.replay+' · recorded commands are never sent':`${p.environment} · ${a.reason}${value.companion.journal_error?' · '+value.companion.journal_error:''}`;
  drawMap();drawOverlay();
}
function sizeCanvas(canvas){const rect=canvas.getBoundingClientRect(),dpr=devicePixelRatio||1;const width=Math.round(rect.width*dpr),height=Math.round(rect.height*dpr);if(canvas.width!==width||canvas.height!==height){canvas.width=width;canvas.height=height;}const ctx=canvas.getContext('2d');ctx.setTransform(dpr,0,0,dpr,0,0);return {ctx,width:rect.width,height:rect.height};}
function mapGeometry(){const rect=$('map').getBoundingClientRect();const radius=state?.profile.limits.radius_m || 100;return {width:rect.width,height:rect.height,radius,scale:Math.min(rect.width,rect.height)/2.3/radius};}
function drawMap(){
  const canvas=$('map'),{ctx,width,height}=sizeCanvas(canvas),{radius,scale}=mapGeometry();ctx.clearRect(0,0,width,height);ctx.fillStyle='#101820';ctx.fillRect(0,0,width,height);
  const xy=(east,north)=>[width/2+east*scale,height/2-north*scale];ctx.strokeStyle='#24313c';ctx.lineWidth=1;
  for(let step=-radius;step<=radius;step+=radius/5){ctx.beginPath();ctx.moveTo(...xy(step,-radius));ctx.lineTo(...xy(step,radius));ctx.stroke();ctx.beginPath();ctx.moveTo(...xy(-radius,step));ctx.lineTo(...xy(radius,step));ctx.stroke();}
  ctx.strokeStyle='#536746';ctx.setLineDash([4,5]);ctx.beginPath();ctx.arc(width/2,height/2,radius*scale,0,Math.PI*2);ctx.stroke();ctx.setLineDash([]);
  ctx.fillStyle='#7cbebd';ctx.font='13px system-ui';ctx.fillText('◆',width/2-5,height/2+4);ctx.font='9px ui-monospace, monospace';ctx.fillText('HOME',width/2+10,height/2+3);ctx.fillStyle='#8192a3';ctx.fillText('N ↑',width-35,20);ctx.fillText('E →',width-35,height-12);
  const trail=state?.trail || [];if(trail.length){ctx.strokeStyle='#a7c77a';ctx.lineWidth=1.5;ctx.beginPath();trail.forEach((p,i)=>i?ctx.lineTo(...xy(p[0],p[1])):ctx.moveTo(...xy(p[0],p[1])));ctx.stroke();}
  if(waypoints.length){ctx.strokeStyle='#d6a46c';ctx.setLineDash([4,4]);ctx.beginPath();ctx.moveTo(width/2,height/2);waypoints.forEach(p=>ctx.lineTo(...xy(p.east_m,p.north_m)));ctx.stroke();ctx.setLineDash([]);waypoints.forEach((p,i)=>{const [x,y]=xy(p.east_m,p.north_m);ctx.fillStyle='#dcb47b';ctx.beginPath();ctx.arc(x,y,8,0,Math.PI*2);ctx.fill();ctx.fillStyle='#171e26';ctx.textAlign='center';ctx.fillText(String(i+1),x,y+3);ctx.textAlign='left';});}
  const local=state?.telemetry.local_ned;if(local){const [x,y]=xy(local[1],local[0]),heading=state.telemetry.heading_rad || 0;ctx.save();ctx.translate(x,y);ctx.rotate(heading);ctx.fillStyle='#d2ee9c';ctx.strokeStyle='#0c1016';ctx.lineWidth=2;ctx.beginPath();ctx.moveTo(0,-11);ctx.lineTo(7,8);ctx.lineTo(0,4);ctx.lineTo(-7,8);ctx.closePath();ctx.fill();ctx.stroke();ctx.restore();}
  $('map-scale').textContent=radius+' m radius';
}
$('map').onclick=event=>{if(replay)return;const r=$('map').getBoundingClientRect(),g=mapGeometry(),east=(event.clientX-r.left-g.width/2)/g.scale,north=-(event.clientY-r.top-g.height/2)/g.scale;if(Math.hypot(east,north)>g.radius){notice('Waypoint is outside the configured boundary',true);return;}waypoints.push({east_m:Math.round(east*10)/10,north_m:Math.round(north*10)/10,altitude_m:numberInput('mission-altitude')});renderWaypoints();};
function renderWaypoints(){const list=$('waypoints');list.replaceChildren();if(!waypoints.length){const item=document.createElement('li');item.textContent='Click the map to create a route.';list.append(item);}waypoints.forEach((p,i)=>{const item=document.createElement('li');item.textContent=`${i+1} · E ${p.east_m} / N ${p.north_m} / ↑ ${p.altitude_m}`;list.append(item);});drawMap();}
$('clear-waypoints').onclick=()=>{waypoints=[];renderWaypoints();};
$('upload-mission').onclick=action(async()=>{await api('/api/v1/tasks/mission/upload',{points:waypoints});notice('Mission upload started; awaiting autopilot readback verification');});
$('export-mission').onclick=()=>download('dronecontrol-mission.json',{version:1,frame:'WORLD_ENU',altitude_reference:'relative_home',points:waypoints});
$('import-mission').onclick=()=>{const input=document.createElement('input');input.type='file';input.accept='.json';input.onchange=action(async()=>{const value=JSON.parse(await input.files[0].text());if(value.version!==1||value.frame!=='WORLD_ENU'||value.altitude_reference!=='relative_home'||!Array.isArray(value.points)||value.points.length>50)throw Error('Expected a version 1 WORLD_ENU mission with relative_home altitude');waypoints=value.points;renderWaypoints();});input.click();};
async function startTask(kind,extra={}){if(!await confirmAction(`Start ${kind.replaceAll('_',' ')} · ${state?.profile.environment || 'UNKNOWN'}`))return;const result=await api('/api/v1/tasks/start',{kind,request_id:crypto.randomUUID(),confirmed:true,...extra});notice(`${result.kind}: ${result.state}`);}
$('start-mission').onclick=action(()=>startTask('mission'));
$('start-follow').onclick=action(()=>startTask('follow',{distance_m:numberInput('follow-distance'),marker_id:state?.vision.follow_config?.marker_id??7,marker_size_m:state?.vision.follow_config?.marker_size_m??1}));
$('commission-precision').onclick=action(async()=>{if(!await confirmAction('Verify SIM precision landing','Read back the reviewed PLND and loss policy parameters from the selected, disarmed SIM autopilot.'))return;const r=await api('/api/v1/tasks/landing/commission',{confirmed:true});notice(r.reason);});
$('start-precision').onclick=action(()=>startTask('precision_land'));
for(const name of ['pause','cancel','resume']){$('task-'+name).onclick=action(async()=>{if(!state?.task)throw Error('No current task');if(name==='resume'&&!await confirmAction('Resume task'))return;await api('/api/v1/tasks/'+name,{task_id:state.task.task_id,...(name==='resume'?{confirmed:true}:{})});});}
document.querySelectorAll('[data-tab]').forEach(button=>button.onclick=()=>{activeTab=button.dataset.tab;document.querySelectorAll('[data-tab]').forEach(b=>b.classList.toggle('selected',b===button));for(const tab of ['route','follow','landing'])$(tab+'-tab').hidden=tab!==activeTab;});
function normalized(event){const r=$('overlay').getBoundingClientRect();return {x:Math.max(0,Math.min(1,(event.clientX-r.left)/r.width)),y:Math.max(0,Math.min(1,(event.clientY-r.top)/r.height))};}
$('overlay').onpointerdown=event=>{if(replay)return;drag=normalized(event);roi=null;$('overlay').setPointerCapture(event.pointerId);};
$('overlay').onpointermove=event=>{if(!drag)return;const p=normalized(event);roi={x:Math.min(drag.x,p.x),y:Math.min(drag.y,p.y),w:Math.abs(p.x-drag.x),h:Math.abs(p.y-drag.y)};drawOverlay();};
$('overlay').onpointerup=action(async()=>{if(!drag)return;drag=null;if(!roi||roi.w<.02||roi.h<.03){roi=null;drawOverlay();return;}await api('/api/v1/tasks/track',{roi});notice('ROI tracking selected. Follow authority remains separate.');});
$('clear-track').onclick=action(async()=>{roi=null;await api('/api/v1/tasks/track',{roi:null});drawOverlay();});
function drawOverlay(){const {ctx,width,height}=sizeCanvas($('overlay'));ctx.clearRect(0,0,width,height);if(roi){ctx.strokeStyle='#d2ee9c';ctx.lineWidth=1.5;ctx.setLineDash([6,4]);ctx.strokeRect(roi.x*width,roi.y*height,roi.w*width,roi.h*height);ctx.setLineDash([]);}for(const box of state?.vision.analysis?.boxes || []){if(box.kind!=='track')continue;ctx.strokeStyle='#7cbebd';ctx.strokeRect(box.x*width,box.y*height,box.w*width,box.h*height);ctx.fillStyle='#7cbebd';ctx.font='10px ui-monospace, monospace';ctx.fillText(`ROI match ${scalar(box.confidence,2)}`,box.x*width,Math.max(14,box.y*height-5));}}
for(const camera of ['front','down'])$('camera-'+camera).onclick=action(async()=>{await api('/api/v1/sim/camera',{camera_id:camera});roi=null;notice('Active camera: '+camera);});
$('snapshot').onclick=action(async()=>{const r=await api('/api/action/snapshot',{});notice('Saved '+r.name);});
$('record').onclick=action(async()=>{const r=await api('/api/action/'+(recording?'record_stop':'record_start'),{});recording=!recording;$('record').textContent=recording?'■ Stop recording':'● Record';notice(r.name);});
$('sim-start').onclick=action(async()=>{await api('/api/v1/sim/start',{world:$('world').value,seed:7,headless:true});notice('Starting rendered simulation; inspect simulator health for readiness');});
for(const name of ['stop','pause','resume','reset'])$('sim-'+name).onclick=action(async()=>{await api('/api/v1/sim/'+name,{});notice('Simulation '+name+' requested. Tasks never resume automatically.');});
function appendEvent(event){if(event.type==='telemetry')return;const row=document.createElement('div');row.className='event'+(['error'].includes(event.type)?' error':'');const stamp=document.createElement('time');stamp.textContent=event.wall_time?clockFormatter.format(new Date(event.wall_time)):'—';const message=document.createElement('p');message.textContent=event.message || (event.command?`${event.command.action}: ${event.command.state} · ${event.command.reason}`:event.task?`${event.task.kind}: ${event.task.state} · ${event.task.reason}`:event.reason || event.type);row.append(stamp,message);$('events').prepend(row);while($('events').children.length>80)$('events').lastChild.remove();}
async function poll(){if(pollBusy||replay)return;pollBusy=true;try{const value=await api('/api/v1/drone/state');render(value);$('landing-readiness').textContent=(value.landing_commission?.state || 'unverified').toUpperCase()+' · '+(value.landing_commission?.reason || 'Explicit SIM commissioning required');}catch(error){light('companion-light',false);$('companion-label').textContent=TEXT.unavailable;keys.clear();lease=null;$('notice').textContent=error.message;}finally{pollBusy=false;}}
async function slowPoll(){if(replay)return;try{
  const [camera,health,sim]=await Promise.all([api('/api/status'),api('/api/v1/drone/health'),api('/api/v1/sim/status')]);
  window.CameraControls?.update(camera,Boolean(replay));
  const age=camera.source?.kind==='gazebo'?health.gazebo_camera.frame_age_ms:camera.frame_age_ms;
  const sourceFresh=age!==null&&age<=500&&camera.status==='running';previewActive=sourceFresh;const fresh=sourceFresh&&Date.now()-lastPreviewAt<=500;$('video-label').textContent=fresh?`${camera.source.kind} · ${scalar(age,0)} ms`:age!==null?'Stale':'Unavailable';light('video-light',fresh);
  $('video-badge').textContent=camera.source?.kind==='simulator'?TEXT.lab:fresh?'● LIVE · '+camera.source.kind.toUpperCase():age===null?'NO SIGNAL':TEXT.stale;$('video-badge').className='video-badge'+(fresh?'':' stale');
  $('camera-name').textContent='/ '+(previewCamera || health.gazebo_camera.camera_id || camera.source?.kind || 'unknown').toUpperCase();$('frame-info').textContent=`Frame ${previewMetadata.frame_id || '—'} · preview age ${lastPreviewAt?Date.now()-lastPreviewAt:'—'} ms`;
  const displayedFPS=previewTimes.length>1?(previewTimes.length-1)*1000/(previewTimes.at(-1)-previewTimes[0]):0;$('camera-rates').textContent=`Source ${scalar(camera.capture_fps)} / preview ${scalar(fresh?displayedFPS:0)} FPS`;
  if(!sourceFresh)previewCamera=null;
  $('video').hidden=!fresh;$('video-empty').hidden=fresh;$('video-empty-title').textContent=age!==null?'Video is stale':TEXT.noVideo;
  $('video-empty-message').textContent=health.gazebo_camera.error ? 'Gazebo camera transport is unavailable. Complete simulation setup and start a prepared world.' : 'No fresh onboard frame. Follow is inhibited until a new observation is validated.';
  $('sim-seed').textContent=`SEED ${sim.scenario?.seed ?? 7}`;
  $('sim-state').textContent=sim.running?`${sim.scenario.world.toUpperCase()} · ${sim.scenario.sitl_only?'SITL ONLY / NO RENDERED CAMERA':'Gazebo + SITL'} · seed ${sim.scenario.seed} · RTF ${scalar(sim.real_time_factor,2)}`:'Rendered simulation not running';
  $('recorder-error').hidden=!camera.recording_error;$('recorder-error').textContent=camera.recording_error?`Recording stopped: ${camera.recording_error}`:'';
  recording=Boolean(camera.recording);$('record').textContent=recording?'■ Stop recording':'● Record';
}catch(error){window.CameraControls?.unavailable();$('video').hidden=true;$('video-label').textContent=TEXT.unavailable;}}
function startEvents(){const stream=new EventSource('/api/v1/drone/events?after='+eventCursor);for(const name of ['command','task','authority','link','autopilot','error','mission','startup','mission_item_reached'])stream.addEventListener(name,event=>{if(replay)return;const value=JSON.parse(event.data);eventCursor=Math.max(eventCursor,value.sequence||0);appendEvent(value);});stream.addEventListener('snapshot',event=>{if(!replay)render(JSON.parse(event.data));});stream.onerror=()=>{};}
async function refreshSessions(){try{const response=await api('/api/v1/drone/sessions');$('sessions').replaceChildren(new Option('Select a recorded flight session',''));response.sessions.forEach(s=>$('sessions').append(new Option(s.id.slice(0,12)+' · '+Math.round(s.bytes/1024)+' KB',s.id)));}catch(error){}}
$('load-replay').onclick=action(async()=>{
  if(lease || state?.authority.source!=='NONE')throw Error('Release active control before opening replay');const id=$('sessions').value;if(!id)throw Error('Select a session');
  const response=await fetch('/api/v1/drone/sessions/'+encodeURIComponent(id));if(!response.ok)throw Error('Replay could not be loaded');const text=await response.text();replayRows=text.split('\n').filter(Boolean).map(line=>JSON.parse(line)).filter(row=>row.type==='telemetry');if(!replayRows.length)throw Error('No telemetry in this session');
  replay=structuredClone(state);window.CameraControls?.update(null,true);$('replay-controls').hidden=false;$('replay-position').max=replayRows.length-1;$('replay-position').value=0;$('video').hidden=true;showReplay();
});
function showReplay(){const row=replayRows[Number($('replay-position').value)];render({...replay,telemetry:row.telemetry,authority:row.authority,trail:[]});}
$('replay-position').oninput=showReplay;$('exit-replay').onclick=()=>{replay=null;$('replay-controls').hidden=true;poll();};
addEventListener('resize',()=>{drawMap();drawOverlay();});
setInterval(()=>{$('clock').textContent=clockFormatter.format(new Date())+' · Jerusalem';},1000);
poll();loadProfiles().catch(error=>notice(error.message,true));startEvents();slowPoll();refreshSessions();setInterval(poll,180);setInterval(slowPoll,1000);setInterval(refreshSessions,30000);

let rcTimer=null;
$('rc-takeover').onclick=action(async()=>{
  if(!await confirmAction('Virtual RC takeover · SIM','Send neutral sticks and a LOITER mode switch to the isolated SITL receiver. The FC must confirm the mode; task setpoints then stop.'))return;
  const values={roll:1500,pitch:1500,throttle:1500,yaw:1500,mode_pwm:1500,enabled:true};
  await api('/api/v1/sim/rc',values);
  clearInterval(rcTimer);rcTimer=setInterval(()=>api('/api/v1/sim/rc',values).catch(error=>{clearInterval(rcTimer);notice(error.message,true);}),100);
});
$('rc-release').onclick=action(async()=>{clearInterval(rcTimer);await api('/api/v1/sim/rc',{roll:1500,pitch:1500,throttle:1500,yaw:1500,mode_pwm:1500,enabled:false});notice('RC override released; FC mode is not automatically restored');});
addEventListener('blur',()=>{clearInterval(rcTimer);});

$('keyboard-scheme').onchange=action(async()=>{
  await releaseKeyboard();
  const labels=$('keyboard-scheme').value==='two-stick'
    ? ['Up','Down','Left','Right','Forward','Back','Yaw left','Yaw right']
    : ['Up','Down','Yaw left','Yaw right','Forward','Back','Left','Right'];
  ['w','s','a','d','up','down','left','right'].forEach((key,index)=>$(key+'-label').textContent=labels[index]);
  notice('Control layout changed. Reacquire keyboard control explicitly.');
});
document.addEventListener('visibilitychange',()=>{if(document.hidden)clearInterval(rcTimer);});
