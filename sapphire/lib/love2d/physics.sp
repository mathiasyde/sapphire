// Sapphire Love2D bindings -- physics subsystem (Box2D)

import lib.love2d.enums;

export {
  Body,
  Contact,
  Fixture,
  Joint,
  Physics,
  Shape,
  World,
}

// Unified collision geometry handle (Circle, Polygon, Edge, or Chain shape).
// Discriminate subtype at runtime via `shape.getType()`.
@extern
trait Shape {
  func getType(): enums.ShapeType;
  func getRadius(): float;
  func setRadius(radius: float);
  func getChildCount(): int;
  func computeAABB(tx: float, ty: float, tr: float,
                   child_index: int = 1): float, float, float, float;
  func computeMass(density: float): float, float, float, float;
  func testPoint(tx: float, ty: float, tr: float, x: float, y: float): bool;
  func rayCast(x1: float, y1: float, x2: float, y2: float,
               max_fraction: float, tx: float, ty: float, tr: float,
               child_index: int = 1): float?, float?, float?;

  // CircleShape point offset accessors
  func getPoint(): float, float;
  func setPoint(x: float, y: float);

  // ChainShape / EdgeShape / PolygonShape vertex helpers
  @export("getPoint")
  func getChainPoint(index: int): float, float;

  func getVertexCount(): int;
  func getChildEdge(index: int): Shape;
  func getNextVertex(): float?, float?;
  func getPreviousVertex(): float?, float?;
  func setNextVertex(x: float, y: float);
  func setPreviousVertex(x: float, y: float);

  func release(): bool;
}

// Active collision contact handle passed to World callbacks.
@extern
trait Contact {
  func getChildren(): int, int;
  func getFixtures(): Fixture, Fixture;
  func getFriction(): float;
  func setFriction(friction: float);
  func resetFriction();
  func getRestitution(): float;
  func setRestitution(restitution: float);
  func resetRestitution();
  func getNormal(): float, float;
  func getPositions(): float?, float?, float?, float?;
  func getTangentSpeed(): float;
  func setTangentSpeed(speed: float);
  func isEnabled(): bool;
  func setEnabled(enabled: bool);
  func isTouching(): bool;
  func isDestroyed(): bool;
  func release(): bool;
}

// Unified constraint handle connecting two physics Bodies.
// Discriminate subtype at runtime via `joint.getType()`.
@extern
trait Joint {
  func destroy();
  func isDestroyed(): bool;
  func getType(): enums.JointType;
  func getAnchors(): float, float, float, float;
  func getBodies(): Body, Body;
  func getCollideConnected(): bool;
  func getReactionForce(inv_dt: float): float, float;
  func getReactionTorque(inv_dt: float): float;

  // Distance / Weld / Mouse / Wheel spring parameters
  func getLength(): float;
  func setLength(length: float);
  func getFrequency(): float;
  func setFrequency(freq: float);
  func getDampingRatio(): float;
  func setDampingRatio(ratio: float);
  func getSpringFrequency(): float;
  func setSpringFrequency(freq: float);
  func getSpringDampingRatio(): float;
  func setSpringDampingRatio(ratio: float);

  // Revolute / Prismatic / Wheel angle, translation, limits, and motors
  func getJointAngle(): float;
  func getJointSpeed(): float;
  func getJointTranslation(): float;
  func getReferenceAngle(): float;
  func getAxis(): float, float;
  func areLimitsEnabled(): bool;
  func setLimitsEnabled(enable: bool);
  func getLimits(): float, float;
  func setLimits(lower: float, upper: float);
  func getLowerLimit(): float;
  func setLowerLimit(lower: float);
  func getUpperLimit(): float;
  func setUpperLimit(upper: float);
  func isMotorEnabled(): bool;
  func setMotorEnabled(enable: bool);
  func getMotorSpeed(): float;
  func setMotorSpeed(speed: float);
  func getMaxMotorTorque(): float;
  func setMaxMotorTorque(torque: float);
  func getMaxMotorForce(): float;
  func setMaxMotorForce(force: float);
  func getMotorTorque(inv_dt: float): float;
  func getMotorForce(inv_dt: float): float;

