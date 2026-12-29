// Sapphire Love2D bindings -- string enums

export {
  AlignMode,
  ArcMode,
  AreaSpreadDistribution,
  BlendAlphaMode,
  BlendMode,
  BodyType,
  BufferMode,
  CompareMode,
  CompressedDataFormat,
  ContainerType,
  CullMode,
  CursorType,
  DisplayOrientation,
  DistanceModel,
  DrawMode,
  EncodeFormat,
  FileMode,
  FileType,
  FilterMode,
  FullscreenType,
  GamepadAxis,
  GamepadButton,
  HashFunction,
  HintingMode,
  ImageFormat,
  JointType,
  JoystickHat,
  KeyCode,
  LineJoin,
  LineStyle,
  MeshDrawMode,
  MessageBoxType,
  MipmapMode,
  ParticleInsertMode,
  PixelFormat,
  PowerState,
  Scancode,
  ShapeType,
  SourceType,
  SpriteBatchUsage,
  StackType,
  StencilAction,
  TimeUnit,
  VertexWinding,
  WrapMode,
}

// Shape drawing fill/outline mode.
enum DrawMode {
  Fill = "fill",
  Line = "line",
}

// Texture minification/magnification filter mode.
enum FilterMode {
  Linear = "linear",
  Nearest = "nearest",
}

// Texture coordinate wrapping mode.
enum WrapMode {
  Clamp = "clamp",
  ClampZero = "clampzero",
  Repeat = "repeat",
  MirroredRepeat = "mirroredrepeat",
}

// Text alignment for love.graphics.printf and Text:setf/addf.
enum AlignMode {
  Left = "left",
  Center = "center",
  Right = "right",
  Justify = "justify",
}

// Arc geometry mode for love.graphics.arc.
enum ArcMode {
  Pie = "pie",
  Open = "open",
  Closed = "closed",
}

// TrueType font hinting mode.
enum HintingMode {
  Normal = "normal",
  Light = "light",
  Mono = "mono",
  None = "none",
}

// Graphics alpha/color blending mode.
enum BlendMode {
  Alpha = "alpha",
  Replace = "replace",
  Screen = "screen",
  Add = "add",
  Subtract = "subtract",
  Multiply = "multiply",
  Lighten = "lighten",
  Darken = "darken",
}

// Alpha multiplication mode paired with BlendMode.
enum BlendAlphaMode {
  AlphaMultiply = "alphamultiply",
  PreMultiplied = "premultiplied",
}

// Line rendering anti-aliasing style.
enum LineStyle {
  Rough = "rough",
  Smooth = "smooth",
}

// Corner join style for polylines.
enum LineJoin {
  Miter = "miter",
  Bevel = "bevel",
  None = "none",
}

// State scope saved by love.graphics.push.
enum StackType {
  Transform = "transform",
  All = "all",
}

// Stencil buffer write operation for love.graphics.stencil.
enum StencilAction {
  Replace = "replace",
  Increment = "increment",
  Decrement = "decrement",
  IncrementWrap = "incrementwrap",
  DecrementWrap = "decrementwrap",
  Invert = "invert",
}

// Stencil and depth comparison function.
enum CompareMode {
  Equal = "equal",
  NotEqual = "notequal",
  Less = "less",
  LEqual = "lequal",
  GEqual = "gequal",
  Greater = "greater",
  Never = "never",
  Always = "always",
}

// Primitive topology for Mesh rendering.
enum MeshDrawMode {
  Fan = "fan",
  Strip = "strip",
  Triangles = "triangles",
  Points = "points",
}

// GPU buffer update usage hint for SpriteBatch and Mesh.
enum SpriteBatchUsage {
  Dynamic = "dynamic",
  Static = "static",
  Stream = "stream",
}

// Insertion order for newly spawned ParticleSystem particles.
enum ParticleInsertMode {
  Top = "top",
  Bottom = "bottom",
  Random = "random",
}

// Spatial distribution for ParticleSystem emission areas.
enum AreaSpreadDistribution {
  Uniform = "uniform",
  Normal = "normal",
  Ellipse = "ellipse",
  BorderEllipse = "borderellipse",
  BorderRectangle = "borderrectangle",
  None = "none",
}

