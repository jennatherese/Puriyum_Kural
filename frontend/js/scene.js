// three.js: flowing sound-wave landscape behind everything, a 3D voice orb with ripples that reacts to the microphone.
import * as THREE from "three";

const ORB_VERT = `
uniform float uTime; uniform float uLevel; varying vec3 vN; varying vec3 vP;
float h(vec3 p){return sin(p.x*3.1+uTime*1.3)*sin(p.y*2.7-uTime*1.1)*sin(p.z*3.3+uTime*0.9);}
void main(){ vec3 p=position; float d=h(p)*(0.07+uLevel*0.45)+sin(uTime*2.0+p.y*4.0)*uLevel*0.12;
  vec3 np=p+normal*d; vN=normalize(normalMatrix*normal); vP=(modelViewMatrix*vec4(np,1.0)).xyz;
  gl_Position=projectionMatrix*modelViewMatrix*vec4(np,1.0);}`;
const ORB_FRAG = `
uniform vec3 uA; uniform vec3 uB; uniform float uTime; varying vec3 vN; varying vec3 vP;
void main(){ vec3 v=normalize(-vP); float f=pow(1.0-max(dot(normalize(vN),v),0.0),2.2);
  vec3 base=mix(uA,uB,0.5+0.5*sin(vN.y*2.0+uTime*0.8)); vec3 col=base*(0.55+0.45*f)+vec3(0.9,0.75,1.0)*f*0.9;
  gl_FragColor=vec4(col,0.9);}`;

const LINES = 16, PTS = 190, XR = 34;
const C1 = new THREE.Color(0x6d28d9), C2 = new THREE.Color(0xd946ef), C3 = new THREE.Color(0xc4a1ff);

function makeWave(count, opacity) {
  const group = new THREE.Group(), lines = [];
  for (let i = 0; i < count; i++) {
    const geo = new THREE.BufferGeometry();
    const pos = new Float32Array(PTS * 3), col = new Float32Array(PTS * 3);
    for (let j = 0; j < PTS; j++) {
      const u = j / (PTS - 1), x = (u - 0.5) * XR;
      pos[j * 3] = x; pos[j * 3 + 2] = -1.5 - i * 1.5;
      const c = u < 0.5 ? C1.clone().lerp(C2, u * 2) : C2.clone().lerp(C3, (u - 0.5) * 2);
      col.set([c.r, c.g, c.b], j * 3);
    }
    geo.setAttribute("position", new THREE.BufferAttribute(pos, 3));
    geo.setAttribute("color", new THREE.BufferAttribute(col, 3));
    const mat = new THREE.LineBasicMaterial({ vertexColors: true, transparent: true, opacity: opacity * (0.95 - 0.7 * (i / count)), blending: THREE.AdditiveBlending, depthWrite: false });
    const line = new THREE.Line(geo, mat); line.userData.i = i; group.add(line); lines.push(line);
  }
  return { group, lines };
}

