// Sapphire Love2D bindings -- math subsystem

export {
  BezierCurve,
  Math,
  RandomGenerator,
  Transform,
}

// Independent seedable pseudorandom number generator handle.
@extern
trait RandomGenerator {
  func random(): float;

  @export("random")
  func randomMax(max: int): int;

  @export("random")
  func randomRange(min: int, max: int): int;

  func randomNormal(stddev: float = 1.0, mean: float = 0.0): float;
  func getSeed(): int, int;
  func setSeed(low: int, high: int? = none);
  func getState(): String;
  func setState(state: String);
  func release(): bool;
}

// 2D/3D affine and projective transformation matrix handle.
@extern
trait Transform {
  func apply(other: Transform): Transform;
  func inverse(): Transform;
  func inverseTransformPoint(global_x: float, global_y: float): float, float;
  func transformPoint(local_x: float, local_y: float): float, float;
  func isAffine2DTransform(): bool;
  func reset(): Transform;
  func rotate(angle: float): Transform;
  func scale(sx: float, sy: float? = none): Transform;
  func shear(kx: float, ky: float): Transform;
  func translate(dx: float, dy: float): Transform;
  func setTransformation(x: float, y: float, angle: float = 0.0,
                         sx: float = 1.0, sy: float = 1.0,
                         ox: float = 0.0, oy: float = 0.0,
                         kx: float = 0.0, ky: float = 0.0): Transform;
  func getMatrix(): float, float, float, float, float, float, float, float,
      float, float, float, float, float, float, float, float;
  func setMatrix(e1_1: float, e1_2: float, e1_3: float, e1_4: float,
                 e2_1: float, e2_2: float, e2_3: float, e2_4: float,
                 e3_1: float, e3_2: float, e3_3: float, e3_4: float,
                 e4_1: float, e4_2: float, e4_3: float,
                 e4_4: float): Transform;

  @export("clone")
  func cloneTransform(): Transform;

  func release(): bool;
}

// Parametric Bezier curve handle.
@extern
trait BezierCurve {
  func evaluate(t: float): float, float;
  func getControlPoint(i: int): float, float;
  func getControlPointCount(): int;
  func getDegree(): int;
  func getDerivative(): BezierCurve;
  func getSegment(start_point: float, end_point: float): BezierCurve;
  func insertControlPoint(x: float, y: float, i: int = -1);
  func removeControlPoint(index: int);
  func render(depth: int = 5): [float];
  func renderSegment(start_point: float, end_point: float,
                     depth: int = 5): [float];
  func rotate(angle: float, ox: float = 0.0, oy: float = 0.0);
  func scale(s: float, ox: float = 0.0, oy: float = 0.0);
  func setControlPoint(i: int, x: float, y: float);
  func translate(dx: float, dy: float);
  func release(): bool;
}

// Love2D math, noise, geometry, and color helper interface (love.math).
@extern
trait Math {
  static func random(): float;

  @export("random")
  static func randomMax(max: int): int;

  @export("random")
  static func randomRange(min: int, max: int): int;

  static func randomNormal(stddev: float = 1.0, mean: float = 0.0): float;
  static func getRandomSeed(): int, int;
  static func setRandomSeed(low: int, high: int? = none);
  static func getRandomState(): String;
  static func setRandomState(state: String);
  static func newRandomGenerator(low: int? = none,
                                 high: int? = none): RandomGenerator;

  static func noise(x: float): float;

  @export("noise")
  static func noise2(x: float, y: float): float;

  @export("noise")
  static func noise3(x: float, y: float, z: float): float;

  @export("noise")
  static func noise4(x: float, y: float, z: float, w: float): float;

  static func newTransform(x: float = 0.0, y: float = 0.0, angle: float = 0.0,
                           sx: float = 1.0, sy: float = 1.0,
                           ox: float = 0.0, oy: float = 0.0,
                           kx: float = 0.0, ky: float = 0.0): Transform;
  static func newBezierCurve(vertices: [float]): BezierCurve;

  static func isConvex(vertices: [float]): bool;
  static func triangulate(polygon: [float]): [[float]];

  static func colorFromBytes(rb: int, gb: int, bb: int,
                             ab: int = 255): float, float, float, float;
  static func colorToBytes(r: float, g: float, b: float,
                           a: float = 1.0): int, int, int, int;
  static func gammaToLinear(r: float, g: float, b: float): float, float, float;

  @export("gammaToLinear")
  static func gammaToLinearSingle(c: float): float;

  static func linearToGamma(lr: float, lg: float,
                            lb: float): float, float, float;

  @export("linearToGamma")
  static func linearToGammaSingle(lc: float): float;
}
