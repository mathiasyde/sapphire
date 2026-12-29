// Sapphire Love2D bindings -- window subsystem

import lib.love2d.enums;
import lib.love2d.image;

export {
  DisplayMode,
  Window,
  WindowFlags,
}

// Supported fullscreen resolution entry returned by getFullscreenModes.
struct DisplayMode {
  var width: int;
  var height: int;
}

// Window mode configuration table used by setMode, updateMode, and getMode.
struct WindowFlags {
  var fullscreen: bool = false;
  var fullscreentype: enums.FullscreenType = enums.FullscreenType.Desktop;
  var vsync: int = 1;
  var msaa: int = 0;
  var stencil: bool = true;
  var depth: int = 0;
  var resizable: bool = false;
  var borderless: bool = false;
  var centered: bool = true;
  var display: int = 1;
  var minwidth: int = 1;
  var minheight: int = 1;
  var highdpi: bool = false;
  var usedpiscale: bool = true;
  var x: int? = none;
  var y: int? = none;
}

// Love2D window management and display query interface (love.window).
@extern
trait Window {
  static func setMode(width: int, height: int,
                      flags: WindowFlags? = none): bool;
  static func updateMode(width: int, height: int,
                         settings: WindowFlags): bool;
  static func getMode(): int, int, WindowFlags;

  static func setTitle(title: String);
  static func getTitle(): String;
  static func setIcon(image_data: image.ImageData): bool;
  static func getIcon(): image.ImageData?;

  static func setFullscreen(
      fullscreen: bool,
      fs_type: enums.FullscreenType = enums.FullscreenType.Desktop): bool;
  static func getFullscreen(): bool, enums.FullscreenType;
  static func setVSync(vsync: int);
  static func getVSync(): int;

  static func getDPIScale(): float;
  static func fromPixels(pixel_value: float): float;

  @export("fromPixels")
  static func fromPixelsXY(px: float, py: float): float, float;

  static func toPixels(value: float): float;

  @export("toPixels")
  static func toPixelsXY(x: float, y: float): float, float;

  static func getDesktopDimensions(display_index: int = 1): int, int;
  static func getFullscreenModes(display_index: int = 1): [DisplayMode];
  static func getDisplayCount(): int;
  static func getDisplayName(display_index: int = 1): String;
  static func getDisplayOrientation(
      display_index: int = 1): enums.DisplayOrientation;
  static func getSafeArea(): int, int, int, int;

  static func getPosition(): int, int, int;
  static func setPosition(x: int, y: int, display_index: int = 1);

  static func showMessageBox(
      title: String,
      message: String,
      type: enums.MessageBoxType = enums.MessageBoxType.Info,
      attach_to_window: bool = true): bool;

  @export("showMessageBox")
  static func showMessageBoxButtons(
      title: String,
      message: String,
      button_list: [String],
      type: enums.MessageBoxType = enums.MessageBoxType.Info,
      attach_to_window: bool = true): int;

  static func hasFocus(): bool;
  static func hasMouseFocus(): bool;
  static func isVisible(): bool;
  static func isOpen(): bool;
  static func isMinimized(): bool;
  static func isMaximized(): bool;
  static func minimize();
  static func maximize();
  static func restore();
  static func close();
  static func requestAttention(continuous: bool = false);
  static func isDisplaySleepEnabled(): bool;
  static func setDisplaySleepEnabled(enable: bool);
}
