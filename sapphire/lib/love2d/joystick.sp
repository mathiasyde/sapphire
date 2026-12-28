// Sapphire Love2D bindings -- joystick & gamepad subsystem

export {
  Joystick,
  JoystickModule,
}

@extern
trait Joystick {
  func getName(): String;
  func isGamepad(): bool;
}

@extern
trait JoystickModule {
  static func getJoysticks(): [Joystick];
  static func getJoystickCount(): int;
}
