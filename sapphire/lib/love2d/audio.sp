// Sapphire Love2D bindings -- audio subsystem

import lib.love2d.enums;
import lib.love2d.sound;

export {
  Audio,
  Source,
}

// Playable audio source handle (static, streamed, or queueable).
@extern
trait Source {
  func play(): bool;
  func pause();
  func stop();
  func isPlaying(): bool;
  func isLooping(): bool;
  func setLooping(loop: bool);
  func getVolume(): float;
  func setVolume(volume: float);
  func getVolumeLimits(): float, float;
  func setVolumeLimits(min: float, max: float);
  func getPitch(): float;
  func setPitch(pitch: float);
  func tell(unit: enums.TimeUnit = enums.TimeUnit.Seconds): float;
  func seek(offset: float, unit: enums.TimeUnit = enums.TimeUnit.Seconds);
  func getDuration(unit: enums.TimeUnit = enums.TimeUnit.Seconds): float;
  func getChannelCount(): int;
  func getType(): enums.SourceType;

  // Spatial audio controls
  func getPosition(): float, float, float;
  func setPosition(x: float, y: float, z: float = 0.0);
  func getVelocity(): float, float, float;
  func setVelocity(x: float, y: float, z: float = 0.0);
  func getDirection(): float, float, float;
  func setDirection(x: float, y: float, z: float = 0.0);
  func getCone(): float, float, float;
  func setCone(inner_angle: float, outer_angle: float,
               outer_volume: float = 0.0);
  func getAttenuationDistances(): float, float;
  func setAttenuationDistances(ref_dist: float, max_dist: float);
  func getRolloff(): float;
  func setRolloff(rolloff: float);
  func isRelative(): bool;
  func setRelative(enable: bool);
  func getAirAbsorption(): float;
  func setAirAbsorption(amount: float);

  // Queueable source controls
  func queue(sound_data: sound.SoundData): bool;
  func getFreeBufferCount(): int;

  @export("clone")
  func cloneSource(): Source;

  func release(): bool;
}

// Love2D audio subsystem interface (love.audio).
@extern
trait Audio {
  static func newSource(
      filename: String,
      type: enums.SourceType = enums.SourceType.Stream): Source;

  @export("newSource")
  static func newSourceFromSoundData(data: sound.SoundData): Source;

  @export("newSource")
  static func newSourceFromDecoder(
      decoder: sound.Decoder,
      type: enums.SourceType = enums.SourceType.Stream): Source;

  static func newQueueableSource(sample_rate: int, bit_depth: int,
                                 channels: int,
                                 buffer_count: int = 8): Source;

  static func play(source: Source);
  static func pause(source: Source);

  @export("pause")
  static func pauseAll(): [Source];

  static func stop(source: Source);

  @export("stop")
  static func stopAll();

  static func getVolume(): float;
  static func setVolume(volume: float);

  // Global listener spatial state
  static func getPosition(): float, float, float;
  static func setPosition(x: float, y: float, z: float = 0.0);
  static func getVelocity(): float, float, float;
  static func setVelocity(x: float, y: float, z: float = 0.0);
  static func getOrientation(): float, float, float, float, float, float;
  static func setOrientation(fx: float, fy: float, fz: float,
                             ux: float, uy: float, uz: float);
  static func getDistanceModel(): enums.DistanceModel;
  static func setDistanceModel(model: enums.DistanceModel);
  static func getDopplerScale(): float;
  static func setDopplerScale(scale: float);

  static func getActiveSourceCount(): int;
  static func getActiveSources(): [Source];
  static func getActiveEffects(): [String];
  static func getMaxSceneEffects(): int;
  static func getMaxSourceEffects(): int;
  static func isEffectsSupported(): bool;
}
