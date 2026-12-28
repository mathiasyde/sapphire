// Sapphire Love2D bindings -- event subsystem

export {
  Event,
}

@extern
trait Event {
  static func quit(exitstatus: int = 0);
}