// Mesh face culling mode.
enum CullMode {
  Back = "back",
  Front = "front",
  None = "none",
}

// Triangle front-face winding order.
enum VertexWinding {
  CW = "cw",
  CCW = "ccw",
}

// Texture mipmap generation mode.
enum MipmapMode {
  None = "none",
  Auto = "auto",
  Manual = "manual",
}

// Audio Source playback backing mode.
enum SourceType {
  Static = "static",
  Stream = "stream",
  Queue = "queue",
}

// Unit used by Source:tell, Source:seek, and Source:getDuration.
enum TimeUnit {
  Seconds = "seconds",
  Samples = "samples",
}

// Spatial audio distance attenuation model.
enum DistanceModel {
  None = "none",
  Inverse = "inverse",
  InverseClamped = "inverseclamped",
  Linear = "linear",
  LinearClamped = "linearclamped",
  Exponent = "exponent",
  ExponentClamped = "exponentclamped",
}

// Filesystem entry type returned by love.filesystem.getInfo.
enum FileType {
  File = "file",
  Directory = "directory",
  Symlink = "symlink",
  Other = "other",
}

// Open mode for love.filesystem File handles.
enum FileMode {
  Read = "r",
  Write = "w",
  Append = "a",
  Closed = "c",
}

// Buffering mode for love.filesystem File handles.
enum BufferMode {
  None = "none",
  Line = "line",
  Full = "full",
}

// Window fullscreen display mode.
enum FullscreenType {
  Desktop = "desktop",
  Exclusive = "exclusive",
  Normal = "normal",
}

// Icon/severity level for love.window.showMessageBox.
enum MessageBoxType {
  Info = "info",
  Warning = "warning",
  Error = "error",
}

// Physical display orientation.
enum DisplayOrientation {
  Unknown = "unknown",
  Landscape = "landscape",
  LandscapeFlipped = "landscapeflipped",
  Portrait = "portrait",
  PortraitFlipped = "portraitflipped",
}

// Box2D physics Body simulation type.
enum BodyType {
  Static = "static",
  Dynamic = "dynamic",
  Kinematic = "kinematic",
}

// Box2D physics Shape discriminator returned by Shape:getType.
enum ShapeType {
  Circle = "circle",
  Polygon = "polygon",
  Edge = "edge",
  Chain = "chain",
}

// Box2D physics Joint discriminator returned by Joint:getType.
enum JointType {
  Distance = "distance",
  Friction = "friction",
  Gear = "gear",
  Motor = "motor",
  Mouse = "mouse",
  Prismatic = "prismatic",
  Pulley = "pulley",
  Revolute = "revolute",
  Rope = "rope",
  Weld = "weld",
  Wheel = "wheel",
}

// Output container discriminator for love.data operations.
enum ContainerType {
  String = "string",
  Data = "data",
}

// Compression codec for love.data.compress/decompress.
enum CompressedDataFormat {
  LZ4 = "lz4",
  Zlib = "zlib",
  Gzip = "gzip",
  Deflate = "deflate",
}

// Text encoding format for love.data.encode/decode.
enum EncodeFormat {
  Base64 = "base64",
  Hex = "hex",
}

// Cryptographic/digest hash algorithm for love.data.hash.
enum HashFunction {
  MD5 = "md5",
  SHA1 = "sha1",
  SHA224 = "sha224",
  SHA256 = "sha256",
  SHA384 = "sha384",
  SHA512 = "sha512",
}

// Output image file format for ImageData:encode.
enum ImageFormat {
  TGA = "tga",
  PNG = "png",
  EXR = "exr",
}

