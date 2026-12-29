// Sapphire Love2D bindings -- joystick & gamepad subsystem

import lib.love2d.enums;

export {
  Joystick,
  JoystickModule,
}

// Connected joystick or virtual gamepad device handle.
@extern
trait Joystick {
  func getName(): String;
  func isGamepad(): bool;
  func isConnected(): bool;
  func getID(): int, int?;
  func getGUID(): String;
  func getDeviceInfo(): int, int, int;

  // Raw axis, button, and POV hat polling
  func getAxisCount(): int;
  func getButtonCount(): int;
  func getHatCount(): int;
  func getAxis(axis: int): float;
  func getHat(hat: int): enums.JoystickHat;
  func isDown(button: int): bool;

  // Virtual gamepad polling
  func isGamepadDown(button: enums.GamepadButton): bool;
  func getGamepadAxis(axis: enums.GamepadAxis): float;

  // Haptic vibration controls
  func isVibrationSupported(): bool;
  func getVibration(): float, float;
  func setVibration(left: float = 0.0, right: float = 0.0,
                    duration: float = -1.0): bool;

  func release(): bool;
}

// Love2D joystick & gamepad subsystem interface (love.joystick).
@extern
trait JoystickModule {
  static func getJoysticks(): [Joystick];
  static func getJoystickCount(): int;
  static func loadGamepadMappings(filename_or_mappings: String);
  static func saveGamepadMappings(filename: String? = none): String;
  static func getGamepadMappingString(guid: String): String?;
}
