// Sapphire Love2D bindings -- mouse subsystem

import lib.love2d.enums;
import lib.love2d.image;

export {
  Cursor,
  Mouse,
}

// System or custom image mouse cursor handle.
@extern
trait Cursor {
  func getType(): String;
  func release(): bool;
}

// Love2D mouse polling and cursor management interface (love.mouse).
@extern
trait Mouse {
  static func getPosition(): float, float;
  static func setPosition(x: float, y: float);
  static func getX(): float;
  static func setX(x: float);
  static func getY(): float;
  static func setY(y: float);
  static func isDown(button: int): bool;

  static func setVisible(visible: bool);
  static func isVisible(): bool;
  static func setGrabbed(grabbed: bool);
  static func isGrabbed(): bool;
  static func setRelativeMode(enable: bool);
  static func getRelativeMode(): bool;

  static func newCursor(filename: String, hotx: int = 0, hoty: int = 0): Cursor;

  @export("newCursor")
  static func newCursorFromImageData(image_data: image.ImageData,
                                     hotx: int = 0, hoty: int = 0): Cursor;

  static func getCursor(): Cursor?;
  static func setCursor(cursor: Cursor? = none);
  static func getSystemCursor(ctype: enums.CursorType): Cursor;
  static func isCursorSupported(): bool;
}