  // Mouse / Motor / Friction / Rope / Gear / Pulley controls
  func getMaxForce(): float;
  func setMaxForce(force: float);
  func getMaxTorque(): float;
  func setMaxTorque(torque: float);
  func getMaxLength(): float;
  func setMaxLength(max_length: float);
  func getTarget(): float, float;
  func setTarget(x: float, y: float);
  func getRatio(): float;
  func setRatio(ratio: float);

  func release(): bool;
}

// Physical material and collision filter binding a Shape to a Body.
@extern
trait Fixture {
  func destroy();
  func isDestroyed(): bool;
  func getBody(): Body;
  func getShape(): Shape;
  func getBoundingBox(index: int = 1): float, float, float, float;

  func getCategory(): int;
  func setCategory(category: int);
  func getMask(): int;
  func setMask(mask: int);
  func getGroupIndex(): int;
  func setGroupIndex(group: int);
  func getFilterData(): int, int, int;
  func setFilterData(categories: int, mask: int, group: int);

  func getDensity(): float;
  func setDensity(density: float);
  func getFriction(): float;
  func setFriction(friction: float);
  func getRestitution(): float;
  func setRestitution(restitution: float);
  func isSensor(): bool;
  func setSensor(sensor: bool);
  func getMassData(): float, float, float, float;

  func testPoint(x: float, y: float): bool;
  func rayCast(x1: float, y1: float, x2: float, y2: float,
               max_fraction: float,
               child_index: int = 1): float?, float?, float?;

  func getUserData(): String?;
  func setUserData(value: String?);
  func release(): bool;
}

// Rigid body handle simulated inside a physics World.
@extern
trait Body {
  func destroy();
  func isDestroyed(): bool;
  func getWorld(): World;
  func getType(): enums.BodyType;
  func setType(type: enums.BodyType);

  func getPosition(): float, float;
  func setPosition(x: float, y: float);
  func getX(): float;
  func setX(x: float);
  func getY(): float;
  func setY(y: float);
  func getAngle(): float;
  func setAngle(angle: float);
  func getTransform(): float, float, float;
  func setTransform(x: float, y: float, angle: float);

  func getLinearVelocity(): float, float;
  func setLinearVelocity(vx: float, vy: float);
  func getAngularVelocity(): float;
  func setAngularVelocity(w: float);
  func getLinearDamping(): float;
  func setLinearDamping(ld: float);
  func getAngularDamping(): float;
  func setAngularDamping(damping: float);

  func applyForce(fx: float, fy: float, x: float? = none, y: float? = none);
  func applyLinearImpulse(ix: float, iy: float,
                          x: float? = none, y: float? = none);
  func applyTorque(torque: float);
  func applyAngularImpulse(impulse: float);

  func getMass(): float;
  func setMass(mass: float);
  func getInertia(): float;
  func setInertia(inertia: float);
  func getMassData(): float, float, float, float;
  func setMassData(x: float, y: float, mass: float, inertia: float);
  func resetMassData();

  func getLocalCenter(): float, float;
  func getWorldCenter(): float, float;
  func getLocalPoint(world_x: float, world_y: float): float, float;
  func getWorldPoint(local_x: float, local_y: float): float, float;
  func getLocalVector(world_x: float, world_y: float): float, float;
  func getWorldVector(local_x: float, local_y: float): float, float;
  func getLinearVelocityFromLocalPoint(x: float, y: float): float, float;
  func getLinearVelocityFromWorldPoint(x: float, y: float): float, float;

  func getGravityScale(): float;
  func setGravityScale(scale: float);
  func isActive(): bool;
  func setActive(active: bool);
  func isAwake(): bool;
  func setAwake(awake: bool);
  func isBullet(): bool;
  func setBullet(status: bool);
  func isFixedRotation(): bool;
  func setFixedRotation(is_fixed: bool);
  func isSleepingAllowed(): bool;
  func setSleepingAllowed(allowed: bool);
  func isTouching(other_body: Body): bool;

  func getFixtures(): [Fixture];
  func getJoints(): [Joint];
  func getContacts(): [Contact];
  func getUserData(): String?;
  func setUserData(value: String?);
  func release(): bool;
}

