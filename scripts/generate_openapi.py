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
 'Profile':{'type':'object','additionalProperties':False,'required':list(profile),'properties':{k:({'const':1} if k=='version' else {'enum':['SIM','HW']} if k=='environment' else {'type':'boolean'} if isinstance(v,bool) else {'type':'integer'} if isinstance(v,int) else {'type':'number'} if isinstance(v,float) else {'type':'object'} if isinstance(v,dict) else {'type':'string'}) for k,v in profile.items()},'example':profile},
}
schemas['Profile']['properties']['camera_endpoint']={'type':'string','format':'uri'}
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
route('/api/v1/sim/status','get','Owned simulator and camera state')
route('/api/v1/sim/start','post','Start isolated SIM process group',obj(['world'],{'world':{'enum':['field','urban','landing']},'seed':{'type':'integer'},'headless':{'type':'boolean'},'sitl_only':{'type':'boolean'}}),'202')
for action in ('stop','pause','resume','reset'):route('/api/v1/sim/'+action,'post',action+' simulation and revoke authority',{'type':'object'})
route('/api/v1/sim/camera','post','Switch onboard camera',obj(['camera_id'],{'camera_id':{'enum':['front','down']}}))
route('/api/v1/sim/fault','post','Inject supported reversible video freeze',obj(['kind','enabled'],{'kind':{'const':'video_freeze'},'enabled':{'type':'boolean'}}))
route('/api/v1/sim/rc','get','Independent virtual receiver status')
route('/api/v1/sim/rc','post','Virtual receiver input, 300 ms TTL',obj(['roll','pitch','throttle','yaw','mode_pwm','enabled'],{**{k:{'type':'integer','minimum':1000,'maximum':2000} for k in ('roll','pitch','throttle','yaw','mode_pwm')},'enabled':{'type':'boolean'}}))
spec={'openapi':'3.1.0','info':{'title':'DroneControl local API','version':'0.1.0','description':'Asynchronous command IDs do not imply observed flight completion. Precision landing is currently inhibited pending commissioning.'},'servers':[{'url':'http://127.0.0.1:8766'}],'paths':paths,'components':{'schemas':schemas}}
(ROOT/'docs/openapi.json').write_text(json.dumps(spec,indent=2)+'\n')
print('Generated',len(paths),'explicit API paths')