// Pixel storage format for ImageData and Canvas.
enum PixelFormat {
  Normal = "normal",
  HDR = "hdr",
  R8 = "r8",
  RG8 = "rg8",
  RGBA8 = "rgba8",
  SRGBA8 = "srgba8",
  R16 = "r16",
  RG16 = "rg16",
  RGBA16 = "rgba16",
  R16F = "r16f",
  RG16F = "rg16f",
  RGBA16F = "rgba16f",
  R32F = "r32f",
  RG32F = "rg32f",
  RGBA32F = "rgba32f",
  RGBA4 = "rgba4",
  RGB5A1 = "rgb5a1",
  RGB565 = "rgb565",
  RGB10A2 = "rgb10a2",
  RG11B10F = "rg11b10f",
}

// System mouse cursor types for love.mouse.getSystemCursor.
enum CursorType {
  Image = "image",
  Arrow = "arrow",
  IBeam = "ibeam",
  Wait = "wait",
  WaitArrow = "waitarrow",
  Crosshair = "crosshair",
  SizeNWSE = "sizenwse",
  SizeNESW = "sizenesw",
  SizeWE = "sizewe",
  SizeNS = "sizens",
  SizeAll = "sizeall",
  No = "no",
  Hand = "hand",
}

// Joystick POV hat direction returned by Joystick:getHat.
enum JoystickHat {
  Centered = "c",
  Down = "d",
  Left = "l",
  LeftDown = "ld",
  LeftUp = "lu",
  Right = "r",
  RightDown = "rd",
  RightUp = "ru",
  Up = "u",
}

// System battery power state returned by love.system.getPowerInfo.
enum PowerState {
  Unknown = "unknown",
  Battery = "battery",
  NoBattery = "nobattery",
  Charging = "charging",
  Charged = "charged",
}

// Love2D logical keyboard KeyConstant values.
enum KeyCode {
  // Navigation & editing
  Space = "space",
  Escape = "escape",
  Return = "return",
  Tab = "tab",
  Backspace = "backspace",
  Delete = "delete",
  Insert = "insert",
  Home = "home",
  End = "end",
  PageUp = "pageup",
  PageDown = "pagedown",
  Up = "up",
  Down = "down",
  Left = "left",
  Right = "right",

  // Modifiers & locks
  LShift = "lshift",
  RShift = "rshift",
  LCtrl = "lctrl",
  RCtrl = "rctrl",
  LAlt = "lalt",
  RAlt = "ralt",
  LGui = "lgui",
  RGui = "rgui",
  CapsLock = "capslock",
  NumLock = "numlock",
  ScrollLock = "scrolllock",

  // Letters
  A = "a",
  B = "b",
  C = "c",
  D = "d",
  E = "e",
  F = "f",
  G = "g",
  H = "h",
  I = "i",
  J = "j",
  K = "k",
  L = "l",
  M = "m",
  N = "n",
  O = "o",
  P = "p",
  Q = "q",
  R = "r",
  S = "s",
  T = "t",
  U = "u",
  V = "v",
  W = "w",
  X = "x",
  Y = "y",
  Z = "z",

  // Number row
  Num0 = "0",
  Num1 = "1",
  Num2 = "2",
  Num3 = "3",
  Num4 = "4",
  Num5 = "5",
  Num6 = "6",
  Num7 = "7",
  Num8 = "8",
  Num9 = "9",

  // Function keys
  F1 = "f1",
  F2 = "f2",
  F3 = "f3",
  F4 = "f4",
  F5 = "f5",
  F6 = "f6",
  F7 = "f7",
  F8 = "f8",
  F9 = "f9",
  F10 = "f10",
  F11 = "f11",
  F12 = "f12",

  // Punctuation & symbols
  Minus = "-",
  Equals = "=",
  LeftBracket = "[",
  RightBracket = "]",
  Backslash = "\\",
  Semicolon = ";",
  Apostrophe = "'",
  Grave = "`",
  Comma = ",",
  Period = ".",
  Slash = "/",

  // Numpad
  Kp0 = "kp0",
  Kp1 = "kp1",
  Kp2 = "kp2",
  Kp3 = "kp3",
  Kp4 = "kp4",
  Kp5 = "kp5",
  Kp6 = "kp6",
  Kp7 = "kp7",
  Kp8 = "kp8",
  Kp9 = "kp9",
  KpDecimal = "kp.",
  KpDivide = "kp/",
  KpMultiply = "kp*",
  KpMinus = "kp-",
  KpPlus = "kp+",
  KpEnter = "kpenter",
  KpEquals = "kp=",

