const valid = (p) =>
  p &&
  [p.x, p.y, p.yaw].every(Number.isFinite) &&
  Math.abs(p.yaw) <= 180 &&
  Math.abs(p.x) <= 100 &&
  Math.abs(p.y) <= 100;
export const project = (p) => ({ x: p.y, y: 0, z: p.x, yaw: (p.yaw * Math.PI) / 180 });
export function sample(frame, elapsed = 0) {
  if (frame?.mode === 'demo') return { status: 'demo' };
  const d = frame?.fleet?.dog,
    t = frame?.serverTime;
  if (frame?.mode !== 'live' || !d) return { status: 'lost' };
  const job = frame.devices?.dog;
  const active = ['running', 'handover', 'stopping'].includes(job?.phase);
  if (active && (['bottle', 'express', 'restore'].includes(job.action) || !d.online || !d.aligned))
    return { status: 'paused' };
  if (d.online !== true || d.powerOff) return { status: 'offline' };
  const age = (t - d.at) * 1000 + elapsed;
  if (
    !Number.isSafeInteger(t) ||
    !Number.isSafeInteger(d.at) ||
    d.at < 1e9 ||
    d.at > t ||
    !Number.isFinite(age) ||
    elapsed < 0 ||
    age >= 5000
  )
    return { status: 'stale' };
  if (d.poseGap) return { status: 'gap' };
  const r = d.radar;
  const arm =
    r?.armOnly === true && d.armPaused === true && d.posture === 'lie_down' && d.manager === 'Remote';
  const estimate =
    d.aligned === false &&
    r?.state === 'matched' &&
    (d.busy === false || arm) &&
    [false, null].includes(d.moving) &&
    (!d.armPaused || arm) &&
    (!r.armOnly || arm) &&
    d.stop === false &&
    d.estop === false &&
    Number.isFinite(r.ageMs) &&
    r.ageMs >= 0;
  if (estimate && r.ageMs + age >= 10000) return { status: 'stale' };
  const p = d.aligned === true ? d.position : estimate ? r.position : null;
  if (!valid(p)) return { status: 'unaligned' };
  const state = {
    at: estimate ? d.at - r.ageMs / 1000 : d.at,
    position: p,
    estimate,
    posture: d.posture,
    location: d.location,
    moving: d.moving,
  };
  if (p.x < 0.074 * p.y - 1.075 || p.x > 5.5 || p.y < -2.56 || p.y > 2.76)
    return { ...state, status: 'outside' };
  const pose = ['lie_down', 'crawl'].includes(d.posture) ? 'low' : 'stand';
  return {
    ...state,
    status: estimate ? 'radar' : 'live',
    actor: { ...project(p), id: 'LIVE', pose, estimate },
  };
}
export class Tracker {
  #stamp = 0;
  #origin = 0;
  #snapshot = null;
  #reason = 'waiting';
  receive(frame, start, end) {
    const at = frame?.fleet?.dog?.at;
    if (frame?.mode === 'live' && Number.isSafeInteger(at) && at >= 1e9 && at <= frame.serverTime) {
      if (at < this.#stamp) {
        this.disconnect(frame.fleet.dog.online ? 'stale' : 'offline');
        return this.current(end);
      }
      const origin = start - (frame.serverTime - at) * 1000;
      this.#origin = at === this.#stamp ? Math.min(this.#origin, origin) : origin;
      this.#stamp = at;
    }
    this.#snapshot = frame;
    return this.current(end);
  }
  current(now) {
    if (!this.#snapshot) return { status: this.#reason };
    const s = this.#snapshot;
    return sample(s, Math.max(0, now - this.#origin - (s.serverTime - s.fleet?.dog?.at) * 1000));
  }
  disconnect(reason = 'lost') {
    this.#snapshot = null;
    this.#reason = reason;
  }
}
