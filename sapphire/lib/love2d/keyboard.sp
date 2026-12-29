// Sapphire Love2D bindings -- keyboard subsystem

import lib.love2d.enums;

export {
  Keyboard,
}

// Love2D keyboard input and text-input interface (love.keyboard).
@extern
trait Keyboard {
  static func isDown(key: enums.KeyCode): bool;
  static func isScancodeDown(scancode: enums.Scancode): bool;
  static func getKeyFromScancode(scancode: enums.Scancode): String;
  static func getScancodeFromKey(key: enums.KeyCode): String;
  static func setKeyRepeat(enable: bool);
  static func hasKeyRepeat(): bool;
  static func setTextInput(enable: bool, x: float? = none, y: float? = none,
                           w: float? = none, h: float? = none);
  static func hasTextInput(): bool;
  static func hasScreenKeyboard(): bool;
}
