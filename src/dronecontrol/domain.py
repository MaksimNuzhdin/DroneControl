"""Validation, coordinate frames and explicit process-clock freshness."""
from __future__ import annotations
import copy
import ipaddress
import json
import math
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


class Conflict(ValueError):
    """A valid request conflicts with the current authority or vehicle state."""


def number(value, name, low=-math.inf, high=math.inf):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not low <= value <= high:
        raise ValueError(f"{name} must be finite and between {low} and {high}")
    return float(value)


def integer(value, name, low, high):
    number(value, name, low, high)
    if not isinstance(value, int):
        raise ValueError(f"{name} must be an integer")
    return value


def fields(value, required=(), optional=()):
    if not isinstance(value, dict) or set(required) - value.keys() or value.keys() - set(required) - set(optional):
        raise ValueError(f"Expected fields: {', '.join(required)}; optional: {', '.join(optional)}")
    # Python's JSON decoder accepts NaN and Infinity: reject them before any mutation.
    json.dumps(value, allow_nan=False)
    return value


def enu_to_ned(vector):
    x, y, z = (number(v, "coordinate") for v in vector)
    return y, x, -z


ned_to_enu = enu_to_ned


def geo_to_enu(latitude, longitude, altitude, origin):
    """Local tangent approximation, valid for the bounded 100 m demo area."""
    north = math.radians(latitude - origin['latitude']) * 6378137
    east = math.radians(longitude - origin['longitude']) * 6378137 * math.cos(math.radians(origin['latitude']))
    return east, north, altitude


def enu_to_geo(east, north, altitude, origin):
    return (origin['latitude'] + math.degrees(north / 6378137),
            origin['longitude'] + math.degrees(east / (6378137 * math.cos(math.radians(origin['latitude'])))), altitude)


def body_from_camera(vector, rotation):
    return tuple(sum(rotation[i][j] * vector[j] for j in range(3)) for i in range(3))


