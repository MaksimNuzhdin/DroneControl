"""Build the public OpenAPI surface from explicit, documented operations."""
import json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
number={'type':'number'}
profile=json.loads((ROOT/'configs/sim.json').read_text())
schemas={
 'Error':{'type':'object','required':['error'],'properties':{'error':{'type':'string'}}},
 'Intention':{'type':'object','additionalProperties':False,'required':['frame','forward','right','down','yaw_rate','deadman'],'properties':{
   'frame':{'const':'BODY_FRD'},**{k:{'type':'number','minimum':-1,'maximum':1} for k in ('forward','right','down','yaw_rate')},'deadman':{'type':'boolean'}}},
 'LeaseEnvelope':{'type':'object','required':['token','generation','sequence'],'properties':{'token':{'type':'string'},'generation':{'type':'integer','minimum':1},'sequence':{'type':'integer','minimum':0}}},
 'Point':{'type':'object','additionalProperties':False,'required':['east_m','north_m','altitude_m'],'properties':{k:number for k in ('east_m','north_m','altitude_m')}},
 'Command':{'type':'object','additionalProperties':False,'required':['action','request_id'],'properties':{'action':{'enum':['guided','arm','takeoff','hold','land','rtl','disarm']},'request_id':{'type':'string','minLength':1,'maxLength':80},'confirmed':{'type':'boolean'},'altitude_m':number}},
 'TaskStart':{'type':'object','additionalProperties':False,'required':['kind','request_id','confirmed'],'properties':{'kind':{'enum':['takeoff_hold','goto','mission','land','return_land','follow','precision_land']},'request_id':{'type':'string'},'confirmed':{'const':True},**{k:number for k in ('altitude_m','east_m','north_m','distance_m','marker_size_m')},'marker_id':{'type':'integer','minimum':0,'maximum':49}}},
 'Profile':{'type':'object','additionalProperties':False,'required':[k for k in profile if k!='precision_landing'],'properties':{k:({'const':1} if k=='version' else {'enum':['SIM','HW']} if k=='environment' else {'type':'boolean'} if isinstance(v,bool) else {'type':'integer'} if isinstance(v,int) else {'type':'number'} if isinstance(v,float) else {'type':'object'} if isinstance(v,dict) else {'type':'string'}) for k,v in profile.items()},'example':profile},
}
schemas['Profile']['properties']['camera_endpoint']={'type':'string','format':'uri','description':'Plain private HTTP(S) endpoint without credentials, paths, query or fragment'}
profile_props=schemas['Profile']['properties']
profile_props['id']={'type':'string','pattern':'^[a-z0-9-]{1,64}$'}
profile_props['name']={'type':'string','minLength':1,'maxLength':80}
profile_props['endpoint']={'type':'string','description':'Explicit udpin/udpout/tcp IPv4 endpoint or HW-only /dev/ serial path. SIM network endpoints must be loopback; no broadcast or discovery.'}
for key in ('vehicle_sysid','vehicle_compid','source_sysid','source_compid'):
    profile_props[key]={'type':'integer','minimum':1,'maximum':255}
profile_props['baudrate']={'type':'integer','minimum':9600,'maximum':1500000}
profile_props['camera_source']={'enum':['gazebo','simulator','replay','pi']}
profile_props['camera_id']={'enum':['front','down']}
profile_props['origin']={'type':'object','additionalProperties':False,'required':['latitude','longitude','altitude_amsl_m'],'properties':{
    'latitude':{'type':'number','minimum':-85,'maximum':85},'longitude':{'type':'number','minimum':-180,'maximum':180},'altitude_amsl_m':{'type':'number','minimum':-500,'maximum':9000}}}
limit_max={'horizontal_mps':10,'vertical_mps':3,'yaw_radps':2,'acceleration_mps2':10,'radius_m':1000,'min_altitude_m':100,'max_altitude_m':120}
profile_props['limits']={'type':'object','additionalProperties':False,'required':list(limit_max),'description':'max_altitude_m must be >= min_altitude_m','properties':{k:{'type':'number','minimum':.1,'maximum':maximum} for k,maximum in limit_max.items()}}
for key,low,high in [('lease_ttl_s',.1,.5),('telemetry_timeout_s',.5,5),('frame_timeout_s',.1,.5)]:
    profile_props[key]={'type':'number','minimum':low,'maximum':high}
