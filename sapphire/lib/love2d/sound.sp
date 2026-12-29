// Sapphire Love2D bindings -- sound subsystem

export {
  Decoder,
  Sound,
  SoundData,
}

// Streaming audio decoder handle.
@extern
trait Decoder {
  func getBitDepth(): int;
  func getChannelCount(): int;
  func getDuration(): float;
  func getSampleRate(): int;
  func decode(): SoundData?;
  func seek(offset: float);

  @export("clone")
  func cloneDecoder(): Decoder;

  func release(): bool;
}

// Decoded PCM audio buffer handle.
@extern
trait SoundData {
  func getBitDepth(): int;
  func getChannelCount(): int;
  func getDuration(): float;
  func getSample(i: int): float;

  @export("getSample")
  func getSampleChannel(i: int, channel: int): float;

  func getSampleCount(): int;
  func getSampleRate(): int;
  func setSample(i: int, sample: float);

  @export("setSample")
  func setSampleChannel(i: int, channel: int, sample: float);

  func getSize(): int;
  func getString(): String;

  @export("clone")
  func cloneSoundData(): SoundData;

  func release(): bool;
}

// Love2D sound decoding subsystem interface (love.sound).
@extern
trait Sound {
  static func newDecoder(filename: String, buffer_size: int = 2048): Decoder;
  static func newSoundData(filename: String): SoundData;

  @export("newSoundData")
  static func newSoundDataFromDecoder(decoder: Decoder): SoundData;

  @export("newSoundData")
  static func newSoundDataRaw(samples: int, rate: int = 44100, bits: int = 16,
                              channels: int = 2): SoundData;
}
