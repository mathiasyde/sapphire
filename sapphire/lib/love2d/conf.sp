// Sapphire Love2D bindings -- love.conf configuration structs

import lib.love2d.enums;

export {
  AudioConfig,
  LoveConfig,
  ModulesConfig,
  WindowConfig,
}

// Audio settings table (t.audio) in love.conf.
struct AudioConfig {
  var mic: bool = false;
  var mixwithsystem: bool = true;
}

// Window settings table (t.window) in love.conf.
struct WindowConfig {
  var title: String = "Untitled";
  var icon: String? = none;
  var width: int = 800;
  var height: int = 600;
  var borderless: bool = false;
  var resizable: bool = false;
  var minwidth: int = 1;
  var minheight: int = 1;
  var fullscreen: bool = false;
  var fullscreentype: enums.FullscreenType = enums.FullscreenType.Desktop;
  var vsync: int = 1;
  var msaa: int = 0;
  var depth: int? = none;
  var stencil: int? = none;
  var display: int = 1;
  var highdpi: bool = false;
  var usedpiscale: bool = true;
  var x: int? = none;
  var y: int? = none;
}

// Subsystem toggle table (t.modules) in love.conf.
struct ModulesConfig {
  var audio: bool = true;
  var data: bool = true;
  var event: bool = true;
  var font: bool = true;
  var graphics: bool = true;
  var image: bool = true;
  var joystick: bool = true;
  var keyboard: bool = true;
  var math: bool = true;
  var mouse: bool = true;
  var physics: bool = true;
  var sound: bool = true;
  var system: bool = true;
  var thread: bool = true;
  var timer: bool = true;
  var touch: bool = true;
  var video: bool = true;
  var window: bool = true;
}

// Root configuration table passed to `@export("love.conf") func conf(var t)`.
struct LoveConfig {
  var identity: String? = none;
  var appendidentity: bool = false;
  var version: String = "11.5";
  var console: bool = false;
  var accelerometerjoystick: bool = true;
  var externalstorage: bool = false;
  var gammacorrect: bool = false;
  var audio: AudioConfig = AudioConfig {};
  var window: WindowConfig = WindowConfig {};
  var modules: ModulesConfig = ModulesConfig {};
}
