// The 3D world of the Track Flyover: road, kerbs, car and cameras
import { Suspense, useEffect, useMemo, useRef } from 'react';
import { Canvas, useFrame, useThree } from '@react-three/fiber';
import { OrbitControls, useGLTF } from '@react-three/drei';
import * as d3 from 'd3';
import * as THREE from 'three';
import { TRACK_WIDTH, bridges, pointAt, sections, strip, toScene } from '@/utils/flyover';

const CAR_LENGTH = 5.4;
const EDGE = TRACK_WIDTH / 2;
const turbo = d3.scaleSequential(d3.interpolateTurbo).domain([50, 350]);

function lineColor(point, mode) {
  if (point[3] === null) return '#E10600';
  if (mode === 'pedals') return point[5] ? '#FF2A1F' : d3.interpolateRgb('#3a3a3a', '#2EE66B')(point[4] / 100);
  return turbo(point[3]);
}

function Strip({ shape, colors = null, color = '#ffffff', lit = false }) {
  const geometry = useMemo(() => {
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.BufferAttribute(shape.positions, 3));
    g.setIndex(shape.index);
    if (colors) g.setAttribute('color', new THREE.BufferAttribute(colors, 3));
    g.computeVertexNormals();
    return g;
  }, [shape, colors]);
  useEffect(() => () => geometry.dispose(), [geometry]);
  const Material = lit ? 'meshStandardMaterial' : 'meshBasicMaterial';
  return <mesh geometry={geometry}><Material key={colors ? 'v' : 'c'} vertexColors={!!colors} color={colors ? '#ffffff' : color} side={THREE.DoubleSide} /></mesh>;
}

/** One colour per cross-section */
function paint(count, pick) {
  const colors = new Float32Array(count * 6);
  const c = new THREE.Color();
  for (let i = 0; i < count; i += 1) {
    c.set(pick(i));
    colors.set([c.r, c.g, c.b, c.r, c.g, c.b], i * 6);
  }
  return colors;
}

/** Small posts every 50 m or so: without them a dark track gives no feeling of speed. */
function Posts({ rings }) {
  const mesh = useRef();
  const spots = useMemo(() => {
    const out = [];
    let run = 0;
    rings.forEach((r, i) => {
      const before = rings[(i || 1) - 1].p;
      run += Math.hypot(r.p[0] - before[0], r.p[2] - before[2]);
      if (run < 50) return;
      run = 0;
      [-1, 1].forEach((sign) => out.push([r.p[0] + sign * r.side[0] * (EDGE + 1.2), r.p[1] + 0.55, r.p[2] + sign * r.side[1] * (EDGE + 1.2)]));
    });
    return out;
  }, [rings]);
  useEffect(() => {
    const place = new THREE.Object3D();
    spots.forEach((s, i) => { place.position.set(...s); place.updateMatrix(); mesh.current.setMatrixAt(i, place.matrix); });
    mesh.current.instanceMatrix.needsUpdate = true;
    mesh.current.computeBoundingSphere();
  }, [spots]);
  return <instancedMesh ref={mesh} args={[undefined, undefined, spots.length]}><boxGeometry args={[0.18, 1.1, 0.18]} /><meshBasicMaterial color="#f2f2f2" /></instancedMesh>;
}

function Track({ points, path, mode, wide }) {
  const perSample = 4;
  const { rings, road, kerbs, walls, line, wideLine, kerbColors } = useMemo(() => {
    const r = sections(path, perSample);
    const bridge = bridges(r);
    const kerb = (sign) => (i) => sign * (EDGE + (Math.abs(r[i].curve) > 0.006 ? 1.4 : 0.35));
    const wall = (sign) => {
      const s = strip(r, sign * (EDGE + 1.4), sign * (EDGE + 1.4), -0.05);
      // Lower one edge to the ground; a bridge keeps the space below it free
      r.forEach((ring, i) => { s.positions[i * 6 + 4] = bridge[i] ? ring.p[1] - 1 : -4; });
      return s;
    };
    return {
      rings: r,
      road: strip(r, -EDGE, EDGE),
      kerbs: [strip(r, -EDGE, kerb(-1), 0.02), strip(r, EDGE, kerb(1), 0.02)],
      walls: [wall(-1), wall(1)],
      line: strip(r, -1.3, 1.3, 0.06),
      wideLine: strip(r, -16, 16, 3), // seen from far away
      kerbColors: paint(r.length, (i) => (Math.abs(r[i].curve) > 0.006 && Math.floor(i / 2) % 2 ? '#D40000' : '#EDEDED')),
    };
  }, [path]);
  const colors = useMemo(() => paint(rings.length, (i) => lineColor(points[Math.floor(i / perSample)], mode)), [rings, points, mode]);
  const start = rings[0];
  return (
    <>
      <Strip shape={road} color="#26262b" />
      <Strip shape={kerbs[0]} colors={kerbColors} />
      <Strip shape={kerbs[1]} colors={kerbColors} />
      <Strip shape={walls[0]} color="#3a3f4d" lit />
      <Strip shape={walls[1]} color="#3a3f4d" lit />
      <Strip shape={wide ? wideLine : line} colors={colors} />
      <Posts key={rings.length} rings={rings} />
      <mesh position={[start.p[0], start.p[1] + 0.09, start.p[2]]} rotation={[-Math.PI / 2, 0, -Math.atan2(start.side[1], start.side[0])]}>
        <planeGeometry args={[TRACK_WIDTH, 1.6]} />
        <meshBasicMaterial color="#ffffff" />
      </mesh>
    </>
  );
}

