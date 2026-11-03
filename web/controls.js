/* Two keyboard sticks. This module has no DOM or flight transport dependency. */
(function(root){
  'use strict';
  const supportedKeys=new Set(['Space','KeyW','KeyA','KeyS','KeyD','ArrowUp','ArrowDown','ArrowLeft','ArrowRight']);
  function intention(keys,scheme,deadman){
    const axis=(positive,negative)=>(keys.has(positive)?1:0)-(keys.has(negative)?1:0);
    if(!['two-stick','rc-mode-2'].includes(scheme))throw Error('Unknown keyboard control scheme');
    if(!deadman)return {frame:'BODY_FRD',forward:0,right:0,down:0,yaw_rate:0,deadman:false};
    const values=scheme==='two-stick'
      ? {forward:axis('ArrowUp','ArrowDown'),right:axis('KeyD','KeyA'),down:axis('KeyS','KeyW'),yaw_rate:axis('ArrowRight','ArrowLeft')}
      : {forward:axis('ArrowUp','ArrowDown'),right:axis('ArrowRight','ArrowLeft'),down:axis('KeyS','KeyW'),yaw_rate:axis('KeyD','KeyA')};
    return {frame:'BODY_FRD',...values,deadman:true};
  }
  const api=Object.freeze({supportedKeys,intention});
  if(typeof module!=='undefined'&&module.exports)module.exports=api;else root.DroneControls=api;
})(typeof window!=='undefined'?window:this);
