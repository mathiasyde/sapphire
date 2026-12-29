// Sapphire Love2D bindings -- filesystem subsystem

import lib.love2d.enums;

export {
  File,
  FileData,
  FileInfo,
  Filesystem,
}

// Metadata returned by love.filesystem.getInfo.
struct FileInfo {
  var type: enums.FileType;
  var size: int? = none;
  var modtime: int? = none;
}

// In-memory file contents handle.
@extern
trait FileData {
  func getExtension(): String;
  func getFilename(): String;
  func getSize(): int;
  func getString(): String;

  @export("clone")
  func cloneFileData(): FileData;

  func release(): bool;
}

// Streamed file handle returned by love.filesystem.newFile.
@extern
trait File {
  func open(mode: enums.FileMode): bool, String?;
  func close(): bool;
  func isOpen(): bool;
  func isEOF(): bool;
  func getMode(): enums.FileMode;
  func getFilename(): String;
  func getSize(): int;
  func read(bytes: int? = none): String?;
  func write(data: String, size: int? = none): bool, String?;
  func flush(): bool, String?;
  func seek(pos: int): bool;
  func tell(): int;
  func getBuffer(): enums.BufferMode, int;
  func setBuffer(mode: enums.BufferMode, size: int = 0): bool, String?;
  func release(): bool;
}

// Love2D filesystem subsystem interface (love.filesystem).
@extern
trait Filesystem {
  static func setIdentity(name: String, append_to_path: bool = false);
  static func getIdentity(): String;
  static func getSaveDirectory(): String;
  static func getSource(): String;
  static func getSourceBaseDirectory(): String;
  static func getUserDirectory(): String;
  static func getAppdataDirectory(): String;
  static func getWorkingDirectory(): String;
  static func getRealDirectory(filepath: String): String?;

  static func read(name: String, size: int? = none): String?;
  static func write(name: String, data: String,
                    size: int? = none): bool, String?;
  static func append(name: String, data: String,
                     size: int? = none): bool, String?;

  static func getInfo(path: String,
                      filter_type: enums.FileType? = none): FileInfo?;
  static func getDirectoryItems(dir: String): [String];
  static func createDirectory(name: String): bool;
  static func remove(name: String): bool;

  static func newFile(filename: String,
                      mode: enums.FileMode? = none): File?, String?;
  static func newFileData(contents: String, name: String): FileData;

  @export("newFileData")
  static func newFileDataFromPath(filepath: String): FileData?, String?;

  static func mount(archive: String, mountpoint: String,
                    append_to_path: bool = false): bool;
  static func unmount(archive: String): bool;
  static func isFused(): bool;
  static func areSymlinksEnabled(): bool;
  static func setSymlinksEnabled(enable: bool);
  static func getRequirePath(): String;
  static func setRequirePath(paths: String);
}