// 2D Box2D physics simulation world handle.
@extern
trait World {
  func destroy();
  func isDestroyed(): bool;
  func isLocked(): bool;
  func update(dt: float, velocity_iterations: int = 8,
              position_iterations: int = 3);
  func getGravity(): float, float;
  func setGravity(xg: float, yg: float);
  func isSleepingAllowed(): bool;
  func setSleepingAllowed(allow: bool);
  func translateOrigin(x: float, y: float);

  func getBodies(): [Body];
  func getBodyCount(): int;
  func getJoints(): [Joint];
  func getJointCount(): int;
  func getContacts(): [Contact];
  func getContactCount(): int;

  func queryBoundingBox(top_left_x: float, top_left_y: float,
                        bottom_right_x: float, bottom_right_y: float,
                        callback: (Fixture) -> bool);
  func rayCast(x1: float, y1: float, x2: float, y2: float,
               callback: (Fixture, float, float, float, float, float) -> float);
  func setCallbacks(
      begin_contact: ((Fixture, Fixture, Contact) -> void)? = none,
      end_contact: ((Fixture, Fixture, Contact) -> void)? = none,
      pre_solve: ((Fixture, Fixture, Contact) -> void)? = none,
      post_solve: ((Fixture, Fixture, Contact, float, float) -> void)? = none);
  func setContactFilter(filter: ((Fixture, Fixture) -> bool)? = none);
  func release(): bool;
}

// Love2D Box2D physics subsystem interface (love.physics).
@extern
trait Physics {
  static func newWorld(xg: float = 0.0, yg: float = 0.0,
                       sleep: bool = true): World;
  static func newBody(
      world: World,
      x: float = 0.0,
      y: float = 0.0,
      type: enums.BodyType = enums.BodyType.Static): Body;
  static func newFixture(body: Body, shape: Shape,
                         density: float = 1.0): Fixture;

  // Collision shape constructors
  static func newCircleShape(radius: float): Shape;

  @export("newCircleShape")
  static func newCircleShapeAt(x: float, y: float, radius: float): Shape;

  static func newRectangleShape(width: float, height: float): Shape;

  @export("newRectangleShape")
  static func newRectangleShapeAt(x: float, y: float, width: float,
                                  height: float, angle: float = 0.0): Shape;

  static func newPolygonShape(vertices: [float]): Shape;
  static func newEdgeShape(x1: float, y1: float, x2: float, y2: float): Shape;
  static func newChainShape(loop: bool, points: [float]): Shape;

  // Joint constructors
  static func newDistanceJoint(body1: Body, body2: Body,
                               x1: float, y1: float, x2: float, y2: float,
                               collide_connected: bool = false): Joint;
  static func newRevoluteJoint(body1: Body, body2: Body, x: float, y: float,
                               collide_connected: bool = false): Joint;
  static func newPrismaticJoint(body1: Body, body2: Body, x: float, y: float,
                                ax: float, ay: float,
                                collide_connected: bool = false): Joint;
  static func newWeldJoint(body1: Body, body2: Body, x: float, y: float,
                           collide_connected: bool = false): Joint;
  static func newMouseJoint(body: Body, x: float, y: float): Joint;
  static func newMotorJoint(body1: Body, body2: Body,
                            correction_factor: float = 0.3,
                            collide_connected: bool = false): Joint;
  static func newRopeJoint(body1: Body, body2: Body,
                           x1: float, y1: float, x2: float, y2: float,
                           max_length: float,
                           collide_connected: bool = false): Joint;
  static func newFrictionJoint(body1: Body, body2: Body, x: float, y: float,
                               collide_connected: bool = false): Joint;
  static func newPulleyJoint(body1: Body, body2: Body,
                             gx1: float, gy1: float, gx2: float, gy2: float,
                             x1: float, y1: float, x2: float, y2: float,
                             ratio: float = 1.0,
                             collide_connected: bool = true): Joint;
  static func newWheelJoint(body1: Body, body2: Body, x: float, y: float,
                            ax: float, ay: float,
                            collide_connected: bool = false): Joint;
  static func newGearJoint(joint1: Joint, joint2: Joint, ratio: float = 1.0,
                           collide_connected: bool = false): Joint;

  static func getDistance(
      fixture1: Fixture,
      fixture2: Fixture): float, float, float, float, float;
  static func getMeter(): float;
  static func setMeter(scale: float);
}