profile_props['camera']={'type':'object','additionalProperties':False,'required':['width','height','hfov_rad','calibrated','distortion','body_from_optical'],'properties':{
    'width':{'type':'integer','minimum':320,'maximum':1920},'height':{'type':'integer','minimum':240,'maximum':1080},'hfov_rad':{'type':'number','minimum':.3,'maximum':2.5},'calibrated':{'type':'boolean'},
    'distortion':{'type':'array','minItems':5,'maxItems':5,'items':{'type':'number','minimum':-10,'maximum':10}},
    'body_from_optical':{'type':'array','minItems':3,'maxItems':3,'description':'Right-handed orthonormal camera-optical to body-FRD rotation; checked at runtime','items':{'type':'array','minItems':3,'maxItems':3,'items':{'type':'number','minimum':-1,'maximum':1}}}}}
profile_props['camera']['properties']['hfov_by_camera']={'type':'object','additionalProperties':False,'required':['front','down'],'properties':{name:{'type':'number','minimum':.3,'maximum':2.5} for name in ('front','down')}}
profile_props['camera']['properties']['body_offsets_m']={'type':'object','additionalProperties':False,'required':['front','down'],'properties':{name:{'type':'array','minItems':3,'maxItems':3,'items':{'type':'number','minimum':-2,'maximum':2}} for name in ('front','down')}}
schemas['Profile']['allOf']=[{'if':{'properties':{'environment':{'const':'HW'}}},'then':{'properties':{'camera_source':{'const':'pi'}}}}]
schemas['Profile']['description']='Versioned vehicle profile. System IDs must differ. Contextual endpoint, envelope and rotation constraints are also checked by the runtime.'
schemas['Command']['allOf']=[{'if':{'properties':{'action':{'enum':['arm','guided','takeoff']}}},'then':{'required':['confirmed'],'properties':{'confirmed':{'const':True}}}},{'if':{'properties':{'action':{'const':'takeoff'}}},'then':{'required':['altitude_m']}}]

paths={}
def route(path,method,summary,schema=None,status='200'):
    op={'summary':summary,'operationId':method+'_'+path.replace('/','_').replace('{','').replace('}','').replace('.','_'),
        'responses':{status:{'description':'Accepted asynchronous operation' if status=='202' else 'Successful response','content':{'application/json':{'schema':{'type':'object'}}}},
                     **{str(code):{'description':desc,'content':{'application/json':{'schema':{'$ref':'#/components/schemas/Error'}}}} for code,desc in [(400,'Invalid payload'),(403,'Origin or client check failed'),(409,'State conflict'),(503,'Service unavailable')]}}}
    if schema is not None:
        op['requestBody']={'required':True,'content':{'application/json':{'schema':{'$ref':'#/components/schemas/'+schema} if isinstance(schema,str) else schema}}}
    if method!='get':op['parameters']=[{'in':'header','name':header,'required':True,'schema':{'const':'1'}} for header in ('X-Camera-Client','X-DroneControl-Client')]
    for part in path.split('/'):
        if '{' in part:
            name=part.split('{')[1].split('}')[0];op.setdefault('parameters',[]).append({'in':'path','name':name,'required':True,'schema':{'type':'string'}})
    paths.setdefault(path,{})[method]=op
