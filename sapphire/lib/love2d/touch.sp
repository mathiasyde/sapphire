// Sapphire Love2D bindings -- touch subsystem

export {
  Touch,
  TouchId,
}

// Opaque touch identifier handle returned by love.touch.getTouches.
@extern
trait TouchId {}

// Love2D touch input subsystem interface (love.touch).
@extern
trait Touch {
  static func getTouches(): [TouchId];
  static func getPosition(id: TouchId): float, float;
  static func getPressure(id: TouchId): float;
}
