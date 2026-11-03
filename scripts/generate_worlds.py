"""Generate original, deterministic offline textures and self-contained SDF worlds."""
from pathlib import Path
import hashlib
import json
import math
import xml.etree.ElementTree as ET
import cv2
import numpy as np

ROOT=Path(__file__).resolve().parents[1]
ASSETS=ROOT/'simulation/assets'
ASSETS.mkdir(parents=True,exist_ok=True)
rng=np.random.default_rng(7)
for name,color in [('grass',(63,91,65)),('asphalt',(69,73,78)),('concrete',(142,146,146)),('brick',(75,97,132))]:
    texture=np.clip(np.array(color)+rng.normal(0,9,(512,512,1)),0,255).astype(np.uint8)
    if name=='grass':
        for _ in range(3000):
            x,y=rng.integers(0,510,2);cv2.line(texture,(x,y),(int(x+1),int(y+2)),(53,104,67),1)
    if name=='brick':
        for y in range(0,512,32):
            cv2.line(texture,(0,y),(512,y),(120,125,127),2)
            for x in range(0,512,64):cv2.line(texture,(x+(y//32%2)*32,y),(x+(y//32%2)*32,y+32),(120,125,127),2)
    cv2.imwrite(str(ASSETS/(name+'.png')),texture)
for identity,name in [(7,'follow'),(42,'landing')]:
    marker=cv2.aruco.generateImageMarker(cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50),identity,400)
    # Physical black-border marker is exactly 1 m, surrounded by 0.14 m white quiet zone.
    marker=cv2.copyMakeBorder(marker,56,56,56,56,cv2.BORDER_CONSTANT,value=255)
    cv2.imwrite(str(ASSETS/(name+'-marker.png')),marker)


def material(texture=None,color='0.5 0.5 0.5 1'):
    if texture:
        return f'<material><ambient>1 1 1 1</ambient><diffuse>1 1 1 1</diffuse><pbr><metal><albedo_map>../../assets/{texture}.png</albedo_map><roughness>0.95</roughness><metalness>0</metalness></metal></pbr></material>'
    return f'<material><ambient>{color}</ambient><diffuse>{color}</diffuse></material>'


def box(name,pose,size,color='0.5 0.5 0.5 1',texture=None,contact=False):
    geometry=f'<geometry><box><size>{size}</size></box></geometry>'
    sensor=f'<sensor name="contact" type="contact"><always_on>true</always_on><update_rate>30</update_rate><topic>/dronecontrol/contacts/{name}</topic><contact><collision>collision</collision></contact></sensor>' if contact else ''
    return f'<model name="{name}"><static>true</static><pose>{pose}</pose><link name="link"><collision name="collision">{geometry}</collision><visual name="visual">{geometry}{material(texture,color)}</visual>{sensor}</link></model>'


def tree(index,x,y):
    return box(f'trunk_{index}',f'{x} {y} 2 0 0 0','0.4 0.4 4','0.28 0.2 0.12 1')+f'<model name="tree_{index}"><static>true</static><pose>{x} {y} 4 0 0 0</pose><link name="link"><visual name="leaves"><geometry><sphere><radius>2</radius></sphere></geometry>{material(color="0.13 0.31 0.15 1")}</visual></link></model>'


def model_config(folder,title):
    (folder/'model.config').write_text(f'<?xml version="1.0"?><model><name>{title}</name><version>1.0</version><sdf version="1.9">model.sdf</sdf><author><name>DroneControl contributors</name></author><description>Original local project asset</description></model>')

for name,marker,rotation in [('landing_pad','landing','0 0 0'),('follow_target','follow',f'{math.pi/2} 0 0')]:
    folder=ROOT/'simulation/models'/name
    geometry='<geometry><plane><normal>0 0 1</normal><size>1.28 1.28</size></plane></geometry>'
    sdf=f'<sdf version="1.9"><model name="{name}"><static>true</static><link name="marker_link"><pose>0 0 0.02 {rotation}</pose><visual name="marker">{geometry}{material(marker+"-marker")}</visual></link></model></sdf>'
    (folder/'model.sdf').write_text(sdf);model_config(folder,name)

folder=ROOT/'simulation/models/dronecontrol_iris'
base='<include merge="true"><uri>model://iris_with_ardupilot</uri></include>'
cameras=''
for name,pose in [('front','0.22 0 0.05 0 0 0'),('down','0 0 -0.1 0 1.57079632679 0')]:
    hfov=1.0471975512 if name=='front' else math.pi/2
    cameras+=f'''<link name="{name}_camera"><pose relative_to="iris_with_standoffs::base_link">{pose}</pose><inertial><mass>0.001</mass><inertia><ixx>0.000001</ixx><iyy>0.000001</iyy><izz>0.000001</izz></inertia></inertial><sensor name="{name}" type="camera"><always_on>true</always_on><update_rate>30</update_rate><topic>/dronecontrol/camera/{name}</topic><camera><camera_info_topic>/dronecontrol/camera/{name}/camera_info</camera_info_topic><horizontal_fov>{hfov}</horizontal_fov><anti_aliasing>0</anti_aliasing><image><width>1280</width><height>720</height><format>R8G8B8</format></image><clip><near>0.05</near><far>300</far></clip></camera></sensor></link><joint name="{name}_mount" type="fixed"><parent>iris_with_standoffs::base_link</parent><child>{name}_camera</child></joint>'''
(folder/'model.sdf').write_text(f'<sdf version="1.9"><model name="dronecontrol_iris">{base}{cameras}</model></sdf>')
model_config(folder,'DroneControl Iris / two onboard cameras')

for world in ('field','urban','landing'):
    pieces=[]
    for plugin,system in [('physics','Physics'),('sensors','Sensors'),('user-commands','UserCommands'),('scene-broadcaster','SceneBroadcaster'),('imu','Imu'),('navsat','NavSat'),('contact','Contact')]:
        pieces.append(f'<plugin filename="gz-sim-{plugin}-system" name="gz::sim::systems::{system}">'+('<render_engine>ogre2</render_engine>' if plugin=='sensors' else '')+'</plugin>')
    pieces.append('<physics name="physics" type="ignored"><max_step_size>0.00142857142857</max_step_size><real_time_factor>1</real_time_factor></physics>')
    pieces.append('<scene><ambient>0.6 0.6 0.6 1</ambient><background>0.55 0.7 0.85 1</background><shadows>false</shadows></scene>')
    pieces.append('<spherical_coordinates><surface_model>EARTH_WGS84</surface_model><latitude_deg>-35.363261</latitude_deg><longitude_deg>149.165230</longitude_deg><elevation>584</elevation><heading_deg>0</heading_deg></spherical_coordinates>')
    pieces.append('<light name="sun" type="directional"><pose>0 0 50 0 0 0</pose><diffuse>0.9 0.9 0.85 1</diffuse><specular>0.2 0.2 0.2 1</specular><direction>-0.5 0.2 -0.8</direction><cast_shadows>false</cast_shadows></light>')
    # Ground texture path is relative to world, unlike model material paths.
    ground=box('ground','0 0 -0.1 0 0 0','240 240 0.2',texture='grass' if world=='field' else 'concrete',contact=True)
    pieces.append(ground.replace('../../assets/','../assets/'))
    pieces.append(box('road','0 12 0.02 0 0 0','160 6 0.04',texture='asphalt',contact=True).replace('../../assets/','../assets/'))
    for i,x in enumerate(range(-75,80,8)):
        pieces.append(box(f'road_mark_{i}',f'{x} 12 0.045 0 0 0','3 0.12 0.01','0.9 0.88 0.7 1'))
    pieces.append(box('launch_pad','0 0 0.01 0 0 0','4 4 0.02','0.24 0.28 0.32 1',contact=True))
    pieces.append('<include><uri>model://landing_pad</uri><pose>0 0 0.04 0 0 0</pose></include>')
    pieces.append('<include><uri>model://follow_target</uri><pose>0 12 10 0 0 0</pose></include>')
    for i,(x,y) in enumerate([(-30,-30),(-20,35),(25,35),(40,-25),(60,30),(-60,40)]):pieces.append(tree(i,x,y))
    if world=='urban':
        for i,(x,y,sx,sy,sz) in enumerate([(-22,-15,12,16,14),(25,-15,14,18,20),(-28,30,18,13,11),(28,32,20,13,17)]):
            pieces.append(box(f'building_{i}',f'{x} {y} {sz/2} 0 0 0',f'{sx} {sy} {sz}',texture='brick',contact=True).replace('../../assets/','../assets/'))
            pieces.append(box(f'sidewalk_{i}',f'{x} {y} 0.1 0 0 0',f'{sx+3} {sy+3} 0.2','0.55 0.55 0.55 1'))
        for i in range(4):pieces.append(box(f'parked_car_{i}',f'{-12+i*8} 17 0.7 0 0 0','3.8 1.7 1.4','0.25 0.32 0.45 1',contact=True))
    if world=='landing':
        for i,(x,y) in enumerate([(12,12),(-12,12),(12,-12),(-12,-12)]):pieces.append(box(f'obstacle_{i}',f'{x} {y} 1.5 0 0 0','2 2 3','0.8 0.45 0.15 1',contact=True))
    pieces.append('<include><uri>model://dronecontrol_iris</uri><name>drone</name><pose>0 0 0.3 0 0 1.57079632679</pose></include>')
    path=ROOT/'simulation/worlds'/(world+'.sdf')
    path.write_text('<?xml version="1.0"?>\n<sdf version="1.9"><world name="'+world+'">'+''.join(pieces)+'</world></sdf>')
    ET.parse(path)
manifest=[]
for p in sorted(ASSETS.glob('*.png')):
    manifest.append(dict(path=str(p.relative_to(ROOT)),sha256=hashlib.sha256(p.read_bytes()).hexdigest(),license='MIT',origin='Generated by scripts/generate_worlds.py with seed 7'))
(ASSETS/'manifest.json').write_text(json.dumps(manifest,indent=2))
print('Generated three local worlds, two cameras and original textured assets. XML parsing is not Gazebo validation.')
