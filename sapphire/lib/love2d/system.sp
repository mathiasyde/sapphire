// Sapphire Love2D bindings -- system subsystem

import lib.love2d.enums;

export {
  System,
}

// Love2D operating system and hardware info interface (love.system).
@extern
trait System {
  static func getOS(): String;
  static func getProcessorCount(): int;
  static func getClipboardText(): String;
  static func setClipboardText(text: String);
  static func openURL(url: String): bool;
  static func getPowerInfo(): enums.PowerState, int?, int?;
  static func hasBackgroundMusic(): bool;
  static func vibrate(seconds: float = 0.5);
}