obj=lambda required,props:{'type':'object','additionalProperties':False,'required':required,'properties':props}
for path,summary in [('state','Observed vehicle state'),('health','Ground/camera health'),('profiles','Available profiles'),('commands/{id}','Command lifecycle'),('sessions','Recorded sessions'),('sessions/{id}','Read-only JSONL replay'),('sessions/{id}.csv','Read-only CSV export'),('diagnostics','Sanitized diagnostic package')]:route('/api/v1/drone/'+path,'get',summary)
route('/api/v1/drone/events','get','SSE snapshot and sequenced events')
paths['/api/v1/drone/events']['get']['responses']['200']['content']={'text/event-stream':{'schema':{'type':'string'}}}
for suffix,media in [('{id}','application/x-ndjson'),('{id}.csv','text/csv')]:paths['/api/v1/drone/sessions/'+suffix]['get']['responses']['200']['content']={media:{'schema':{'type':'string'}}}
route('/api/v1/drone/profiles','post','Create/update profile','Profile');route('/api/v1/drone/profiles','put','Update profile','Profile');route('/api/v1/drone/profiles/{id}','delete','Delete inactive profile')
route('/api/v1/drone/connect','post','Explicit connection',obj(['profile_id'],{'profile_id':{'type':'string'},'confirmed':{'type':'boolean'}}),'202')
route('/api/v1/drone/disconnect','post','Revoke authority and disconnect',{'type':'object'})
route('/api/v1/drone/commands','post','Submit operator command','Command','202')
route('/api/v1/drone/lease/acquire','post','Acquire exclusive keyboard control',obj(['owner','source','confirmed'],{'owner':{'type':'string','maxLength':80},'source':{'const':'KEYBOARD'},'confirmed':{'const':True}}))
for operation in ('renew','release'):route('/api/v1/drone/lease/'+operation,'post',operation+' lease','LeaseEnvelope')
intention=dict(schemas['LeaseEnvelope']);intention['properties']={**intention['properties'],'intention':{'$ref':'#/components/schemas/Intention'}};intention['required']=[*intention['required'],'intention'];intention['additionalProperties']=False
route('/api/v1/drone/intentions','post','Submit fresh, sequenced keyboard intention',intention)
route('/api/v1/tasks','get','Task history');route('/api/v1/tasks/start','post','Start validated task','TaskStart','202')
for action in ('pause','resume','cancel'):route('/api/v1/tasks/'+action,'post',action+' current task',obj(['task_id'],{'task_id':{'type':'string'},'confirmed':{'type':'boolean'}}))
route('/api/v1/tasks/track','post','Select ROI without flight authority',obj(['roi'],{'roi':{'type':['object','null']}}))
for action in ('validate','upload'):route('/api/v1/tasks/mission/'+action,'post',action+' bounded ENU mission',obj(['points'],{'points':{'type':'array','minItems':1,'maxItems':50,'items':{'$ref':'#/components/schemas/Point'}}}),'202' if action=='upload' else '200')
route('/api/v1/tasks/follow/configure','post','Configure marker and require reacquisition',obj(['marker_id','marker_size_m','distance_m'],{'marker_id':{'type':'integer'},'marker_size_m':number,'distance_m':number}))
route('/api/v1/tasks/landing/commission','post','Read back reviewed SIM PLND settings while disarmed',obj(['confirmed'],{'confirmed':{'const':True}}))
route('/api/v1/sim/status','get','Owned simulator and camera state')
route('/api/v1/sim/start','post','Start isolated SIM process group',obj(['world'],{'world':{'enum':['field','urban','landing']},'seed':{'type':'integer'},'headless':{'type':'boolean'},'sitl_only':{'type':'boolean'}}),'202')
for action in ('stop','pause','resume','reset'):route('/api/v1/sim/'+action,'post',action+' simulation and revoke authority',{'type':'object'})
route('/api/v1/sim/camera','post','Switch onboard camera',obj(['camera_id'],{'camera_id':{'enum':['front','down']}}))
route('/api/v1/sim/fault','post','Inject a whitelisted isolated SIM fault; sensor, link and storage faults require confirmed=true',obj(['kind','enabled'],{'kind':{'enum':['video_freeze','gps_loss','gps_glitch','low_battery','mavlink_blackout','journal_full','recorder_full']},'enabled':{'type':'boolean'},'confirmed':{'type':'boolean'}}))
route('/api/v1/sim/rc','get','Independent virtual receiver status')
route('/api/v1/sim/rc','post','Virtual receiver input, 300 ms TTL',obj(['roll','pitch','throttle','yaw','mode_pwm','enabled'],{**{k:{'type':'integer','minimum':1000,'maximum':2000} for k in ('roll','pitch','throttle','yaw','mode_pwm')},'enabled':{'type':'boolean'}}))
spec={'openapi':'3.1.0','info':{'title':'DroneControl local API','version':'0.1.0','description':'Asynchronous command IDs do not imply observed flight completion. Precision landing is experimental SIM-only and requires explicit parameter readback and a fresh calibrated down-camera pose.'},'servers':[{'url':'http://127.0.0.1:8766'}],'paths':paths,'components':{'schemas':schemas}}
(ROOT/'docs/openapi.json').write_text(json.dumps(spec,indent=2)+'\n')
print('Generated',len(paths),'explicit API paths')