  // Misc
  PrintScreen = "printscreen",
  Pause = "pause",
  Menu = "menu",
  Application = "application",
}

// Love2D physical keyboard Scancode values (layout-independent).
enum Scancode {
  // Navigation & editing
  Space = "space",
  Escape = "escape",
  Return = "return",
  Tab = "tab",
  Backspace = "backspace",
  Delete = "delete",
  Insert = "insert",
  Home = "home",
  End = "end",
  PageUp = "pageup",
  PageDown = "pagedown",
  Up = "up",
  Down = "down",
  Left = "left",
  Right = "right",

  // Modifiers & locks
  LShift = "lshift",
  RShift = "rshift",
  LCtrl = "lctrl",
  RCtrl = "rctrl",
  LAlt = "lalt",
  RAlt = "ralt",
  LGui = "lgui",
  RGui = "rgui",
  CapsLock = "capslock",
  NumLock = "numlock",
  ScrollLock = "scrolllock",

  // Letters
  A = "a",
  B = "b",
  C = "c",
  D = "d",
  E = "e",
  F = "f",
  G = "g",
  H = "h",
  I = "i",
  J = "j",
  K = "k",
  L = "l",
  M = "m",
  N = "n",
  O = "o",
  P = "p",
  Q = "q",
  R = "r",
  S = "s",
  T = "t",
  U = "u",
  V = "v",
  W = "w",
  X = "x",
  Y = "y",
  Z = "z",

  // Number row
  Num0 = "0",
  Num1 = "1",
  Num2 = "2",
  Num3 = "3",
  Num4 = "4",
  Num5 = "5",
  Num6 = "6",
  Num7 = "7",
  Num8 = "8",
  Num9 = "9",

  // Function keys
  F1 = "f1",
  F2 = "f2",
  F3 = "f3",
  F4 = "f4",
  F5 = "f5",
  F6 = "f6",
  F7 = "f7",
  F8 = "f8",
  F9 = "f9",
  F10 = "f10",
  F11 = "f11",
  F12 = "f12",

  // Punctuation & symbols
  Minus = "-",
  Equals = "=",
  LeftBracket = "[",
  RightBracket = "]",
  Backslash = "\\",
  NonUSBackslash = "nonusbackslash",
  Semicolon = ";",
  Apostrophe = "'",
  Grave = "`",
  Comma = ",",
  Period = ".",
  Slash = "/",

  // Numpad
  Kp0 = "kp0",
  Kp1 = "kp1",
  Kp2 = "kp2",
  Kp3 = "kp3",
  Kp4 = "kp4",
  Kp5 = "kp5",
  Kp6 = "kp6",
  Kp7 = "kp7",
  Kp8 = "kp8",
  Kp9 = "kp9",
  KpDecimal = "kp.",
  KpDivide = "kp/",
  KpMultiply = "kp*",
  KpMinus = "kp-",
  KpPlus = "kp+",
  KpEnter = "kpenter",
  KpEquals = "kp=",

  // Misc
  PrintScreen = "printscreen",
  Pause = "pause",
  Menu = "menu",
  Application = "application",
  Unknown = "unknown",
}

// Standard virtual gamepad button constants.
enum GamepadButton {
  A = "a",
  B = "b",
  X = "x",
  Y = "y",
  Back = "back",
  Guide = "guide",
  Start = "start",
  LeftStick = "leftstick",
  RightStick = "rightstick",
  LeftShoulder = "leftshoulder",
  RightShoulder = "rightshoulder",
  DPadUp = "dpup",
  DPadDown = "dpdown",
  DPadLeft = "dpleft",
  DPadRight = "dpright",
}

// Standard virtual gamepad analog axis constants.
enum GamepadAxis {
  LeftX = "leftx",
  LeftY = "lefty",
  RightX = "rightx",
  RightY = "righty",
  TriggerLeft = "triggerleft",
  TriggerRight = "triggerright",
}