export function initScene(canvas) {
  let renderer;
  try { renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true }); } catch (e) { return null; }
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.setClearColor(0x000000, 0);
  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(50, 1, 0.1, 120);
  camera.position.set(0, 2.2, 10);

  const low = makeWave(LINES, 1); low.group.position.y = -5.2; scene.add(low.group);
  const high = makeWave(8, 0.55); high.group.position.y = 5.6; high.group.scale.y = -1; scene.add(high.group);

  // soft dust
  const N = 160, dp = new Float32Array(N * 3), base = [];
  for (let i = 0; i < N; i++) base.push([(Math.random() - 0.5) * 30, (Math.random() - 0.5) * 16, -Math.random() * 14, 0.1 + Math.random() * 0.3]);
  const dg = new THREE.BufferGeometry(); dg.setAttribute("position", new THREE.BufferAttribute(dp, 3));
  scene.add(new THREE.Points(dg, new THREE.PointsMaterial({ color: 0xe9ddff, size: 0.05, transparent: true, opacity: 0.55, depthWrite: false, blending: THREE.AdditiveBlending })));

  // orb + ripples
  const orbMat = new THREE.ShaderMaterial({
    uniforms: { uTime: { value: 0 }, uLevel: { value: 0 }, uA: { value: new THREE.Color(0x6d28d9) }, uB: { value: new THREE.Color(0xd946ef) } },
    vertexShader: ORB_VERT, fragmentShader: ORB_FRAG, transparent: true });
  const orb = new THREE.Mesh(new THREE.IcosahedronGeometry(1, 28), orbMat); orb.scale.setScalar(0.001); scene.add(orb);
  const rings = [0, 1, 2].map(() => {
    const m = new THREE.Mesh(new THREE.RingGeometry(0.985, 1, 128), new THREE.MeshBasicMaterial({ color: 0xd9a8ff, transparent: true, opacity: 0, side: THREE.DoubleSide, blending: THREE.AdditiveBlending, depthWrite: false }));
    scene.add(m); return m;
  });

  const state = { level: 0, smooth: 0, anchor: null, mode: "idle", mx: 0, my: 0, orbScale: 0, energy: 0.35 };
  const MODES = { idle: [0x6d28d9, 0xd946ef], listening: [0xd946ef, 0xff6b8a], thinking: [0x3b1485, 0x8b3dff], ok: [0x1fa371, 0x8b3dff] };

  function resize() { const w = window.innerWidth, h = window.innerHeight; renderer.setSize(w, h, false); camera.aspect = w / h; camera.updateProjectionMatrix(); }
  window.addEventListener("resize", resize); resize();
  window.addEventListener("pointermove", (e) => { state.mx = e.clientX / window.innerWidth - 0.5; state.my = e.clientY / window.innerHeight - 0.5; });
  const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  function updateWave(w, t, amp, speed) {
    w.lines.forEach((ln) => {
      const i = ln.userData.i, p = ln.geometry.attributes.position;
      for (let j = 0; j < PTS; j++) {
        const x = p.array[j * 3], env = Math.exp(-Math.pow(x / 11, 2)) * 0.95 + 0.18;
        const y = env * amp * (Math.sin(x * 0.46 + t * 1.1 * speed + i * 0.34) * 0.6 + Math.sin(x * 0.93 - t * 1.7 * speed + i * 0.9) * 0.3 + Math.sin(x * 0.21 + t * 0.55 * speed) * 0.45);
        p.array[j * 3 + 1] = y;
      }
      p.needsUpdate = true;
    });
  }

  const clock = new THREE.Clock();
  function frame() {
    const t = clock.getElapsedTime();
    state.smooth += (state.level - state.smooth) * 0.2;
    const targetEnergy = state.mode === "listening" ? 1.0 : state.mode === "thinking" ? 0.8 : 0.35;
    state.energy += (targetEnergy - state.energy) * 0.05;
    const amp = (0.9 + state.energy * 1.1 + state.smooth * 3.0) * (reduce ? 0.4 : 1);
    updateWave(low, t, amp, state.mode === "thinking" ? 2 : 1);
    updateWave(high, t + 3, amp * 0.55, 0.8);
    camera.position.x += (state.mx * 1.4 - camera.position.x) * 0.04;
    camera.position.y += (2.2 - state.my * 0.8 - window.scrollY * 0.0012 - camera.position.y) * 0.05;
    camera.lookAt(0, 0, -2);
    for (let i = 0; i < N; i++) { const b = base[i]; dp[i * 3] = b[0] + Math.sin(t * 0.3 + i) * 0.3; dp[i * 3 + 1] = ((b[1] + t * b[3] + 8) % 16) - 8; dp[i * 3 + 2] = b[2]; }
    dg.attributes.position.needsUpdate = true;

    const a = state.anchor; let target = 0;
    if (a && a.isConnected) {
      const r = a.getBoundingClientRect();
      if (r.width > 0) {
        const cx = ((r.left + r.width / 2) / window.innerWidth) * 2 - 1, cy = -(((r.top + r.height / 2) / window.innerHeight) * 2 - 1);
        const ray = new THREE.Vector3(cx, cy, 0.5).unproject(camera).sub(camera.position).normalize();
        const k = -camera.position.z / ray.z;
        orb.position.copy(camera.position).addScaledVector(ray, k);
        const dist = camera.position.distanceTo(orb.position), halfH = Math.tan((camera.fov * Math.PI) / 360) * dist;
        target = (r.height / window.innerHeight) * halfH * 0.86;
      }
    }
    state.orbScale += (target - state.orbScale) * 0.12;
    const s = Math.max(state.orbScale, 0.0001) * (1 + state.smooth * 0.12);
    orb.scale.setScalar(s); orb.visible = state.orbScale > 0.02;
    orb.rotation.y = t * (state.mode === "thinking" ? 1.4 : 0.35);
    orbMat.uniforms.uTime.value = t * (state.mode === "thinking" ? 2.2 : 1);
    orbMat.uniforms.uLevel.value = state.smooth;
    rings.forEach((r, k) => {
      const ph = (t * (state.mode === "listening" ? 0.7 : 0.35) + k / 3) % 1;
      r.position.copy(orb.position); r.lookAt(camera.position);
      r.scale.setScalar(s * (1.05 + ph * 1.5));
      r.material.opacity = orb.visible ? (1 - ph) * (state.mode === "listening" ? 0.5 + state.smooth * 0.4 : 0.18) : 0;
    });
    renderer.render(scene, camera);
    requestAnimationFrame(frame);
  }
  frame();

  return {
    setAnchor(el) { state.anchor = el; },
    setLevel(v) { state.level = Math.min(1, v); },
    setMode(mode) { state.mode = mode; const c = MODES[mode] || MODES.idle; orbMat.uniforms.uA.value.set(c[0]); orbMat.uniforms.uB.value.set(c[1]); },
  };
}
