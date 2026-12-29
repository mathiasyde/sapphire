// Sapphire Love2D master binding header

import lib.love2d.audio;
import lib.love2d.data;
import lib.love2d.event;
import lib.love2d.filesystem;
import lib.love2d.graphics;
import lib.love2d.image;
import lib.love2d.joystick;
import lib.love2d.keyboard;
import lib.love2d.math;
import lib.love2d.mouse;
import lib.love2d.physics;
import lib.love2d.sound;
import lib.love2d.system;
import lib.love2d.timer;
import lib.love2d.touch;
import lib.love2d.window;

// Usage: `@extern var love: love2d.LoveEngine;`
export { LoveEngine }

// Root Love2D engine namespace binding all runtime subsystems.
struct LoveEngine {
  var audio: audio.Audio;
  var data: data.DataModule;
  var event: event.Event;
  var filesystem: filesystem.Filesystem;
  var graphics: graphics.Graphics;
  var image: image.ImageModule;
  var joystick: joystick.JoystickModule;
  var keyboard: keyboard.Keyboard;
  var math: math.Math;
  var mouse: mouse.Mouse;
  var physics: physics.Physics;
  var sound: sound.Sound;
  var system: system.System;
  var timer: timer.Timer;
  var touch: touch.Touch;
  var window: window.Window;
}
