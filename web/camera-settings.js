'use strict';
// Camera controls share CameraDrone's settings API and persisted Pi configuration.
(() => {
  const schema = [
  ['Stream', [
    ['resolution','Resolution','select', [['640x360','640 × 360'],['1280x720','1280 × 720'],['1920x1080','1920 × 1080']]],
    ['fps','Capture FPS','select', [[5,'5'],[10,'10'],[15,'15'],[20,'20'],[25,'25'],[30,'30']]],
    ['preview_fps','Preview FPS','select', [[1,'1'],[5,'5'],[10,'10'],[15,'15'],[20,'20'],[30,'30']]],
    ['jpeg_quality','Preview quality','range',35,95,5],
    ['record_bitrate','Encoder bitrate','select',[[1000000,'1 Mbit/s'],[1500000,'1.5 Mbit/s'],[2000000,'2 Mbit/s'],[4000000,'4 Mbit/s'],[8000000,'8 Mbit/s'],[16000000,'16 Mbit/s']]],
    ['rotation','Flip / rotation','select',[[0,'Normal (0°)'],[180,'Upside down (180° flip)']]],
    ['zoom','Digital zoom','range',1,4,.1]
  ]],
  ['Exposure', [
    ['AeEnable','Auto exposure','toggle'],
    ['ExposureValue','Exposure compensation (EV)','range',-4,4,.25],
    ['ExposureTime','Manual shutter (µs)','number',100,200000,100],
    ['AnalogueGain','Manual analog gain','range',1,16,.25],
    ['AeMeteringMode','Exposure metering','select',[[0,'Center weighted'],[1,'Spot'],[2,'Matrix']]],
    ['AeExposureMode','Exposure profile','select',[[0,'Normal'],[1,'Short exposure'],[2,'Long exposure']]],
    ['HdrMode','Pi 5 processing HDR','select',[[0,'Off'],[3,'Single-exposure HDR']]]
  ]],
  ['Color & ISP', [
    ['AwbEnable','Auto white balance','toggle'],
    ['AwbMode','White balance mode','select',[[0,'Auto'],[1,'Incandescent'],[2,'Tungsten'],[3,'Fluorescent'],[4,'Indoor'],[5,'Daylight'],[6,'Cloudy'],[7,'Custom']]],
    ['red_gain','Manual red gain','range',.1,16,.1],
    ['blue_gain','Manual blue gain','range',.1,16,.1],
    ['Brightness','Brightness','range',-1,1,.05],
    ['Contrast','Contrast','range',0,4,.1],
    ['Saturation','Saturation','range',0,4,.1],
    ['Sharpness','ISP sharpness','range',0,4,.1],
    ['NoiseReductionMode','Noise reduction','select',[[0,'Off'],[1,'Fast'],[2,'High quality'],[3,'Minimal'],[4,'ZSL']]]
  ]],
  ['Focus', [
    ['AfMode','Focus mode','select',[[0,'Manual / locked'],[1,'Single shot'],[2,'Continuous']]],
    ['LensPosition','Lens position (diopters)','range',0,32,.1]
  ]]
];
  const controls = new Map();
  let current = null, busy = false, readOnly = false;
  const root = document.getElementById('camera-settings-fields');
  const message = document.getElementById('camera-settings-status');
  const valueFor = (s, key) => key === 'resolution' ? `${s.width}x${s.height}`
    : key === 'red_gain' ? s.ColourGains[0] : key === 'blue_gain' ? s.ColourGains[1] : s[key];

  for (const [heading, fields] of schema) {
    const group = document.createElement('fieldset');
    const legend = document.createElement('legend'); legend.textContent = heading; group.append(legend);
    for (const [key, label, type, ...args] of fields) {
      const row = document.createElement('div'); row.className = 'camera-setting';
      const caption = document.createElement('label'); caption.htmlFor = `camera-setting-${key}`; caption.textContent = label;
      const input = document.createElement(type === 'select' ? 'select' : 'input');
      input.id = caption.htmlFor;
      if (type === 'select') {
        for (const [value, text] of args[0]) input.append(new Option(text, value));
      } else {
        input.type = type === 'toggle' ? 'checkbox' : type;
        if (type !== 'toggle') [input.min, input.max, input.step] = args;
      }
      const output = document.createElement('output'); output.htmlFor = input.id;
      if (type === 'range') {
        caption.append(output);
        input.addEventListener('input', () => { output.textContent = input.value; });
      }
      input.disabled = true;
      controls.set(key, {input, output, type});
      input.addEventListener('change', action(async () => {
        if (!current || busy || readOnly) return;
        let values;
        if (key === 'resolution') {
          const [width, height] = input.value.split('x').map(Number); values = {width, height};
        } else if (key === 'red_gain' || key === 'blue_gain') {
          values = {ColourGains: ['red_gain', 'blue_gain'].map(k => Number(controls.get(k).input.value))};
        } else values = {[key]: type === 'toggle' ? input.checked : Number(input.value)};
        if (!input.checkValidity()) { input.reportValidity(); update(current); return; }
        // Lock current measured values when leaving automatic operation.
        if (key === 'AeEnable' && !input.checked) {
          for (const k of ['ExposureTime', 'AnalogueGain']) {
            if (Number.isFinite(current.metadata?.[k])) values[k] = Math.max(k === 'ExposureTime' ? 100 : 1, Math.min(k === 'ExposureTime' ? 200000 : 16, current.metadata[k]));
          }
        }
        if (key === 'AwbEnable' && !input.checked && current.metadata?.ColourGains) values.ColourGains = current.metadata.ColourGains;
        if (key === 'AfMode' && Number(input.value) === 0 && Number.isFinite(current.metadata?.LensPosition)) values.LensPosition = current.metadata.LensPosition;
        busy = true; update(current); message.textContent = 'Applying camera settings…';
        try {
          const settings = await api('/api/settings', values);
          current = {...current, settings};
          roi = null; previewIdentity = null; drawOverlay();
          message.textContent = 'Saved on camera';
        } catch (error) {
          message.textContent = error.message; throw error;
        } finally { busy = false; update(current, readOnly, true); }
      }));
      row.append(caption, input); group.append(row);
    }
    root.append(group);
  }

  function update(camera, replaying = readOnly, force = false) {
    current = camera; readOnly = Boolean(replaying);
    const s = camera?.settings;
    const online = camera?.status === 'running' && camera.frame_age_ms != null && camera.frame_age_ms < 3000;
    const hardware = camera?.source?.kind === 'pi';
    const keys = camera?.controls || {};
    const controlKey = key => ['red_gain', 'blue_gain'].includes(key) ? 'ColourGains' : key;
    const always = ['resolution', 'fps', 'preview_fps', 'jpeg_quality', 'record_bitrate', 'rotation', 'zoom'];
    for (const [key, {input, output, type}] of controls) {
      const supported = !hardware || always.includes(key) || Object.hasOwn(keys, controlKey(key));
      let disabled = !s || !online || readOnly || busy || !supported;
      if (['ExposureTime', 'AnalogueGain'].includes(key) && s?.AeEnable) disabled = true;
      if (['red_gain', 'blue_gain'].includes(key) && s?.AwbEnable) disabled = true;
      if (key === 'LensPosition' && s?.AfMode !== 0) disabled = true;
      if ((camera?.recording || camera?.transport?.active) && ['resolution', 'fps', 'rotation', 'HdrMode', 'record_bitrate'].includes(key)) disabled = true;
      input.disabled = disabled;
      input.title = !supported ? 'Not supported by this camera' : '';
      if (!s || (!force && document.activeElement === input)) continue;
      const value = valueFor(s, key);
      if (type === 'toggle') input.checked = Boolean(value);
      else {
        if (type === 'select' && !Array.from(input.options).some(o => o.value === String(value))) input.append(new Option(String(value), value));
        input.value = value;
      }
      if (type === 'range') output.textContent = value;
    }
    document.getElementById('camera-autofocus').disabled = !online || readOnly || busy || (hardware && !Object.hasOwn(keys, 'AfMode'));
    if (!online) message.textContent = 'Camera unavailable';
    else if (readOnly) message.textContent = 'Replay — camera settings are read-only';
    document.getElementById('camera-settings-summary').textContent = s ? `${s.width} × ${s.height} · ${camera.capture_fps} FPS · ${s.rotation}°` : 'Waiting for camera';
    const observed = camera?.metadata || {};
    document.getElementById('camera-observed').textContent = `Measured: exposure ${observed.ExposureTime ?? '—'} µs · gain ${observed.AnalogueGain?.toFixed(2) ?? '—'} · lens ${observed.LensPosition?.toFixed(2) ?? '—'} diopters`;
  }
  document.getElementById('camera-autofocus').onclick = action(async () => {
    await api('/api/action/autofocus', {}); message.textContent = 'Autofocus requested';
  });
  window.CameraControls = {update, unavailable: () => update({...current, status: 'unavailable'})};
})();