def validate_profile(value):
    fields(value, ('version', 'id', 'name', 'environment', 'endpoint', 'baudrate', 'vehicle_sysid', 'vehicle_compid',
                   'source_sysid', 'source_compid', 'camera_source', 'camera_id', 'origin', 'limits', 'camera',
                   'lease_ttl_s', 'telemetry_timeout_s', 'frame_timeout_s'),('camera_endpoint','precision_landing'))
    integer(value['version'],'version',1,1)
    if value['version'] != 1 or value['environment'] not in ('SIM', 'HW'):
        raise ValueError('Expected profile version 1 and SIM or HW environment')
    if 'precision_landing' in value:
        if value['environment']!='SIM':
            raise ValueError('The experimental precision landing profile is SIM-only')
        landing=fields(value['precision_landing'],('parameters','final_descent_range_m'))
        expected=json.loads((ROOT/'configs/sim.json').read_text())['precision_landing']
        fields(landing['parameters'],tuple(expected['parameters']))
        for name,required in expected['parameters'].items():
            number(landing['parameters'][name],name,required,required)
        number(landing['final_descent_range_m'],'final_descent_range_m',2,2)
        if landing!=expected:
            raise ValueError('Use the reviewed SIM precision landing parameter and loss policy profile')
    if not isinstance(value['id'], str) or not re.fullmatch(r'[a-z0-9-]{1,64}', value['id']):
        raise ValueError('Profile id must contain lowercase letters, digits or hyphens')
    if not isinstance(value['name'], str) or not 1 <= len(value['name']) <= 80:
        raise ValueError('Profile name must contain 1–80 characters')
    if 'camera_endpoint' in value:
        from urllib.parse import urlparse
        parsed = urlparse(value['camera_endpoint'])
        if parsed.scheme not in ('http','https') or parsed.username or parsed.password or parsed.path not in ('','/') or parsed.query or parsed.fragment:
            raise ValueError('Camera endpoint must be a plain private HTTP(S) URL without credentials')
        host = parsed.hostname or ''
        try:
            address = ipaddress.ip_address(host)
            if not (address.is_private or address.is_loopback) or address.is_unspecified or address.is_multicast or address.is_link_local:
                raise ValueError('Camera endpoint must be private or loopback')
        except ValueError:
            if not re.fullmatch(r'[a-zA-Z0-9-]+(?:\.[a-zA-Z0-9-]+)*\.local',host):
                raise ValueError('Use a private camera IP or .local hostname')
        if parsed.port is not None and not 1 <= parsed.port <= 65535:
            raise ValueError('Invalid camera port')
    endpoint = value['endpoint']
    if not isinstance(endpoint, str):
        raise ValueError('Endpoint must be text')
    if endpoint.startswith(('udpin:', 'udpout:', 'tcp:')):
        kind, address, port = endpoint.split(':')
        ip = ipaddress.IPv4Address(address)
        integer(int(port), 'port', 1024, 65535)
        if value['environment'] == 'SIM' and not ip.is_loopback:
            raise ValueError('SIM endpoints must use loopback')
        if ip.is_unspecified or ip.is_multicast or str(ip) == '255.255.255.255':
            raise ValueError('Broadcast/discovery endpoints are not supported')
    elif not endpoint.startswith('/dev/') or '..' in endpoint:
        raise ValueError('Use an explicit UDP/TCP endpoint or /dev/ serial path')
    if value['environment']=='SIM' and endpoint.startswith('/dev/'):
        raise ValueError('SIM profiles cannot open hardware serial devices')
    for key in ('vehicle_sysid', 'vehicle_compid', 'source_sysid', 'source_compid'):
        integer(value[key], key, 1, 255)
    if value['source_sysid'] == value['vehicle_sysid']:
        raise ValueError('Vehicle and application system IDs must differ')
    integer(value['baudrate'], 'baudrate', 9600, 1500000)
    if value['camera_source'] not in ('gazebo', 'simulator', 'replay', 'pi') or value['camera_id'] not in ('front', 'down'):
        raise ValueError('Invalid camera source or camera id')
    if value['environment'] == 'HW' and value['camera_source'] != 'pi':
        raise ValueError('HW profiles require an explicitly configured Pi source')
    fields(value['origin'], ('latitude', 'longitude', 'altitude_amsl_m'))
    number(value['origin']['latitude'], 'latitude', -85, 85)
    number(value['origin']['longitude'], 'longitude', -180, 180)
    number(value['origin']['altitude_amsl_m'], 'AMSL altitude', -500, 9000)
    limits = value['limits']
    fields(limits, ('horizontal_mps','vertical_mps','yaw_radps','acceleration_mps2','radius_m','min_altitude_m','max_altitude_m'))
    for key, maximum in [('horizontal_mps', 10), ('vertical_mps', 3), ('yaw_radps', 2), ('acceleration_mps2', 10),
                         ('radius_m', 1000), ('min_altitude_m', 100), ('max_altitude_m', 120)]:
        number(limits[key], key, 0.1, maximum)
    if limits['max_altitude_m'] < limits['min_altitude_m']:
        raise ValueError('Invalid altitude envelope')
    for key, low, high in [('lease_ttl_s', .1, .5), ('telemetry_timeout_s', .5, 5), ('frame_timeout_s', .1, .5)]:
        number(value[key], key, low, high)
    camera = value['camera']
    fields(camera, ('width', 'height', 'hfov_rad', 'calibrated', 'distortion', 'body_from_optical'),('body_offsets_m','hfov_by_camera'))
    if 'hfov_by_camera' in camera:
        fields(camera['hfov_by_camera'],('front','down'))
        for hfov_value in camera['hfov_by_camera'].values():number(hfov_value,'Camera HFOV',.3,2.5)
    if 'body_offsets_m' in camera:
        fields(camera['body_offsets_m'],('front','down'))
        for vector in camera['body_offsets_m'].values():
            if not isinstance(vector,list) or len(vector)!=3:
                raise ValueError('Camera body offsets must contain three coordinates')
            for entry in vector:number(entry,'camera body offset',-2,2)
    integer(camera['width'], 'width', 320, 1920)
    integer(camera['height'], 'height', 240, 1080)
    number(camera['hfov_rad'], 'HFOV', .3, 2.5)
    if not isinstance(camera['calibrated'], bool):
        raise ValueError('calibrated must be boolean')
    if not isinstance(camera['distortion'], list) or len(camera['distortion']) != 5:
        raise ValueError('Five distortion coefficients are required')
    for d in camera['distortion']:
        number(d, 'distortion', -10, 10)
    rotation = camera['body_from_optical']
    if not isinstance(rotation, list) or len(rotation) != 3 or any(not isinstance(row, list) or len(row) != 3 for row in rotation):
        raise ValueError('Camera rotation must be a 3x3 matrix')
    for row in rotation:
        for entry in row:
            number(entry, 'rotation', -1, 1)
    for i in range(3):
        for j in range(3):
            if abs(sum(rotation[i][k]*rotation[j][k] for k in range(3)) - int(i == j)) > 1e-5:
                raise ValueError('Camera rotation must be orthonormal')
    det = sum(rotation[0][i] * (rotation[1][(i+1)%3]*rotation[2][(i+2)%3] - rotation[1][(i+2)%3]*rotation[2][(i+1)%3]) for i in range(3))
    if abs(det - 1) > 1e-5:
        raise ValueError('Camera rotation must be right handed')
    return copy.deepcopy(value)


def bounded_velocity(values, limits):
    fields(values, ('frame', 'forward', 'right', 'down', 'yaw_rate', 'deadman'))
    if values['frame'] != 'BODY_FRD' or not isinstance(values['deadman'], bool):
        raise ValueError('Expected BODY_FRD frame and boolean deadman')
    axes = [number(values[k], k, -1, 1) for k in ('forward', 'right', 'down', 'yaw_rate')]
    if not values['deadman']:
        return (0., 0., 0., 0.)
    norm = max(1, math.hypot(*axes[:2]))
    return (axes[0]/norm*limits['horizontal_mps'], axes[1]/norm*limits['horizontal_mps'],
            axes[2]*limits['vertical_mps'], axes[3]*limits['yaw_radps'])
