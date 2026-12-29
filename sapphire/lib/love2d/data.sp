// Sapphire Love2D bindings -- data subsystem

import lib.love2d.enums;

export {
  ByteData,
  CompressedData,
  DataModule,
  compress_string,
  compress_to_data,
  decode_string,
  decode_to_data,
  decompress_data,
  decompress_data_to_string,
  decompress_string,
  encode_string,
  encode_to_data,
}

// Raw byte buffer handle returned by love.data.
@extern
trait ByteData {
  func getSize(): int;
  func getString(): String;

  @export("clone")
  func cloneByteData(): ByteData;

  func release(): bool;
}

// Compressed byte buffer handle returned by love.data.compress("data", ...).
@extern
trait CompressedData {
  func getFormat(): enums.CompressedDataFormat;
  func getSize(): int;
  func getString(): String;

  @export("clone")
  func cloneCompressedData(): CompressedData;

  func release(): bool;
}

// Love2D compression, encoding, and hashing interface (love.data).
@extern
trait DataModule {
  static func newByteData(data: String): ByteData;

  @export("newByteData")
  static func newByteDataSized(size: int): ByteData;

  @export("newByteData")
  static func newByteDataSlice(data: ByteData, offset: int,
                               size: int? = none): ByteData;

  static func newDataView(data: ByteData, offset: int, size: int): ByteData;

  @export("compress")
  static func compressToString(container: enums.ContainerType,
                               format: enums.CompressedDataFormat,
                               data: String, level: int = -1): String;

  @export("compress")
  static func compressToData(container: enums.ContainerType,
                             format: enums.CompressedDataFormat,
                             data: String, level: int = -1): CompressedData;

  @export("compress")
  static func compressByteDataToString(container: enums.ContainerType,
                                       format: enums.CompressedDataFormat,
                                       data: ByteData,
                                       level: int = -1): String;

  @export("compress")
  static func compressByteDataToData(container: enums.ContainerType,
                                     format: enums.CompressedDataFormat,
                                     data: ByteData,
                                     level: int = -1): CompressedData;

  @export("decompress")
  static func decompressToString(container: enums.ContainerType,
                                 format: enums.CompressedDataFormat,
                                 compressed_string: String): String;

  @export("decompress")
  static func decompressToData(container: enums.ContainerType,
                               format: enums.CompressedDataFormat,
                               compressed_string: String): ByteData;

  @export("decompress")
  static func decompressDataToString(container: enums.ContainerType,
                                     compressed_data: CompressedData): String;

  @export("decompress")
  static func decompressDataToData(container: enums.ContainerType,
                                   compressed_data: CompressedData): ByteData;

  @export("encode")
  static func encodeToString(container: enums.ContainerType,
                             format: enums.EncodeFormat, source: String,
                             line_length: int = 0): String;

  @export("encode")
  static func encodeToData(container: enums.ContainerType,
                           format: enums.EncodeFormat, source: String,
                           line_length: int = 0): ByteData;

  @export("encode")
  static func encodeByteDataToString(container: enums.ContainerType,
                                     format: enums.EncodeFormat,
                                     source: ByteData,
                                     line_length: int = 0): String;

  @export("encode")
  static func encodeByteDataToData(container: enums.ContainerType,
                                   format: enums.EncodeFormat,
                                   source: ByteData,
                                   line_length: int = 0): ByteData;

  @export("decode")
  static func decodeToString(container: enums.ContainerType,
                             format: enums.EncodeFormat,
                             source: String): String;

  @export("decode")
  static func decodeToData(container: enums.ContainerType,
                           format: enums.EncodeFormat,
                           source: String): ByteData;

  @export("decode")
  static func decodeByteDataToString(container: enums.ContainerType,
                                     format: enums.EncodeFormat,
                                     source: ByteData): String;

  @export("decode")
  static func decodeByteDataToData(container: enums.ContainerType,
                                   format: enums.EncodeFormat,
                                   source: ByteData): ByteData;

  static func hash(hash_function: enums.HashFunction, data: String): String;

  @export("hash")
  static func hashByteData(hash_function: enums.HashFunction,
                           data: ByteData): String;

  static func getPackedSize(format: String): int;
}

// Compresses a string into a compressed string, pinning ContainerType.String.
func compress_string(data_mod: DataModule, format: enums.CompressedDataFormat,
                     source: String, level: int = -1): String {
  return data_mod.compressToString(
      enums.ContainerType.String, format, source, level);
}

// Compresses a string into a CompressedData handle, pinning ContainerType.Data.
func compress_to_data(data_mod: DataModule, format: enums.CompressedDataFormat,
                      source: String, level: int = -1): CompressedData {
  return data_mod.compressToData(
      enums.ContainerType.Data, format, source, level);
}

// Decompresses a compressed string into a raw string.
func decompress_string(data_mod: DataModule, format: enums.CompressedDataFormat,
                       compressed: String): String {
  return data_mod.decompressToString(
      enums.ContainerType.String, format, compressed);
}

// Decompresses a CompressedData handle into a raw string.
func decompress_data_to_string(data_mod: DataModule,
                               compressed: CompressedData): String {
  return data_mod.decompressDataToString(
      enums.ContainerType.String, compressed);
}

// Decompresses a CompressedData handle into a ByteData buffer.
func decompress_data(data_mod: DataModule,
                     compressed: CompressedData): ByteData {
  return data_mod.decompressDataToData(enums.ContainerType.Data, compressed);
}

// Encodes a string (base64 or hex) into an encoded string.
func encode_string(data_mod: DataModule, format: enums.EncodeFormat,
                   source: String, line_length: int = 0): String {
  return data_mod.encodeToString(
      enums.ContainerType.String, format, source, line_length);
}

// Encodes a string (base64 or hex) into a ByteData buffer.
func encode_to_data(data_mod: DataModule, format: enums.EncodeFormat,
                    source: String, line_length: int = 0): ByteData {
  return data_mod.encodeToData(
      enums.ContainerType.Data, format, source, line_length);
}

// Decodes a base64 or hex string into a raw string.
func decode_string(data_mod: DataModule, format: enums.EncodeFormat,
                   source: String): String {
  return data_mod.decodeToString(enums.ContainerType.String, format, source);
}

// Decodes a base64 or hex string into a ByteData buffer.
func decode_to_data(data_mod: DataModule, format: enums.EncodeFormat,
                    source: String): ByteData {
  return data_mod.decodeToData(enums.ContainerType.Data, format, source);
}
