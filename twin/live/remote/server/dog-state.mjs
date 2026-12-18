// Match the taught poses and reverse segments checked by recover.py and parcel-command.mjs.
const stations = [
  ['home',0,0,0,0.30],
  ['rightCrate',1.86,-0.88,-0.4,0.10],
  ['bin',4.03,-0.99,-88.2,0.10],
  ['leftCrate',1.85,1.40,65.8,0.06],
  ['rack',4.39,1.34,86,0.10]
]

export function locationFor(position) {
  if (!position) return 'unknown'
  const {x,y,yaw} = position
  if (Object.keys(position).sort().join() !== 'x,y,yaw' ||
      ![x,y,yaw].every(Number.isFinite) || Math.abs(yaw) > 180) return 'unknown'
  for (const [name,px,py,heading,radius] of stations) {
    if (Math.hypot(x-px,y-py) < radius && Math.abs(yaw-heading) <= 5) return name
  }
  if (x >= 0.30 && x <= 4.03 && Math.abs(yaw) <= 5 && Math.abs(y-(x > 2.2 ? 0.08 : 0.05)) < 0.06) {
    return 'aisle'
  }
  return 'away'
}

export function motionFields({busy,moving,position,aligned}) {
  if ([busy,moving,position].every(value => value === undefined)) return {}
  const location = locationFor(position)
  if (![busy,moving].every(value => value === null || typeof value === 'boolean') ||
      (position !== null && location === 'unknown')) throw Error('L2U 定位或占用状态无效')
  return aligned === true && position
    ? {busy,moving,position,location}
    : {busy,moving:null,position:null,location:'unknown'}
}

// grasp_run.sh keeps the watchdog paused across confirmed manipulator steps.
export const armExtended = action => ['insert','lift','transport','place'].includes(action)

export function canSyncParking(dog) {
  const gap = dog?.poseGap
  return gap?.state === 'jump' && Number.isFinite(gap.distance) && gap.distance >= 0.5 && gap.distance < 100 &&
    typeof gap.source === 'string' && /^[a-f0-9]{64}$/.test(gap.source) &&
    validHolder(dog) && ['empty','initial'].includes(dog.gripState) && stationAllows(dog,'bottle')
}

// Only the pinned feed can attest to a past-boot frame and a current map match.
// This allows preparing a new departure, never navigating in the old frame.
export function canPrepareOrigin(dog) {
  const radar = dog?.radar
  return dog?.online === true && dog.powerOff !== true && dog.aligned === false &&
    dog.busy === false && dog.moving === null && dog.position === null && dog.frameId == null &&
    dog.recovery == null && dog.arm === true && dog.armPaused === false &&
    dog.stop === false && dog.estop === false && dog.manager === 'Remote' &&
    ['walk','lie_down'].includes(dog.posture) && ['empty','initial'].includes(dog.gripState) &&
    validHolder(dog) && radar?.ready === true && radar.state === 'matched' &&
    typeof radar.source === 'string' && /^[a-f0-9]{64}$/.test(radar.source) &&
    Number.isSafeInteger(radar.ageMs) && radar.ageMs >= 0 && radar.ageMs < 10000 &&
    locationFor(radar.position) === 'home'
}

function validHolder(dog) {
  return Number.isSafeInteger(dog.armRun) && dog.armRun > 0 && typeof dog.boot === 'string' &&
    /^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/.test(dog.boot)
}

export function preparationTarget(action,dog) {
  const align = dog.prepareOrigin === true
  const grip = dog.prepareGrip === true
  const sync = dog.syncPose === true
  if (!['bottle','express'].includes(action) || dog[action] !== true || !validHolder(dog) ||
      (sync ? align || !canSyncParking(dog) : dog.poseGap !== undefined) ||
      !['initial','empty'].includes(dog.gripState) || grip !== (dog.gripState === 'initial') ||
      !(align ? canPrepareOrigin(dog) : stationAllows(dog,action) && dog.armPaused === false &&
        dog.arm === true && dog.recovery === dog.frameId && dog.stop === false &&
        dog.estop === false && dog.manager === 'Remote')) throw Error('任务准备条件已变化')
  const {x,y,yaw} = align ? dog.radar.position : dog.position
  const source = align ? dog.radar.source : departureTarget(action,dog).at(-1)
  return [dog.posture,x,y,yaw,dog.boot,dog.armRun,source]
}

export function stationAllows(dog,action,phase) {
  if (!dog?.online || dog.powerOff === true || dog.aligned !== true || dog.busy !== false || dog.moving !== false ||
      !dog.position || dog.location !== locationFor(dog.position)) return false
  const {location,posture} = dog
  if (dog.frameId === null && action !== 'reset') return false
  if (dog.armPaused !== undefined && dog.armPaused !== armExtended(action)) return false
  if (action === 'recoverHome') {
    if (location === 'home') return ['unknown','handover'].includes(phase) && posture === 'walk'
    if (location === 'rightCrate' && posture === 'crawl') return true
    return posture === 'walk' && ['rightCrate','rack','bin','leftCrate','aisle'].includes(location)
  }
  if (['reset','bottle','express','trash','delivery','parcel'].includes(action)) {
    return location === 'home' && ['walk','lie_down'].includes(posture)
  }
  return posture === 'walk' && location === (['place','crateHome'].includes(action) ? 'leftCrate' : 'rack')
}

export function departureTarget(action,dog) {
  if (!stationAllows(dog,action)) throw Error('无法确认出发位置')
  const station = stations.find(([name]) => name === dog.location)
  const token = dog.frameId
  if (!station || typeof token !== 'string' || !/^[a-f0-9]{64}$/.test(token)) {
    throw Error('无法确认出发坐标系')
  }
  const {x,y,yaw} = dog.position
  return [dog.posture,x,y,yaw,...station.slice(1),token]
}

// Invalidate a pending confirmation if a controller moves the dog and later returns.
// Battery, timestamps and small pose jitter do not invalidate a decision.
export function dogContext(dog) {
  if (!dog?.online || dog.powerOff === true) return 'offline'
  return JSON.stringify([dog.boot,dog.armRun,dog.frameId,dog.recovery,dog.manager,dog.posture,dog.aligned,
    dog.estop,dog.stop,dog.arm,dog.armPaused,dog.busy,dog.moving,dog.location,dog.trash,dog.delivery,dog.parcel,
    dog.bottle,dog.express,dog.gripState,canPrepareOrigin(dog) ? dog.radar.source : null,
    dog.poseGap?.state,dog.poseGap?.source])
}

export function sameObservation(previous, dog) {
  if (dogContext(previous) !== dogContext(dog)) return false
  const a = canPrepareOrigin(previous) ? previous.radar.position : previous?.position
  const b = canPrepareOrigin(dog) ? dog.radar.position : dog?.position
  if (!a || !b) return a === b
  if (dog.location === 'aisle' && (a.x > 2.2) !== (b.x > 2.2)) return false
  return Math.hypot(b.x-a.x,b.y-a.y) < 0.02 && Math.abs((b.yaw-a.yaw+540)%360-180) < 2
}