function CarModel() {
  const { scene } = useGLTF('/assets/models/f1-car.glb?v=5');
  const { car, scale, lift } = useMemo(() => {
    const copy = scene.clone(true);
    copy.updateMatrixWorld(true);
    const box = new THREE.Box3().setFromObject(copy);
    const size = box.getSize(new THREE.Vector3());
    const s = CAR_LENGTH / Math.max(size.x, size.z);
    return { car: copy, scale: s, lift: -box.min.y * s };
  }, [scene]);
  return <primitive object={car} scale={scale} position={[0, lift, 0]} />;
}

const VIEWS = { // metres behind the car, metres up, metres ahead to look at, how quickly the camera follows
  chase: { back: 11, up: 3.6, ahead: 14, follow: 9 },
  cockpit: { back: 0.1, up: 1.25, ahead: 22, follow: 40 },
  heli: { back: 75, up: 60, ahead: 25, follow: 2.5 },
};

/** Moves the car and the camera. `ride` is shared with the page: {at, playing, rate}. */
function Ride({ path, ride, view, onTick }) {
  const car = useRef();
  const look = useRef(new THREE.Vector3());
  const fresh = useRef(true);
  const { camera } = useThree();

  useEffect(() => { fresh.current = true; }, [path, view]);
  useEffect(() => {
    if (view !== 'map') return;
    const reach = Math.max(...path.map((p) => Math.hypot(p[0], p[2])));
    camera.position.set(0, reach * 1.15, reach * 1.0);
    camera.lookAt(0, 0, 0);
  }, [camera, path, view]);

  useFrame((_, delta) => {
    const dt = Math.min(delta, 0.1);
    if (ride.current.playing) ride.current.at = (ride.current.at + (dt * ride.current.rate) / 0.2) % path.length;
    const { at } = ride.current;
    const here = pointAt(path, at);
    const next = pointAt(path, at + 0.35);
    const length = Math.hypot(...next.map((v, i) => v - here[i])) || 1;
    const way = next.map((v, i) => (v - here[i]) / length);
    car.current.position.set(...here);
    car.current.lookAt(here[0] + way[0], here[1] + way[1], here[2] + way[2]);
    onTick(at);
    if (view === 'map') return;

    const { back, up, ahead, follow } = VIEWS[view];
    const goal = new THREE.Vector3(here[0] - way[0] * back, here[1] - way[1] * back + up, here[2] - way[2] * back);
    // Look along the road, not just straight ahead, so corners open up naturally
    let j = at;
    let left = ahead;
    let target = here;
    while (left > 0 && j < at + 30) {
      j += 0.5;
      const p = pointAt(path, j);
      left -= Math.hypot(p[0] - target[0], p[1] - target[1], p[2] - target[2]);
      target = p;
    }
    const aim = new THREE.Vector3(target[0], target[1] + (view === 'cockpit' ? 0.9 : 0.6), target[2]);
    const share = fresh.current ? 1 : 1 - Math.exp(-follow * dt * Math.max(ride.current.rate, 1));
    camera.position.lerp(goal, share);
    look.current.lerp(aim, share);
    camera.lookAt(look.current);
    fresh.current = false;
  });

  return (
    <group ref={car}>
      {view === 'map'
        ? <mesh position={[0, 25, 0]}><sphereGeometry args={[28, 20, 16]} /><meshBasicMaterial color="#ffffff" /></mesh>
        : view !== 'cockpit' && <Suspense fallback={<mesh position={[0, 0.5, 0]}><boxGeometry args={[1.8, 0.8, CAR_LENGTH]} /><meshStandardMaterial color="#E10600" /></mesh>}><CarModel /></Suspense>}
    </group>
  );
}

export default function FlyoverScene({ points, mode, view, ride, onTick }) {
  const path = useMemo(() => toScene(points), [points]);
  const far = view === 'map' ? 20000 : 2600;
  return (
    <Canvas camera={{ fov: 58, near: 0.3, far: 30000 }} dpr={[1, 1.75]} gl={{ antialias: true, logarithmicDepthBuffer: true }}>
      <color attach="background" args={['#10131b']} />
      <fog attach="fog" args={['#10131b', far * 0.25, far]} />
      <hemisphereLight args={['#cfd8ff', '#1a1a1a', 1.6]} />
      <directionalLight position={[300, 500, 200]} intensity={2.2} />
      <gridHelper args={[12000, 240, '#262b38', '#1b1f29']} position={[0, -4, 0]} />
      <Track points={points} path={path} mode={mode} wide={view === 'map'} />
      <Ride path={path} ride={ride} view={view} onTick={onTick} />
      {view === 'map' && <OrbitControls enablePan={false} maxPolarAngle={1.45} minDistance={150} maxDistance={6000} />}
    </Canvas>
  );
}
