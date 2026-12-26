/*
 * Helper module for cross_module_test.sp.
 * Defines an enum, a trait, and a base struct for cross-module inheritance
 * and trait dispatch E2E verification.
 */

export {
  BaseActor,
  BaseKind,
  HostEngine,
  HostService,
  Renderable,
  call_shared_host_service,
  read_render_score,
}

enum BaseKind {
  HERO = "hero",
  FOE  = "foe",
}

trait Renderable {
  func render_score(): int;
}

trait HostService {
  static func scale(value: int): int;
}

struct HostEngine {
  var service: HostService;
}

@extern
var shared_host: HostEngine;

struct BaseActor {
  var base_power: int = 10;
  var kind: BaseKind = BaseKind.HERO;
}

impl Renderable for BaseActor {
  func render_score(): int {
    return self.base_power;
  }
}

func read_render_score(r: Renderable): int {
  return r.render_score();
}

func call_shared_host_service(value: int): int {
  return shared_host.service.scale(value);
}
