// Sapphire Love2D bindings -- image subsystem

import lib.love2d.enums;
import lib.love2d.filesystem;

export {
  CompressedImageData,
  ImageData,
  ImageModule,
}

// Raw editable pixel buffer handle.
@extern
trait ImageData {
  func getWidth(): int;
  func getHeight(): int;
  func getDimensions(): int, int;
  func getFormat(): enums.PixelFormat;
  func getPixel(x: int, y: int): float, float, float, float;
  func setPixel(x: int, y: int, r: float, g: float, b: float, a: float = 1.0);
  func mapPixel(
      pixel_func: (int, int, float, float, float, float) ->
          (float, float, float, float),
      x: int = 0,
      y: int = 0,
      width: int? = none,
      height: int? = none);
  func paste(source: ImageData, dx: int, dy: int, sx: int = 0, sy: int = 0,
             sw: int? = none, sh: int? = none);
  func encode(format: enums.ImageFormat,
              filename: String? = none): filesystem.FileData;
  func getSize(): int;
  func getString(): String;

  @export("clone")
  func cloneImageData(): ImageData;

  func release(): bool;
}

// GPU-compressed image data handle (DDS, KTX, PKM, ASTC).
@extern
trait CompressedImageData {
  func getWidth(level: int = 1): int;
  func getHeight(level: int = 1): int;
  func getDimensions(level: int = 1): int, int;
  func getFormat(): String;
  func getMipmapCount(): int;
  func getSize(): int;
  func getString(): String;

  @export("clone")
  func cloneCompressedImageData(): CompressedImageData;

  func release(): bool;
}

// Love2D image loading/encoding subsystem interface (love.image).
@extern
trait ImageModule {
  static func newImageData(
      width: int,
      height: int,
      format: enums.PixelFormat = enums.PixelFormat.RGBA8): ImageData;

  @export("newImageData")
  static func newImageDataFromFile(filename: String): ImageData;

  static func newCompressedData(filename: String): CompressedImageData;
  static func isCompressed(filename: String): bool;
}
