"""Verify the requested game-style two-stick directions in the actual JS module."""
import os
import shutil
import subprocess
import unittest
from pathlib import Path
from dronecontrol.domain import ROOT

NODE=shutil.which('node') or os.environ.get('DRONECONTROL_NODE')


@unittest.skipUnless(NODE,'Node is needed to execute the browser keyboard mapping tests')
class KeyboardTests(unittest.TestCase):
    def test_two_sticks_game_and_rc_mapping(self):
        script=r"""
const assert=require('assert');
const {intention,supportedKeys}=require('./web/controls.js');
const p=(keys,scheme='two-stick',held=true)=>intention(new Set(keys),scheme,held);
assert.strictEqual(p(['KeyW']).down,-1);
assert.strictEqual(p(['KeyS']).down,1);
assert.strictEqual(p(['KeyA']).right,-1);
assert.strictEqual(p(['KeyD']).right,1);
assert.strictEqual(p(['ArrowUp']).forward,1);
assert.strictEqual(p(['ArrowDown']).forward,-1);
assert.strictEqual(p(['ArrowLeft']).yaw_rate,-1);
assert.strictEqual(p(['ArrowRight']).yaw_rate,1);
assert.strictEqual(p(['KeyW','KeyS']).down,0);
assert.strictEqual(p(['KeyW','ArrowRight'], 'two-stick',false).down,0);
assert.strictEqual(p(['KeyW','ArrowRight'], 'two-stick',false).yaw_rate,0);
assert.strictEqual(p(['KeyW'],'rc-mode-2').down,-1);
assert.strictEqual(p(['KeyD'],'rc-mode-2').yaw_rate,1);
assert.strictEqual(p(['ArrowUp'],'rc-mode-2').forward,1);
assert.strictEqual(p(['ArrowRight'],'rc-mode-2').right,1);
assert(supportedKeys.has('ArrowLeft'));
assert.throws(()=>p(['KeyW'],'unknown'));
"""
        subprocess.run([NODE,'-e',script],cwd=ROOT,check=True,capture_output=True,text=True)
